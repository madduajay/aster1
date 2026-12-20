"""Bounded observed specialist steps; no evaluator runs on the request path."""
import json,time,re
from contextvars import ContextVar
from contextlib import contextmanager
from personal_agent.eval_capture import redact

current=ContextVar('specialist_execution',default=None)
parent=ContextVar('specialist_step_parent',default=None)


def bounded(value):
    def credentials(item):
        if isinstance(item,dict):return {str(k):'[REDACTED]' if re.search(r'password|authorization|^token$|secret|api[_-]?key|cookie|cvv|card_number',str(k),re.I) else credentials(v) for k,v in item.items()}
        if isinstance(item,(list,tuple)):return [credentials(v) for v in item]
        return item
    value=credentials(value)
    value=redact(value)
    body=json.dumps(value,ensure_ascii=False,default=str)
    return value if len(body)<=16000 else {'capture_truncated':True,'preview':body[:16000]}


class Recorder:
    def __init__(self):self.steps=[];self.truncated=False;self.started=time.time()
    def begin(self,name,kind,arguments=None):
        if len(self.steps)>=512:self.truncated=True;return None
        row={'id':'step-'+str(len(self.steps)+1),'sequence':len(self.steps)+1,'parent_id':parent.get(),
            'name':name,'kind':kind,'arguments':bounded(arguments or {}),'started_at':time.time(),'status':'started'}
        self.steps.append(row);return row
    def finish(self,row,result=None,error=None):
        if row is None:return
        row.update(completed_at=time.time(),status='error' if error else 'completed')
        row['duration_seconds']=round(row['completed_at']-row['started_at'],4)
        if error:row['error']=type(error).__name__ if isinstance(error,BaseException) else str(error)
        if result is not None:row['result']=bounded(result)
        if any(isinstance(row.get(k),dict) and row[k].get('capture_truncated') for k in ('arguments','result')):self.truncated=True
    def snapshot(self,complete=True):
        return {'version':1,'started_at':self.started,'completed_at':time.time(),'complete':complete and not self.truncated,
            'truncated':self.truncated,'steps':self.steps,
            'scope':'Observed planning decisions, tools, research and provider calls; hidden reasoning is not captured.'}


@contextmanager
def step(name,kind,arguments=None):
    recorder=current.get();row=recorder.begin(name,kind,arguments) if recorder else None
    token=parent.set(row['id'] if row else parent.get())
    result={}
    try:yield result
    except BaseException as exc:
        if recorder:recorder.finish(row,error=exc)
        raise
    else:
        if recorder:recorder.finish(row,result=result.get('result'),error=result.get('error'))
    finally:parent.reset(token)


async def response(client,name,kind,**kwargs):
    with step(name,kind,{k:kwargs[k] for k in ('model','input','instructions','tools','text') if k in kwargs}) as observed:
        result=await client.responses.create(**kwargs)
        details=getattr(result,'incomplete_details',None)
        observed['result']={'text':result.output_text,'response_status':getattr(result,'status',None),
            'incomplete_reason':getattr(details,'reason',None)}
        return result
