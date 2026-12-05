"""Explicit owner CLI: resumable, source-accounted historical memory processing."""
import argparse
import asyncio
import json
import secrets
import sqlite3
import time

from langchain_openai import ChatOpenAI
from openai import AsyncOpenAI
from temporalio.client import Client

from . import config
from .db import Database
from .dreaming_agents import DreamingAgent
from .layered_memory import MemoryStore


async def run(names,profiles_only=False):
    batch='memory-repair-'+str(int(time.time()))+'-'+secrets.token_hex(3)
    path=config.RUNTIME/(batch+'.json');report={'batch':batch,'started':time.time(),'users':[]}
    def save():path.write_text(json.dumps(report,indent=2))
    temporal=await Client.connect(config.TEMPORAL_ADDRESS,namespace=config.TEMPORAL_NAMESPACE)
    schedule=temporal.get_schedule_handle('aster-memory-dreaming-v1');prior=await schedule.describe();paused=False;client=None
    try:
        if not prior.schedule.state.paused:await schedule.pause(note='Owner-authorized memory repair/backfill');paused=True
        database=config.RUNTIME/'application.sqlite'
        with sqlite3.connect(database) as c:
            if c.execute("SELECT 1 FROM memory_dream_runs WHERE state='running' LIMIT 1").fetchone():raise RuntimeError('A dreaming job is already running')
            backup=config.RUNTIME/(batch+'-before.sqlite')
            with sqlite3.connect(backup) as target:c.backup(target)
            backup.chmod(0o600);report['backup']=str(backup)
        db=Database();store=MemoryStore(db);store.drain()
        users=db.rows('SELECT id,username FROM users WHERE username IN ('+','.join('?' for _ in names)+') ORDER BY username',names)
        if len(users)!=len(set(names)):raise ValueError('Unknown target user')
        key=config.keychain_key()
        client=AsyncOpenAI(api_key=key,base_url='https://api.openai.com/v1',max_retries=1,timeout=40)
        model=ChatOpenAI(model=config.MODEL,api_key=key,base_url='https://api.openai.com/v1',max_retries=1,timeout=45,reasoning_effort='low',use_responses_api=True,store=False)
        del key
        agents=DreamingAgent(db,model,client);slots=asyncio.Semaphore(2)
        def active(uid):return db.one("SELECT id FROM runs WHERE user_id=? AND status IN ('running','resuming','approval','input')",(uid,))
        async def process(user):
            async with slots:
                uid=user['id'];entry={**user,'before':store.inspect(uid)['counts'],'jobs':[]};report['users'].append(entry);save()
                if active(uid):entry['status']='deferred_active_chat';save();return
                entry['historical_sources_enabled']=0 if profiles_only else store.prepare_backfill(uid);save()
                print(json.dumps({'user':user['username'],'backfill_sources':entry['historical_sources_enabled']}),flush=True)
                for stage in (('D2',) if profiles_only else ('D1','D2')):
                    failures=0;attempt=0;stage_complete=False
                    while True:
                        if active(uid):entry['status']='deferred_active_chat';save();return
                        pending=store.episodes(uid,limit=48) if stage=='D1' else store.consolidation_notes(uid,limit=48)
                        if not pending and (stage=='D1' or stage_complete):break
                        groups=[pending[i:i+12] for i in range(0,len(pending),12)] or [[]]
                        if attempt+len(groups)>500:entry['status']='incomplete_batch_limit';save();return
                        async def review_group(sources,number):
                            job=batch+'-'+user['username']+'-'+stage+'-'+str(number)
                            item={'id':job,'stage':stage,'sources':len(sources),'status':'running'};entry['jobs'].append(item);save()
                            try:
                                selected=[e['id'] for e in sources] if stage=='D1' else None
                                graph_notes=[n['id'] for n in sources] if stage=='D2' and sources else None
                                result=await agents.run(uid,stage,job,episode_ids=selected,note_ids=graph_notes);item.update(result)
                            except asyncio.CancelledError:
                                item['status']='interrupted';entry['status']='interrupted';save();raise
                            except Exception as exc:item.update(status='failed',error=type(exc).__name__)
                            save();print(json.dumps({'user':user['username'],'stage':stage,'batch':number,'status':item['status'],'reviewed':len(sources)}),flush=True)
                            return item['status']=='completed'
                        results=await asyncio.gather(*(review_group(group,attempt+i+1) for i,group in enumerate(groups)))
                        attempt+=len(groups);stage_complete=all(results);failures=0 if stage_complete else failures+1
                        if failures>=3:entry['status']='incomplete_review_failure';save();return
                entry['status']='completed';entry['after']=store.inspect(uid)['counts'];save()
        await asyncio.gather(*(process(u) for u in users))
        report['completed']=time.time();report['ontology_version']=store.ontology()['version'];save()
        print(json.dumps({'report':str(path),'users':[{'user':u['username'],'status':u['status'],'counts':u.get('after')} for u in report['users']]}),flush=True)
    finally:
        if client:await client.close()
        if paused:await schedule.unpause(note='Owner memory repair finished; automatic schedule restored')
        report['schedule_restored']=paused or not prior.schedule.state.paused;save()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--users',nargs='+',required=True)
    parser.add_argument('--profiles-only',action='store_true',help='Regenerate D2 understanding without hydrating or extracting historical messages')
    args=parser.parse_args();asyncio.run(run(args.users,args.profiles_only))
