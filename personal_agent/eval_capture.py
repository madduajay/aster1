"""Best-effort, non-blocking Context Builder handoff. No inference on chat path."""
import json
import queue
import re
import sqlite3
import threading
import time
from . import config

_workers={};_lock=threading.Lock()


def redact(value, *, max_string=40000):
    if isinstance(value,dict):
        return {str(k):'[REDACTED]' if re.search(r'password|authorization|^token$|api[_-]?key|access[_-]?token|cookie|cvv|card_number',str(k),re.I) else redact(v,max_string=max_string) for k,v in value.items()}
    if isinstance(value,list):return [redact(x,max_string=max_string) for x in value]
    if isinstance(value,str):
        value=re.sub(r'\bsk-[A-Za-z0-9_-]+|Bearer\s+[^\s"\']+|\b(?:\d[ -]?){13,19}\b','[REDACTED]',value,flags=re.I)
        return re.sub(r'\b(password|passphrase|api[_ -]?key|access[_ -]?token)\s*[:=]\s*[^\s,;]+','[REDACTED]',value,flags=re.I)[:max_string]
    return value


class Capture:
    def __init__(self,runtime):
        self.runtime=runtime;self.queue=queue.Queue(maxsize=128);self.enabled=False;self.checked=0;self.dropped=set()
        self.thread=threading.Thread(target=self.loop,name='aster-eval-context-capture',daemon=True);self.thread.start()

    def active(self):
        if time.monotonic()-self.checked>2:
            self.checked=time.monotonic()
            try:self.enabled=bool(json.loads((self.runtime/'eval-observer-config.json').read_text()).get('enabled'))
            except (OSError,ValueError):self.enabled=False
        return self.enabled

    def loop(self):
        path=self.runtime/'eval-context-capture.sqlite'
        while True:
            kind,value=self.queue.get()
            try:
                with sqlite3.connect(path,timeout=.2) as c:
                    c.execute('PRAGMA journal_mode=WAL')
                    c.execute('CREATE TABLE IF NOT EXISTS trace_events(id INTEGER PRIMARY KEY AUTOINCREMENT,run_id TEXT,user_id TEXT,kind TEXT,payload TEXT,created REAL)')
                    c.execute('CREATE TABLE IF NOT EXISTS contexts(run_id TEXT,user_id TEXT,session_id TEXT,message_id INTEGER,payload TEXT,captured_at REAL,PRIMARY KEY(run_id,message_id,captured_at))')
                    if kind=='context':c.execute('INSERT OR REPLACE INTO contexts VALUES(?,?,?,?,?,?)',value)
                    else:
                        if value[2]=='trace_end' and value[0] in self.dropped:
                            payload=json.loads(value[3]);payload['capture_incomplete']=True
                            value=(*value[:3],json.dumps(payload),value[4])
                        c.execute('INSERT INTO trace_events(run_id,user_id,kind,payload,created) VALUES(?,?,?,?,?)',value)
                    c.execute('DELETE FROM contexts WHERE captured_at<?',(time.time()-7*86400,))
                    c.execute('DELETE FROM trace_events WHERE created<?',(time.time()-7*86400,))
                path.chmod(0o600)
            except Exception:self.dropped.add(value[0]) # Missing capture is SKIP downstream, never a chat failure.
            finally:self.queue.task_done()

    def put(self,user,session,run,message,context,retrieval_trace=None,force=False):
        if (not force and not self.active()) or context is None:return
        try:
            payload=json.dumps(redact({**context,'_eval_trace':retrieval_trace} if retrieval_trace else context),ensure_ascii=False)
            if len(payload)>150000:
                self.dropped.add(run);return
            self.queue.put_nowait(('context',(run,user,session,message,payload,time.time())))
        except queue.Full:self.dropped.add(run)
        except Exception:pass


def capture_context(user,session,run,message,context,retrieval_trace=None,*,harness_context=None,force=False,delivery='initial'):
    """A bounded local handoff; all database I/O is on the capture thread."""
    try:
        runtime=config.RUNTIME
        # A disabled observer adds no capture thread or storage.
        if runtime not in _workers:
            settings=runtime/'eval-observer-config.json'
            if not force and not settings.exists():return
            with _lock:
                if runtime not in _workers:_workers[runtime]=Capture(runtime)
        if harness_context is not None:
            from .conversation_context import visible_dialogue,request_focus
            dialogue,truncated=visible_dialogue(harness_context)
            context={'_eval_capture_version':2,'shared_memory':context,'conversation':dialogue,
                'conversation_truncated':truncated,'request_focus':request_focus(harness_context),
                'task_context':{k:harness_context[k] for k in ('clock','travel_draft','spending_task','travel_date_resolution') if k in harness_context}}
            context.update(memory_snapshot_version=1,delivery=delivery,supplied_to_harness=delivery in {'initial','followup_reusing_run_context','followup_resolved_context','system1_middleware','system1_handoff'},
                short_term={k:harness_context[k] for k in ('current_user_message','summary','covered_through_message',
                    'latest_summary_coverage','recent_messages','unsummarized_messages','active_request_messages','combined_user_request') if k in harness_context},
                legacy_facts=harness_context.get('long_term_facts',[]),legacy_profile=harness_context.get('consolidated_profile'),
                session_recall=harness_context.get('session_recall'),resolved_context=harness_context.get('active_context'),
                memory_publication=harness_context.get('memory_publication'),
                uncovered_memory_events=harness_context.get('uncovered_memory_events',[]))
        _workers[runtime].put(user,session,run,message,context,retrieval_trace,force)
    except Exception:pass


def capture_event(user,run,kind,payload,*,force=False):
    try:
        runtime=config.RUNTIME
        if runtime not in _workers:
            if not force and not (runtime/'eval-observer-config.json').exists():return
            with _lock:
                if runtime not in _workers:_workers[runtime]=Capture(runtime)
        worker=_workers[runtime]
        if force or worker.active():
            if kind=='trace_end':payload={**payload,'capture_incomplete':run in worker.dropped}
            encoded=json.dumps(redact(payload),ensure_ascii=False)
            if len(encoded)>150000:
                worker.dropped.add(run)
                encoded=json.dumps({'truncated':True,'call_id':payload.get('call_id'),'reason':'Capture size limit exceeded'})
            worker.queue.put_nowait(('event',(run,user,kind,encoded,time.time())))
    except queue.Full:
        worker.dropped.add(run)
    except Exception:pass


async def observed_tool(user,run,request,handler):
    call=request.tool_call
    memory_call=call['name'] in {'retrieve_shared_memory','aggregate_spending'}
    capture_event(user,run,'tool_start',{'name':call['name'],'arguments':call.get('args',{}),'call_id':call['id']},force=memory_call)
    try:result=await handler(request)
    except BaseException as exc:
        capture_event(user,run,'tool_error',{'call_id':call['id'],'error':type(exc).__name__},force=memory_call)
        raise
    capture_event(user,run,'tool_end',{'call_id':call['id'],'status':getattr(result,'status','completed'),'result':getattr(result,'content',str(result))},force=memory_call)
    return result


def dream_snapshot(db,user,stage,job,phase):
    try:
        if not (config.RUNTIME/'eval-observer-config.json').exists():return
        counts={t:db.one('SELECT count(*) n FROM '+t+' WHERE user_id=?',(user,))['n'] for t in ('memory_l1','memory_l1_embeddings','memory_l2_entities','memory_l2_edges','memory_l3')}
        capture_event(user,job,'dream_'+phase,{'stage':stage,'counts':counts,'profile':db.one('SELECT summary FROM memory_l3 WHERE user_id=?',(user,))})
    except Exception:pass


def evaluation_enabled():
    worker=_workers.get(config.RUNTIME)
    if worker:return worker.active()
    try:return bool(json.loads((config.RUNTIME/'eval-observer-config.json').read_text()).get('enabled'))
    except (OSError,ValueError):return False


def capture_retrieval(user,trace):
    """Chunk a complete redacted trace into the existing asynchronous evidence sink."""
    import uuid
    if not evaluation_enabled():return None
    reference=uuid.uuid4().hex
    try:
        encoded=json.dumps(redact(trace),ensure_ascii=False,allow_nan=False)
        parts=[encoded[i:i+24000] for i in range(0,len(encoded),24000)]
        if len(parts)>96:return None
        capture_event(user,'retrieval:'+reference,'retrieval_begin',{'parts':len(parts)})
        worker=_workers.get(config.RUNTIME)
        if worker is None:return None
        for i,part in enumerate(parts):
            # The object was redacted BEFORE JSON encoding. Redacting JSON chunks
            # again could corrupt numeric scores into invalid JSON.
            worker.queue.put_nowait(('event',('retrieval:'+reference,user,'retrieval_part',json.dumps({'part':i,'total':len(parts),'data':part}),time.time())))
        capture_event(user,'retrieval:'+reference,'retrieval_end',{'parts':len(parts)})
        return reference
    except Exception:return None


def read_retrieval_trace(runtime,reference,user,session,*,_depth=0):
    """Owner report reader; a cache hit reuses the original immutable build trace."""
    missing={'status':'unavailable','reason':'No retrieval trace was captured for this context','cache_hit':(reference or {}).get('cache_hit')}
    if _depth>1:return missing
    if not reference or not reference.get('id'):return missing
    path=runtime/'eval-context-capture.sqlite'
    if not path.exists():return missing
    try:
        with sqlite3.connect(f'file:{path}?mode=ro',uri=True,timeout=.2) as c:
            rows=c.execute("SELECT kind,payload FROM trace_events WHERE run_id=? AND user_id=? AND kind IN ('retrieval_part','retrieval_end') ORDER BY id",('retrieval:'+reference['id'],user)).fetchall()
        parts={};total=None
        for kind,raw in rows:
            p=json.loads(raw)
            if kind=='retrieval_part':parts[p['part']]=p['data']
            else:total=p['parts']
        if total is None or set(parts)!=set(range(total)):return {'status':'incomplete','reason':'Trace capture is incomplete or expired','cache_hit':reference.get('cache_hit')}
        value=json.loads(''.join(parts[i] for i in range(total)))
        if value.get('retrieval',{}).get('scope')!={'user_id':user,'session_id':session}:return {'status':'unavailable','reason':'Trace scope did not match the prompt'}
        if value.get('context_lookups'):
            components=[{'lookup':lookup,'trace':read_retrieval_trace(runtime,lookup,user,session,_depth=_depth+1)}
                for lookup in value['context_lookups']]
            value['component_traces']=components
            if any(c['trace']['status']!='captured' for c in components):
                return {'status':'incomplete','reason':'One or more component retrieval traces are unavailable',**value}
            candidates={};rankings=[];profiles=[];graph={}
            for component in components:
                retrieval=component['trace'].get('retrieval',{})
                for note in retrieval.get('candidate_pool',[]):candidates[note['id']]=note
                rankings.extend({**row,'context_label':component['lookup']['context_label']} for row in retrieval.get('ranking',[]))
                profile=retrieval.get('l3_candidate',{}).get('text','')
                if profile and profile not in profiles:profiles.append(profile)
                for edge in retrieval.get('graph_pool',[]):graph[edge['id']]=edge
            value['retrieval'].update(candidate_pool=list(candidates.values()),ranking=rankings,
                l3_candidate={'text':'\n\n'.join(profiles)},graph_pool=list(graph.values()),
                ranking_policy={'method':'independent_context_rankings','merge':'round_robin_notes_single_token_budget'})
        return {'status':'captured','reference':reference['id'],'cache_hit':reference.get('cache_hit',False),**value}
    except (sqlite3.Error,ValueError,KeyError):return {'status':'incomplete','reason':'Trace data could not be decoded'}
