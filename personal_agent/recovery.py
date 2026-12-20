"""Per-run no-progress recovery ledger; never repeat uncertain side effects."""
import hashlib
import json

HARD={'error','failed','rejected','blocked','requires_correction','needs_revision'}
SOFT={'needs_checks','needs_research','needs_plan','planning_gap'}
NEEDS_INPUT={'needs_input','needs_clarification'}
PROGRESS_TOOLS={'web_search','task','delegate_dining','delegate_travel','compose_trip','browser_task'}
TRANSIENT={'TimeoutError','ReadTimeout','ConnectTimeout','ConnectionError','ConnectError','ServiceUnavailable','RateLimitError'}


def stable(value):
    if isinstance(value,dict):return {k:stable(v) for k,v in value.items() if k not in {'checked_at','created','updated','request_id','query_id','run_id'}}
    if isinstance(value,list):return [stable(v) for v in value]
    return value


def outcome(value):
    from langgraph.types import Command
    if isinstance(value,Command):
        messages=(value.update or {}).get('messages',[]) if isinstance(value.update,dict) else []
        tool=next((m for m in reversed(messages) if getattr(m,'type',None)=='tool'),None)
        if tool is not None:value=tool
    if getattr(value,'status',None)=='error':return 'hard',{'status':'error'}
    if hasattr(value,'content'):value=value.content
    if isinstance(value,str):
        try:value=json.loads(value)
        except (ValueError,TypeError):return None,None
    if not isinstance(value,dict):return None,None
    rows=value.get('results') or value.get('meals') or []
    states=[value]+[r for r in rows if isinstance(r,dict)]
    for statuses,kind in [(NEEDS_INPUT,'input'),(HARD,'hard'),(SOFT,'soft')]:
        if any(r.get('status') in statuses for r in states):return kind,value
    return None,value


class RecoveryLedger:
    def __init__(self,db,run,message_id=None):self.db,self.run,self.message_id=db,run,message_id

    def records(self):
        rows=[json.loads(r['payload']) for r in self.db.rows("SELECT payload FROM events WHERE run_id=? AND kind='tool_recovery_outcome' ORDER BY id",(self.run,))]
        return [r for r in rows if self.message_id is None or r.get('message_id')==self.message_id]

    def emit(self,value):
        self.db.event(self.run,'tool_recovery_outcome',{**value,'message_id':self.message_id})

    def state(self):
        counts={};blocked=set()
        for r in self.records():
            name=r['tool']
            if r['kind']=='progress':
                counts={k:v for k,v in counts.items() if k[1]!='soft'}
            elif r['kind'] in {'stopped','uncertain'}:blocked.add(name)
            else:
                key=(name,r['kind']);counts[key]=counts.get(key,0)+1
                if counts[key]>=2:blocked.add(name)
        return blocked

    def before(self,name,args):
        if name in self.state():return {'status':'recovery_stopped','message':'This tool made no progress after bounded repair, or requires essential user input. Preserve successes. Ask only for unresolved essential fields; otherwise report the specific partial-result limitation.'}
        digest=hashlib.sha256(json.dumps(args,sort_keys=True,default=str).encode()).hexdigest()
        records=self.records()
        frontier=max((i for i,r in enumerate(records) if r['kind']=='progress'),default=-1)
        if any(r['tool']==name and r.get('arguments_hash')==digest and (r['kind'] in {'input','uncertain'} or r['kind']=='hard' and not r.get('retryable') or r['kind']=='soft' and i>frontier) for i,r in enumerate(records)):
            self.emit({'tool':name,'kind':'stopped','arguments_hash':digest,'reason':'unchanged_failed_arguments'})
            return {'status':'recovery_stopped','message':'Do not repeat unchanged failed arguments. Use the existing validation reason for one concrete correction, or return the specific unresolved gap.'}
        return None

    def record(self,name,args,result):
        kind,value=outcome(result)
        if kind=='hard' and name=='browser_task' and not args.get('inspect_only',False):kind='uncertain'
        if kind is None:
            if name not in PROGRESS_TOOLS:return
            # Only a new structured result can reset a soft composition gap.
            if not value:return
            digest=hashlib.sha256(json.dumps(stable(value),sort_keys=True,default=str).encode()).hexdigest()
            if any(r.get('progress_hash')==digest for r in self.records()):return
            self.emit({'tool':name,'kind':'progress','progress_hash':digest})
            return
        digest=hashlib.sha256(json.dumps(args,sort_keys=True,default=str).encode()).hexdigest()
        rows=[value]+[r for r in (value or {}).get('results',[]) if isinstance(r,dict)]
        retryable=kind=='hard' and (name!='browser_task' or args.get('inspect_only',False)) and any(isinstance(r.get('error'),str) and r['error'] in TRANSIENT for r in rows if isinstance(r,dict))
        self.emit({'tool':name,'kind':kind,'arguments_hash':digest,'retryable':retryable})
