"""Read-only-source memory replay. No browser, booking, or other actuation tools exist here."""
import argparse
import asyncio
import json
import os
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path
from .engine import KnowledgeService
from .. import config
from ..db import Database
from ..memory import SECRET


def replay_cases(db,user,limit):
    owner=db.one('SELECT * FROM users WHERE username=?',(user,))
    if not owner:raise LookupError('Unknown replay user')
    candidates=db.rows('''SELECT m.id,m.session_id,m.content FROM messages m JOIN sessions s ON s.id=m.session_id
        WHERE s.user_id=? AND m.role='user' AND m.id>s.context_floor AND m.id>?
        AND m.id NOT IN (SELECT message_id FROM context_exclusions) ORDER BY m.id''',(owner['id'],owner['memory_opt_in_after']))
    seen=set();eligible=[]
    for m in candidates:
        text=m['content'].strip()
        if len(text)<8 or len(text)>2000 or text.startswith('/') or SECRET.search(text) or text.casefold() in seen:continue
        eligible.append(m);seen.add(text.casefold())
    if len(eligible)>limit:
        eligible=[eligible[round(i*(len(eligible)-1)/(limit-1))] for i in range(limit)] if limit>1 else eligible[-1:]
    return owner,eligible


def check_context(kernel,user,session,result):
    allowed={n['id'] for n in kernel.repository.notes(user,session)}
    assert set(n['id'] for n in result['notes']).issubset(allowed)
    assert all(set(e['note_ids']).issubset({n['id'] for n in result['notes']}) for e in result['graph'])
    assert kernel.context.tokens(result)<=4000
    # Profile dependencies can include grounded cross-chat patterns; all must be owned.
    for nid in result['dependency_note_ids']:
        assert kernel.repository.db.one('SELECT id FROM memory_l1 WHERE user_id=? AND id=?',(user,nid))


def normalize_benchmark(path,format):
    """Import public LoCoMo/LongMemEval schemas without claiming official benchmark scores."""
    data=json.loads(Path(path).read_text());cases=[]
    if format=='longmemeval':
        for item in data:
            cases.append({'id':item['question_id'],'question':item['question'],'answer':item.get('answer'),
                          'sessions':item.get('haystack_sessions',[]),'evidence':item.get('answer_session_ids',[])})
    elif format=='locomo':
        for item in data:
            sessions={k:v for k,v in item['conversation'].items() if k.startswith('session_') and isinstance(v,list)}
            for i,qa in enumerate(item.get('qa',[])):
                cases.append({'id':str(item.get('sample_id',''))+':'+str(i),'question':qa['question'],'answer':qa.get('answer'),
                              'sessions':sessions,'evidence':qa.get('evidence',[])})
    else:raise ValueError('Unknown benchmark format')
    return cases


async def run(source,username,limit=64,semantic=False):
    os.umask(0o077)
    client=None
    with tempfile.TemporaryDirectory(prefix='aster-memory-replay-') as scratch:
        copy=Path(scratch)/'replay.sqlite'
        with sqlite3.connect(Path(source).resolve().as_uri()+'?mode=ro',uri=True) as original, sqlite3.connect(copy) as target:original.backup(target)
        kernel=KnowledgeService(Database(copy))
        owner,cases=replay_cases(kernel.repository.db,username,limit)
        vectors=[None]*len(cases)
        if semantic and cases:
            from openai import AsyncOpenAI
            key=config.keychain_key();client=AsyncOpenAI(api_key=key,base_url='https://api.openai.com/v1',timeout=45,max_retries=1);del key
            try:
                response=await client.embeddings.create(model=config.MEMORY_EMBEDDING_MODEL,input=[c['content'] for c in cases],dimensions=config.MEMORY_EMBEDDING_DIMENSIONS)
                vectors=[r.embedding for r in sorted(response.data,key=lambda r:r.index)]
            finally:await client.close()
        results=[]
        for case,vector in zip(cases,vectors):
            start=time.perf_counter()
            result=kernel.call('retrieve',owner['id'],(case['content'],case['session_id']),{'vector':vector})
            check_context(kernel,owner['id'],case['session_id'],result)
            results.append({'source_message':case['id'],'notes':len(result['notes']),'edges':len(result['graph']),
                            'profile':bool(result['profile']),'tokens':result['token_count'],'latency_ms':round((time.perf_counter()-start)*1000,2)})
        latencies=sorted(r['latency_ms'] for r in results)
        report={'user':username,'prompts':len(results),'semantic':semantic,'isolated_snapshot':True,'external_actions':0,
            'checks':['tenant/session ownership','graph evidence','dependency ownership','context budget'],
            'p50_ms':statistics.median(latencies) if results else None,'p95_ms':latencies[min(len(latencies)-1,int(len(latencies)*.95))] if results else None,
            'answer_quality_scored':False,'cases':results}
        return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=config.RUNTIME/'application.sqlite')
    parser.add_argument('--user',default='user01');parser.add_argument('--limit',type=int,default=64)
    parser.add_argument('--semantic',action='store_true');parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if not 1<=args.limit<=256:parser.error('limit must be between 1 and 256')
    report=asyncio.run(run(args.source,args.user,args.limit,args.semantic))
    args.output.write_text(json.dumps(report,indent=2));args.output.chmod(0o600)
    print(json.dumps({k:v for k,v in report.items() if k!='cases'}))


if __name__=='__main__':main()
