"""Debounced, one-at-a-time offline regressions in a separate child process."""
import argparse
import asyncio
import hashlib
import json
import os
import time
from pathlib import Path


def source_fingerprint(repo):
    paths=[]
    for folder in ('personal_agent','availability','static','tests','aster-eval/aster_eval','aster-eval/tests','aster-eval/datasets/engineering','aster-eval/fixtures'):
        paths.extend(p for p in (repo/folder).rglob('*') if p.is_file() and p.suffix in {'.py','.js','.css','.html','.json','.yaml','.yml'} and '__pycache__' not in p.parts)
    h=hashlib.sha256()
    for p in sorted(paths):h.update(str(p.relative_to(repo)).encode());h.update(p.read_bytes())
    return h.hexdigest()


def atomic_json(path,value):
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(value));temp.chmod(0o600);temp.replace(path)


class Watcher:
    def __init__(self,repo,runtime,settle=10):
        self.repo=Path(repo);self.runtime=Path(runtime);self.settle=settle
        self.state_path=self.runtime/'eval-offline-state.json'
        try:self.state=json.loads(self.state_path.read_text())
        except (OSError,ValueError):self.state={}
        self.pending=None;self.changed=0

    async def evaluate(self,digest):
        output=self.runtime/'eval-offline'/('code-'+digest[:12]+'-'+str(int(time.time())))
        self.state.update(state='running',source_sha256=digest,started_at=time.time(),heartbeat=time.time());atomic_json(self.state_path,self.state)
        executable=self.runtime/'eval-venv/bin/python'
        env={**os.environ,'DEEPEVAL_TELEMETRY_OPT_OUT':'YES','CONFIDENT_TRACE_ENABLED':'false','LANGSMITH_TRACING':'false'}
        process=await asyncio.create_subprocess_exec(str(executable),'-m','aster_eval','run','--model','scripted','--mode','mock','--output',str(output),cwd=self.repo,env=env,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT)
        try:
            async with asyncio.timeout(120):text,_=await process.communicate()
        except BaseException:
            process.kill();await process.wait();raise
        path=output/'report.json'
        if not path.exists():
            from .runner.reports import write_reports
            from .schemas.models import RunRecord
            from .adapters.tracing import sanitize
            r=RunRecord(run_id='offline-'+digest[:16],scenario_id='OFFLINE-RUNNER',repetition=1,mode='mock',model_mode='scripted',execution_error='RunnerError',
                unavailable=[sanitize(text.decode(errors='replace')[-2000:])],metadata={'created_at':time.time(),'origin':'offline_regression','source_sha256':digest})
            write_reports(output,[r])
        report=json.loads(path.read_text());regressions=[];baseline_note='First offline baseline'
        previous=self.state.get('last_report')
        if previous and Path(previous).exists():
            from .runner.reports import compare_baseline
            from .schemas.models import RunRecord
            try:
                regressions=compare_baseline([RunRecord.model_validate(r) for r in report['runs']],previous)
                baseline_note='Compared with '+Path(previous).parent.name
            except ValueError:baseline_note='Baseline not comparable: dataset, fixture or evaluator configuration changed'
        report['summary']['regressions']=regressions
        report['summary']['baseline_note']=baseline_note
        if regressions:report['summary']['exit_code']=max(1,report['summary']['exit_code'])
        for run in report['runs']:run['metadata'].update(origin='offline_regression',watched_source_sha256=digest)
        path.write_text(json.dumps(report,indent=2));path.chmod(0o600)
        self.state.update(state='watching',last_completed_hash=digest,last_report=str(path),last_exit_code=report['summary']['exit_code'],completed_at=time.time(),heartbeat=time.time())
        atomic_json(self.state_path,self.state)

    async def tick(self):
        digest=source_fingerprint(self.repo);now=time.monotonic()
        if digest!=self.pending:self.pending=digest;self.changed=now
        self.state.update(heartbeat=time.time(),state='settling' if digest!=self.state.get('last_completed_hash') else 'watching')
        atomic_json(self.state_path,self.state)
        if digest!=self.state.get('last_completed_hash') and now-self.changed>=self.settle:await self.evaluate(digest)

    async def serve(self):
        while True:
            try:await self.tick()
            except asyncio.CancelledError:raise
            except Exception as exc:
                self.state.update(state='error',error=type(exc).__name__,heartbeat=time.time());atomic_json(self.state_path,self.state)
            await asyncio.sleep(3)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--repo',type=Path,required=True);parser.add_argument('--runtime',type=Path,required=True)
    args=parser.parse_args()
    async def start():
        import signal
        task=asyncio.create_task(Watcher(args.repo,args.runtime).serve())
        for sig in (signal.SIGTERM,signal.SIGINT):asyncio.get_running_loop().add_signal_handler(sig,task.cancel)
        try:await task
        except asyncio.CancelledError:pass
    import fcntl
    with (args.runtime/'eval-offline-worker.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        asyncio.run(start())

if __name__=='__main__':main()
