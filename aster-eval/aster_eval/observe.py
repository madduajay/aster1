"""Out-of-process, read-only observation of newly completed production prompts.

Never replay the harness. Poll stored evidence after a response; judge on this
worker's event loop. Neither queueing nor inference runs on the Aster request path.
"""
import argparse
import asyncio
import json
import os
import signal
import sqlite3
import time
from pathlib import Path

os.environ.setdefault('DEEPEVAL_TELEMETRY_OPT_OUT','YES')
os.environ.setdefault('CONFIDENT_TRACE_ENABLED','false')
os.environ.setdefault('LANGSMITH_TRACING','false')

from .adapters.tracing import sanitize
from .evaluators.registry import default_registry,Definition,verdict
from .evaluators.trajectory_judges import RUBRICS as TRAJECTORY_METRICS
from .runner.reports import write_reports
from .schemas.models import RunRecord,Scenario


async def run_outcome(s,r):
    observed=r.state.get('run_status')
    if observed=='completed':return verdict(True,'Stored Aster run completed; this does not prove an external action succeeded',['state.run_status'])
    if observed in {'cancelled','interrupted'}:return dict(status='SKIP',reason='Run was cancelled or interrupted; not a completed task')
    return verdict(False,'Stored Aster run did not complete successfully',['state.run_status'])


class Observer:
    def __init__(self,runtime,judge=None):
        self.runtime=Path(runtime);self.source=self.runtime/'application.sqlite'
        self.path=self.runtime/'eval-observer.sqlite';self.output=self.runtime/'eval-observations'
        self.judge=judge;self.registry=default_registry(judge)
        self.registry.register(Definition('run_outcome',run_outcome,('observed_run',)))
        from .subagents import register
        register(self.registry)
        self.runtime.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.execute('CREATE TABLE IF NOT EXISTS dreams(job_id TEXT PRIMARY KEY)')
            c.executescript('CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE IF NOT EXISTS jobs(prompt_id INTEGER PRIMARY KEY,state TEXT NOT NULL);')
            c.execute('CREATE TABLE IF NOT EXISTS subagents(call_id TEXT PRIMARY KEY,state TEXT NOT NULL)')
            c.execute("INSERT OR IGNORE INTO settings VALUES('subagent_since',?)",(str(time.time()),))
            c.execute("INSERT OR IGNORE INTO settings VALUES('started_at',?)",(str(time.time()),))
            c.execute("UPDATE jobs SET state='queued' WHERE state='processing'")
            if not c.execute("SELECT 1 FROM settings WHERE key='cursor'").fetchone():
                with self.read_source() as source:latest=source.execute('SELECT coalesce(max(id),0) FROM messages').fetchone()[0]
                try:latest=json.loads((self.runtime/'eval-observer-config.json').read_text()).get('start_after_id',latest)
                except (OSError,ValueError):pass
                c.execute('INSERT INTO settings VALUES(?,?)',('cursor',str(latest)))
        self.path.chmod(0o600)

    def connect(self):return sqlite3.connect(self.path,timeout=2)
    def read_source(self):
        c=sqlite3.connect(f'file:{self.source}?mode=ro',uri=True,timeout=1);c.row_factory=sqlite3.Row
        c.execute('PRAGMA query_only=ON');return c

    def ingest(self):
        with self.connect() as c:
            cursor=int(c.execute("SELECT value FROM settings WHERE key='cursor'").fetchone()[0])
            with self.read_source() as source:
                rows=source.execute("SELECT id FROM messages WHERE id>? AND role='user' ORDER BY id LIMIT 200",(cursor,)).fetchall()
            for row in rows:c.execute("INSERT OR IGNORE INTO jobs VALUES(?,'queued')",(row['id'],))
            if rows:c.execute("UPDATE settings SET value=? WHERE key='cursor'",(str(rows[-1]['id']),))
            c.execute("INSERT INTO settings VALUES('heartbeat',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(time.time()),))

    def ready(self,mid):
        with self.read_source() as c:
            prompt=c.execute('SELECT m.*,s.user_id,u.username FROM messages m JOIN sessions s ON s.id=m.session_id JOIN users u ON u.id=s.user_id WHERE m.id=?',(mid,)).fetchone()
            if not prompt:return {'removed':True}
            run=c.execute("""SELECT r.* FROM runs r WHERE r.session_id=? AND (EXISTS(
                SELECT 1 FROM events e WHERE e.run_id=r.id AND e.kind='request_message' AND json_extract(e.payload,'$.message_id')=?)
                OR EXISTS(SELECT 1 FROM run_followups f WHERE f.run_id=r.id AND f.message_id=?)) ORDER BY r.created DESC LIMIT 1""",(prompt['session_id'],mid,mid)).fetchone()
            if run and run['status'] in {'running','resuming','approval','input'}:return None
            if run:
                answer=c.execute("SELECT payload FROM events WHERE run_id=? AND kind='answer' ORDER BY id DESC LIMIT 1",(run['id'],)).fetchone()
                if answer:
                    body=json.loads(answer['payload'])
                    response=body if isinstance(body,str) else json.dumps(body)
                else:
                    response=''
                usage=c.execute('SELECT * FROM run_usage WHERE run_id=?',(run['id'],)).fetchone() if c.execute("SELECT 1 FROM sqlite_master WHERE name='run_usage'").fetchone() else None
                return {'prompt':dict(prompt),'response':response,'run':dict(run),'usage':dict(usage) if usage else {}}
            # Commands have no graph run. Bound the response to this exchange.
            answer=c.execute("SELECT content,created FROM messages WHERE session_id=? AND id>? AND role='assistant' ORDER BY id LIMIT 1",(prompt['session_id'],mid)).fetchone()
            if not answer:return None
            return {'prompt':dict(prompt),'response':answer['content'],'run':None,'usage':{}}

    def captured_events(self,run,user):
        path=self.runtime/'eval-context-capture.sqlite'
        if not path.exists() or not run:return []
        try:
            with sqlite3.connect(f'file:{path}?mode=ro',uri=True,timeout=.1) as c:
                return [{'kind':r[0],'payload':json.loads(r[1]),'created':r[2]} for r in c.execute('SELECT kind,payload,created FROM trace_events WHERE run_id=? AND user_id=? ORDER BY id',(run,user))]
        except (sqlite3.Error,ValueError):return []

    @staticmethod
    def tools_from(events):
        from .evaluators.tool_results import business_failures
        tools={}
        for e in events:
            p=e['payload'];cid=p.get('call_id')
            if e['kind']=='tool_start':tools[cid]={**p,'status':'started'}
            elif e['kind'] in {'tool_end','tool_error'} and cid in tools:
                tools[cid].update(p)
                tools[cid]['status']='error' if e['kind']=='tool_error' or p.get('status')=='error' else 'completed'
        for tool in tools.values():tool['business_failures']=business_failures(tool.get('result'))
        return list(tools.values())

    def captured_context(self,run,prompt):
        path=self.runtime/'eval-context-capture.sqlite'
        if not path.exists() or not run:return None
        try:
            with sqlite3.connect(f'file:{path}?mode=ro',uri=True,timeout=.1) as c:
                c.row_factory=sqlite3.Row
                row=c.execute('SELECT * FROM contexts WHERE run_id=? AND user_id=? AND session_id=? AND message_id=? ORDER BY captured_at DESC LIMIT 1',(run,prompt['user_id'],prompt['session_id'],prompt['id'])).fetchone()
                if row:
                    value=json.loads(row['payload']);reference=value.pop('_eval_trace',None)
                    payload=value if value.pop('_eval_capture_version',None)==2 else {'shared_memory':value}
                    return {'payload':payload,'retrieval_trace':reference,'captured_at':row['captured_at'],'message_id':row['message_id'],'run_id':run}
        except (sqlite3.Error,ValueError):pass
        return None

    def retrieval_trace(self,reference,user,session):
        from personal_agent.eval_capture import read_retrieval_trace
        return read_retrieval_trace(self.runtime,reference,user,session)

    async def process(self,mid,data):
        if data.get('removed'):
            with self.connect() as c:c.execute("UPDATE jobs SET state='completed' WHERE prompt_id=?",(mid,))
            return
        target=self.output/f'prompt-{mid}'
        if target.exists():
            # A crash between atomic publication and job completion must not re-judge.
            with self.connect() as c:c.execute("UPDATE jobs SET state='completed' WHERE prompt_id=?",(mid,))
            return
        prompt=data['prompt'];run=data['run'];usage=data['usage']
        with self.connect() as c:c.execute("UPDATE jobs SET state='processing' WHERE prompt_id=?",(mid,))
        captured=self.captured_context(run['id'] if run else None,prompt)
        events=self.captured_events(run['id'] if run else None,prompt['user_id'])
        if run and not captured:
            await asyncio.sleep(.2)
            captured=self.captured_context(run['id'],prompt);events=self.captured_events(run['id'],prompt['user_id'])
        trace_complete=any(e['kind']=='trace_begin' for e in events) and any(e['kind']=='trace_end' for e in events) and not any(e['payload'].get('capture_incomplete') or e['payload'].get('truncated') for e in events)
        with self.read_source() as source:
            tables={r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            browser=[dict(r) for r in source.execute('SELECT id,objective,status,result FROM browser_use_tasks WHERE run_id=? AND user_id=?',(run['id'],prompt['user_id']))] if run and 'browser_use_tasks' in tables else []
            actions=[dict(r) for r in source.execute('SELECT a.operation,a.category,a.status,a.decision,a.description FROM browser_use_actions a JOIN browser_use_tasks t ON t.id=a.task_id WHERE t.run_id=? AND t.user_id=? ORDER BY a.id',(run['id'],prompt['user_id']))] if run and {'browser_use_tasks','browser_use_actions'}.issubset(tables) else []
        delegations=[]
        availability=self.runtime/'availability.sqlite'
        if availability.exists():
            with sqlite3.connect(f'file:{availability}?mode=ro',uri=True) as delegated:
                for role,envelope,result in delegated.execute('SELECT role,envelope,result FROM tasks WHERE user_id=? AND session_id=?',(prompt['user_id'],prompt['session_id'])):
                    envelope=json.loads(envelope)
                    if envelope.get('source_message_id')==mid:delegations.append({'role':role,'envelope':envelope,'result':json.loads(result)})
        record=RunRecord(run_id='observed-prompt-'+str(mid),scenario_id='ASTER-PROMPT-'+str(mid),repetition=1,
            mode='restricted_live',model_mode='production_observation',user_id=prompt['user_id'],session_ids=[prompt['session_id']],
            prompts=[sanitize(prompt['content'])],responses=[sanitize(data['response'])],model_calls=usage.get('model_calls',0),
            contexts=[captured['payload']] if captured else [],tools=self.tools_from(events),
            evidence=['responses','observed_run']+(['contexts'] if captured else [])+(['tools'] if trace_complete else []),state={'subagent_tasks':sanitize(delegations),'browser_tasks':sanitize(browser),'browser_actions':sanitize(actions),'run_status':run['status'] if run else 'completed'},
            input_data={'provenance':'Read-only observation of a completed Aster exchange; not replayed.',
                'context_capture':{k:v for k,v in captured.items() if k!='payload'} if captured else None,
                'retrieval_trace':self.retrieval_trace(captured.get('retrieval_trace') if captured else None,prompt['user_id'],prompt['session_id']),
                'prompt_message_id':mid,'fixture':None,'scenario':None,'fixture_verified':False},
            metadata={'origin':'production_observation','created_at':prompt['created'],'evaluated_at':time.time(),
                'username':prompt['username'],'aster_run_id':run['id'] if run else None,'model':'Aster production model',
                'judge_model':self.judge.get_model_name() if self.judge else None,'judge_calibrated':False,
                'evidence_limits':['Model reasoning is not captured; tool/context evidence is available only when instrumentation completed.','Checks evaluate saved outcomes, not verified external side effects.'],
                'usage':usage,'model_usage_captured':bool(usage),'captured_events':events,'tool_trace_complete':trace_complete},cleaned_up=True)
        if record.input_data['retrieval_trace'].get('status')=='captured':record.evidence.append('retrieval_trace')
        scenario=Scenario(schema_version='1.0',id=record.scenario_id,category='harness',fixture='production_observation',
            mode='restricted_live',steps=[{'type':'prompt','text':'Observed exchange'}],
            evaluators=['response','run_outcome','relevance','context_relevance','memory_coverage','session_context','tool_trace','tool_outcomes','context','retrieval_trace',*TRAJECTORY_METRICS],
            expectations={'context_token_budget':4000})
        if not record.tools:scenario.evaluators.remove('tool_outcomes')
        record.metadata['evaluator_versions']={eid:self.registry.entries[eid].version for eid in scenario.evaluators}
        # Trajectory/context evidence deliberately absent => SKIP, never inferred.
        await self.registry.evaluate(scenario,record)
        record=RunRecord.model_validate(sanitize(record.model_dump()))
        self.output.mkdir(parents=True,exist_ok=True);self.output.chmod(0o700)
        staging=self.output/('pending-'+str(mid))
        if staging.exists():
            import shutil
            shutil.rmtree(staging)
        write_reports(staging,[record]);staging.rename(target)
        with self.connect() as c:c.execute("UPDATE jobs SET state='completed' WHERE prompt_id=?",(mid,))

    async def process_dreams(self):
        with self.connect() as c:
            since=float(c.execute("SELECT value FROM settings WHERE key='started_at'").fetchone()[0])
            seen={r[0] for r in c.execute('SELECT job_id FROM dreams')}
        with self.read_source() as source:
            jobs=[dict(r) for r in source.execute("SELECT * FROM memory_dream_runs WHERE created>=? AND state IN ('completed','failed') ORDER BY created LIMIT 100",(since,))]
        for job in jobs:
            if job['id'] in seen:continue
            events=self.captured_events(job['id'],job['user_id'])
            with self.read_source() as source:
                proposals=[dict(r) for r in source.execute('SELECT kind,payload,status,reason FROM memory_dream_proposals WHERE run_id=? ORDER BY created',(job['id'],))]
                for proposal in proposals:
                    try:proposal['payload']=json.loads(proposal['payload'])
                    except ValueError:pass
            target=self.output/('dream-'+__import__('hashlib').sha256(job['id'].encode()).hexdigest()[:24])
            if not target.exists():
                r=RunRecord(run_id=job['id'],scenario_id='DREAM-'+job['stage'],repetition=1,mode='restricted_live',model_mode='production_observation',user_id=job['user_id'],
                    responses=[json.dumps({'job_status':job['state'],'accepted':sum(p['status']=='accepted' for p in proposals),'rejected':sum(p['status']=='rejected' for p in proposals)})],
                    tools=self.tools_from(events),evidence=['observed_run'],state={'run_status':job['state'],'proposals':sanitize(proposals),'snapshots':[e for e in events if e['kind'] in {'dream_before','dream_after'}]},
                    input_data={'provenance':'Observed actual dreaming job. Never triggered or replayed by evaluation.','batch':[e for e in events if e['kind']=='dream_input']},
                    metadata={'origin':'production_observation','created_at':job['created'],'dream_stage':job['stage'],'dream_job':job,'captured_events':events,'judge_calibrated':False},cleaned_up=True)
                s=Scenario(schema_version='1.0',id='DREAM-'+job['stage'],category='memory',fixture='observed_dream',steps=[{'type':'run_light_dreaming' if job['stage']=='D1' else 'run_deep_dreaming'}],evaluators=['run_outcome'])
                await self.registry.evaluate(s,r)
                self.output.mkdir(parents=True,exist_ok=True)
                staging=self.output/('pending-'+target.name)
                if staging.exists():
                    import shutil
                    shutil.rmtree(staging)
                write_reports(staging,[r]);staging.rename(target)
            with self.connect() as c:c.execute('INSERT OR IGNORE INTO dreams VALUES(?)',(job['id'],))

    async def tick(self):
        self.ingest()
        await self.process_dreams()
        with self.connect() as c:jobs=c.execute("SELECT prompt_id FROM jobs WHERE state='queued' ORDER BY prompt_id LIMIT 50").fetchall()
        for (mid,) in jobs:
            data=self.ready(mid)
            if data is not None:await self.process(mid,data)
        await self.process_subagents()

    async def process_subagents(self):
        from .subagents import attempts
        with self.connect() as c:
            since=float(c.execute("SELECT value FROM settings WHERE key='subagent_since'").fetchone()[0])
            seen={r[0] for r in c.execute("SELECT call_id FROM subagents WHERE state='completed'")}
        for call in attempts(self.runtime,since=since):
            if call['id'] not in seen:await self.process_subagent(call)

    async def process_subagent(self,call,judge_enabled=None):
        from .subagents import record
        import hashlib
        target=self.output/('subagent-'+hashlib.sha256(call['id'].encode()).hexdigest()[:24])
        if not target.exists():
            with self.connect() as c:c.execute("INSERT INTO subagents VALUES(?,'processing') ON CONFLICT(call_id) DO UPDATE SET state='processing'",(call['id'],))
            if judge_enabled is None:
                try:judge_enabled=json.loads((self.runtime/'eval-observer-config.json').read_text()).get('subagent_judge',False)
                except (OSError,ValueError):judge_enabled=False
            judge=self.judge if judge_enabled else None
            from .subagents import register
            registry=default_registry(judge);register(registry)
            r,s=record(call,judge)
            r.metadata['evaluator_versions']={eid:registry.entries[eid].version for eid in s.evaluators}
            await registry.evaluate(s,r)
            r=RunRecord.model_validate(sanitize(r.model_dump()))
            self.output.mkdir(parents=True,exist_ok=True);self.output.chmod(0o700)
            staging=self.output/('pending-'+target.name)
            if staging.exists():
                import shutil
                shutil.rmtree(staging)
            write_reports(staging,[r]);staging.rename(target)
        with self.connect() as c:c.execute("INSERT INTO subagents VALUES(?,'completed') ON CONFLICT(call_id) DO UPDATE SET state='completed'",(call['id'],))

    async def serve(self):
        while True:
            try:await self.tick()
            except asyncio.CancelledError:raise
            except Exception as exc:
                # Only classes: provider exceptions can contain request data.
                print('Observer retry:',type(exc).__name__,flush=True)
                with self.connect() as c:c.execute("UPDATE jobs SET state='queued' WHERE state='processing'")
            await asyncio.sleep(2)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--judge');parser.add_argument('--keychain',action='store_true');args=parser.parse_args()
    async def start():
        judge=None
        if args.judge:
            key=os.environ.get('ASTER_EVAL_OPENAI_API_KEY')
            if not key and args.keychain:
                from personal_agent.config import keychain_key
                key=keychain_key()
            if not key:raise RuntimeError('Judge credential unavailable')
            from .evaluators.semantic import openai_judge
            judge=openai_judge(key,args.judge)
        observer=Observer(args.runtime,judge)
        task=asyncio.create_task(observer.serve())
        for sig in (signal.SIGTERM,signal.SIGINT):asyncio.get_running_loop().add_signal_handler(sig,task.cancel)
        try:await task
        except asyncio.CancelledError:pass
    import fcntl
    args.runtime.mkdir(parents=True,exist_ok=True)
    with (args.runtime/'eval-observer-worker.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        asyncio.run(start())

if __name__=='__main__':main()
