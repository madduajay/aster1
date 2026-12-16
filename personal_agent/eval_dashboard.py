"""Owner-only report catalog and lifecycle for the independent eval observer.

This module uses no evaluator or judge dependencies in the Aster web process.
"""
import hashlib
import json
import os
import signal
import sqlite3
import subprocess
import time
from pathlib import Path
from . import config

COOKIE='aster_eval_owner'


def roots():return [config.ROOT/'aster-eval/reports',config.RUNTIME/'eval-observations',config.RUNTIME/'eval-offline']


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>20_000_000:return None
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return None


def catalog():
    entries=[]
    for root in roots():
        if not root.exists():continue
        for path in root.glob('*/report.json'):
            if path.parent.is_symlink() or path.parent.name.startswith('pending-'):continue
            doc=_read(path)
            if not isinstance(doc,dict) or doc.get('schema_version')!='1.0':continue
            for index,row in enumerate(doc.get('runs',[])):
                if not isinstance(row,dict):continue
                key=hashlib.sha256((str(path.resolve())+'#'+str(index)).encode()).hexdigest()[:24]
                entries.append((key,path,index,row))
    return sorted(entries,key=lambda x:x[3].get('metadata',{}).get('created_at',x[1].stat().st_mtime),reverse=True)


def status(row):
    if row.get('execution_error'):return 'ERROR'
    checks=row.get('evaluations',[])
    if any(e['status']=='ERROR' or (e.get('mandatory') and e['status']=='SKIP') for e in checks):return 'ERROR'
    if any(e['status']=='FAIL' and (e.get('group','technical')=='technical' or e.get('mandatory')) for e in checks):return 'FAIL'
    if not checks or all(e['status']=='SKIP' for e in checks):return 'SKIP'
    return 'PASS'


def listed_catalog(entries=None):
    """One visible specialist run per attempt; keep report revisions for detail links."""
    entries=catalog() if entries is None else entries;latest={}
    def identity(row):
        m=row.get('metadata',{})
        return (row.get('user_id'),tuple(row.get('session_ids',[])),m.get('parent_aster_run_id'),m['subagent_call_id'])
    for entry in entries:
        row=entry[3];meta=row.get('metadata',{})
        if not meta.get('subagent_call_id'):continue
        key=identity(row);previous=latest.get(key)
        if previous is None or meta.get('evaluated_at',0)>previous[3].get('metadata',{}).get('evaluated_at',0):latest[key]=entry
    return [entry for entry in entries if not entry[3].get('metadata',{}).get('subagent_call_id') or latest[identity(entry[3])][0]==entry[0]]


def user_options(database):
    actual={r['id']:r['username'] for r in database.rows('SELECT id,username FROM users ORDER BY username')}
    found={uid:{'id':uid,'username':name,'kind':'actual','count':0} for uid,name in actual.items()}
    for _,_,_,row in listed_catalog():
        uid=row.get('user_id') or ''
        if not uid:continue
        if uid not in found:found[uid]={'id':uid,'username':row.get('metadata',{}).get('username') or uid,'kind':'synthetic','count':0}
        found[uid]['count']+=1
    return {'users':sorted(found.values(),key=lambda r:(r['kind']!='actual',r['username']))}


def list_runs(query='',origin='all',state='all',offset=0,limit=50,user_id='',actual_users=None,agent='all',database=None):
    actual_users=actual_users or {}
    result=[];entries=catalog();listed=listed_catalog(entries)
    from .eval_subagents import parent_prompts,origin_key
    parents=parent_prompts([row for _,_,_,row in listed if row.get('metadata',{}).get('subagent_call_id')],entries,database)
    for key,path,index,row in listed:
        metadata=row.get('metadata',{});source=metadata.get('origin','offline_regression' if path.parent.parent==config.RUNTIME/'eval-offline' else 'engineering')
        item={'id':key,'run_id':row.get('run_id'),'scenario_id':row.get('scenario_id'),
            'user_id':row.get('user_id') or '',
            'username':actual_users.get(row.get('user_id')) or metadata.get('username') or row.get('user_id') or 'Unspecified user',
            'repetition':row.get('repetition',1),'origin':source,'batch':path.parent.name,
            'status':status(row),'model_mode':row.get('model_mode'),'model':metadata.get('model','unknown'),
            'duration_seconds':row.get('duration_seconds',0),'prompt':(row.get('prompts') or ['No conversational prompt'])[0][:180],
            'created_at':metadata.get('created_at',path.stat().st_mtime),
            'judge_status':next((e['status'] for e in row.get('evaluations',[]) if e.get('group')=='reference_free'),'NOT_SELECTED')}
        item['agent_role']=metadata.get('agent_role','main' if metadata.get('aster_run_id') else 'other')
        item['parent_aster_run_id']=metadata.get('parent_aster_run_id')
        item['prompt_message_id']=metadata.get('prompt_message_id') or row.get('input_data',{}).get('prompt_message_id')
        if metadata.get('subagent_call_id'):
            item['prompt']=row.get('input_data',{}).get('subagent_payload',{}).get('prompt',item['prompt'])[:180]
            value=parents[origin_key(row)].copy()
            if value['content'] is not None:
                value['truncated']=len(value['content'])>240;value['content']=value['content'][:240]
            item['parent_prompt']=value
        if agent!='all' and item['agent_role']!=agent:continue
        if user_id=='__synthetic__' and (not item['user_id'] or item['user_id'] in actual_users):continue
        if user_id=='__unknown__' and item['user_id']:continue
        if user_id and user_id not in {'__synthetic__','__unknown__'} and item['user_id']!=user_id:continue
        if origin!='all' and source!=origin:continue
        if state!='all' and item['status']!=state:continue
        if query.casefold() not in json.dumps(item).casefold():continue
        result.append(item)
    counts={s:sum(x['status']==s for x in result) for s in ('PASS','FAIL','ERROR','SKIP')}
    return {'items':result[offset:offset+limit],'total':len(result),'counts':counts,'offset':offset,'limit':limit}


def detail(key,database=None):
    entries=catalog();match=next((e for e in entries if e[0]==key),None)
    if not match:raise LookupError('Evaluation run not found')
    _,path,index,row=match
    row=json.loads(json.dumps(row))
    inputs=row.get('input_data') or {}
    if not inputs and row.get('metadata',{}).get('origin')!='production_observation':
        # Older reports have hashes, not snapshots. Reconstruct only exact matches.
        meta=row.get('metadata',{})
        def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        fixtures=_read(config.ROOT/'aster-eval/fixtures/engineering.json') or {}
        for fixture in fixtures.get('fixtures',[]):
            normalized={'id':fixture['id'],'version':fixture['version'],'script':fixture.get('script',[]),
                'seed_facts':fixture.get('seed_facts',[]),'fail_tools':fixture.get('fail_tools',[])}
            normalized['script']=[{'content':m.get('content',''),'tool_calls':m.get('tool_calls',[])} for m in normalized['script']]
            normalized['seed_facts']=[{**f,'owner':f.get('owner','self')} for f in normalized['seed_facts']]
            if digest(normalized)==meta.get('fixture_sha256'):
                inputs={'fixture':normalized,'provenance':'Reconstructed from a fixture matching the recorded SHA-256.','fixture_verified':True}
                break
        if not inputs:inputs={'provenance':'Original fixture snapshot unavailable; current data is not assumed to be the original input.','fixture_verified':False}
    row['input_data']=inputs
    row.update(id=key,batch=path.parent.name,status=status(row))
    from .eval_subagents import attach
    return attach(row,entries,database)


def observer_config():
    return _read(config.RUNTIME/'eval-observer-config.json') or {'enabled':False,'judge':False,'judge_model':config.MODEL}


def _process():
    state=_read(config.RUNTIME/'eval-observer-process.json') or {}
    pid=state.get('pid')
    if not isinstance(pid,int):return None
    result=subprocess.run(['/bin/ps','-p',str(pid),'-o','command='],capture_output=True,text=True)
    if 'aster_eval.observe' in result.stdout and str(config.RUNTIME) in result.stdout:return pid
    return None


def observer_status():
    value=observer_config();pid=_process()
    state=config.RUNTIME/'eval-observer.sqlite'
    value.update(running=bool(pid),queued=0,completed=0,last_heartbeat=None)
    if state.exists():
        try:
            with sqlite3.connect(f'file:{state}?mode=ro',uri=True) as c:
                value['queued']=c.execute("SELECT count(*) FROM jobs WHERE state!='completed'").fetchone()[0]
                value['completed']=c.execute("SELECT count(*) FROM jobs WHERE state='completed'").fetchone()[0]
                row=c.execute("SELECT value FROM settings WHERE key='heartbeat'").fetchone()
                if row:value['last_heartbeat']=float(row[0])
        except sqlite3.Error:pass
    return value


def configure_observer(enabled,judge=True,subagent_judge=None):
    previous=observer_config();pid=_process()
    if subagent_judge is None:subagent_judge=previous.get('subagent_judge',False)
    if subagent_judge and not judge:raise ValueError('Enable LLM judging before enabling subagent LLM judgments')
    requested={'enabled':enabled,'judge':judge,'subagent_judge':subagent_judge,'judge_model':config.MODEL}
    if enabled:
        if previous.get('enabled') and 'start_after_id' in previous:requested['start_after_id']=previous['start_after_id']
        else:
            with sqlite3.connect(f"file:{config.RUNTIME/'application.sqlite'}?mode=ro",uri=True) as source:
                requested['start_after_id']=source.execute('SELECT coalesce(max(id),0) FROM messages').fetchone()[0]
    if enabled:
        executable=config.RUNTIME/'eval-venv/bin/python'
        if not executable.exists():raise ValueError('Independent evaluation environment is not installed')
    if pid and (not enabled or previous.get('judge')!=judge):
        os.kill(pid,signal.SIGTERM)
        for _ in range(30):
            if _process() is None:break
            time.sleep(.1)
        if _process():raise ValueError('Observer is stopping; retry shortly')
        pid=None
    path=config.RUNTIME/'eval-observer-config.json';path.write_text(json.dumps(requested));path.chmod(0o600)
    if enabled and not pid:
        log=config.RUNTIME/'eval-observer.log'
        with log.open('ab') as output:
            log.chmod(0o600)
            args=[str(config.RUNTIME/'eval-venv/bin/python'),'-m','aster_eval.observe','--runtime',str(config.RUNTIME)]
            if judge:args+=['--judge',config.MODEL,'--keychain']
            process=subprocess.Popen(args,cwd=config.ROOT,stdout=output,stderr=output,start_new_session=True)
        target=config.RUNTIME/'eval-observer-process.json'
        target.write_text(json.dumps({'pid':process.pid,'started_at':time.time()}));target.chmod(0o600)
    return observer_status()


def offline_status():
    state=_read(config.RUNTIME/'eval-offline-state.json') or {}
    process=_read(config.RUNTIME/'eval-offline-process.json') or {}
    pid=process.get('pid');running=False
    if isinstance(pid,int):
        result=subprocess.run(['/bin/ps','-p',str(pid),'-o','command='],capture_output=True,text=True)
        running='aster_eval.watch' in result.stdout and str(config.RUNTIME) in result.stdout
    return {**state,'running':running}


def enable_offline():
    if not offline_status()['running']:
        executable=config.RUNTIME/'eval-venv/bin/python'
        if not executable.exists():raise ValueError('Evaluation environment is unavailable')
        with (config.RUNTIME/'eval-offline.log').open('ab') as output:
            process=subprocess.Popen([str(executable),'-m','aster_eval.watch','--repo',str(config.ROOT),'--runtime',str(config.RUNTIME)],cwd=config.ROOT,stdout=output,stderr=output,start_new_session=True)
        path=config.RUNTIME/'eval-offline-process.json';path.write_text(json.dumps({'pid':process.pid}));path.chmod(0o600)
    return offline_status()
