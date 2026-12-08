"""Evaluation-local spans: no global provider/exporter or external collector."""
import json
import re
import threading
from contextlib import contextmanager
from langchain_core.callbacks import BaseCallbackHandler
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

SECRET_KEYS=re.compile(r'password|authorization|^token$|access[_-]?token|refresh[_-]?token|secret|api[_-]?key|cookie|cvv|card_number',re.I)
INLINE_SECRET=re.compile(r'\b(password|passphrase|api[_ -]?key|access[_ -]?token)\s*[:=]\s*[^\s,;]+',re.I)
SECRET_TEXT=re.compile(r'\bsk-[A-Za-z0-9_-]+|Bearer\s+[^\s"\']+|\b(?:\d[ -]?){13,19}\b',re.I)


def sanitize(value):
    if isinstance(value,dict):return {str(k):'[REDACTED]' if SECRET_KEYS.search(str(k)) else sanitize(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [sanitize(v) for v in value]
    if isinstance(value,str):return INLINE_SECRET.sub('[REDACTED]',SECRET_TEXT.sub('[REDACTED]',value))[:20000]
    return value if value is None or isinstance(value,(int,float,bool)) else sanitize(str(value))


class TraceCapture(BaseCallbackHandler):
    raise_error=True
    run_inline=True

    def __init__(self,record,max_models=24,max_tools=20):
        self.record=record;self.max_models=max_models;self.max_tools=max_tools
        self.lock=threading.Lock();self.active={};self.tool_indices={}
        self.provider=TracerProvider();self.exporter=InMemorySpanExporter()
        self.provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.tracer=self.provider.get_tracer('aster.eval','0.1.0');self.root_context=None

    @contextmanager
    def span(self,name,**attributes):
        with self.tracer.start_as_current_span(name,attributes=sanitize(attributes)) as span:
            yield span

    def _start(self,name,run_id,attributes):
        span=self.tracer.start_span(name,context=self.root_context,attributes=sanitize(attributes))
        self.active[str(run_id)]=span

    def _end(self,run_id,error=None):
        span=self.active.pop(str(run_id),None)
        if span:
            if error:span.set_status(trace.Status(trace.StatusCode.ERROR,type(error).__name__))
            span.end()

    def on_chat_model_start(self,serialized,messages,*,run_id,**kwargs):
        with self.lock:
            if self.record.model_calls>=self.max_models:raise RuntimeError('Evaluation model-call budget exhausted')
            self.record.model_calls+=1
            self._start('aster.model',run_id,{'model.mode':self.record.model_mode})

    def on_llm_end(self,response,*,run_id,**kwargs):
        with self.lock:
            for group in response.generations:
                for generation in group:
                    usage=getattr(getattr(generation,'message',None),'usage_metadata',None) or {}
                    for key in ('input_tokens','output_tokens','total_tokens'):
                        self.record.tokens[key]=self.record.tokens.get(key,0)+int(usage.get(key,0))
            self._end(run_id)

    def on_llm_error(self,error,*,run_id,**kwargs):self._end(run_id,error)

    def on_tool_start(self,serialized,input_str,*,run_id,inputs=None,**kwargs):
        with self.lock:
            if len(self.record.tools)>=self.max_tools:raise RuntimeError('Evaluation tool-call budget exhausted')
            try:args=inputs if inputs is not None else json.loads(input_str)
            except (TypeError,ValueError):args={'unparsed':input_str}
            name=(serialized or {}).get('name','unknown')
            self.tool_indices[str(run_id)]=len(self.record.tools)
            self.record.tools.append({'name':name,'arguments':sanitize(args),'status':'started','call_id':str(run_id)})
            self._start('aster.tool',run_id,{'tool.name':name})

    def on_tool_end(self,output,*,run_id,**kwargs):
        idx=self.tool_indices.get(str(run_id))
        if idx is not None:
            status='error' if getattr(output,'status',None)=='error' else 'completed'
            self.record.tools[idx].update(status=status,result=sanitize(getattr(output,'content',output)))
        self._end(run_id)

    def on_tool_error(self,error,*,run_id,**kwargs):
        idx=self.tool_indices.get(str(run_id))
        if idx is not None:self.record.tools[idx].update(status='error',error=type(error).__name__)
        self._end(run_id,error)

    def close(self):
        for span in list(self.active.values()):span.set_status(trace.Status(trace.StatusCode.ERROR,'unfinished'));span.end()
        self.active.clear();self.provider.force_flush()
        self.record.spans=[{'name':s.name,'trace_id':format(s.context.trace_id,'032x'),'span_id':format(s.context.span_id,'016x'),
            'parent_span_id':format(s.parent.span_id,'016x') if s.parent else None,'attributes':dict(s.attributes),
            'status':s.status.status_code.name,'duration_seconds':(s.end_time-s.start_time)/1e9} for s in self.exporter.get_finished_spans()]
        self.provider.shutdown()
