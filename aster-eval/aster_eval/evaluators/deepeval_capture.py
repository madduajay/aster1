"""Observe GEval's actual generated prompts at the custom judge boundary."""
import asyncio
import hashlib

from ..adapters.tracing import INLINE_SECRET,SECRET_TEXT,sanitize

MAX_CAPTURE_CHARS=128000
PROMPT_CHUNK_CHARS=16000


def capturing_judge(delegate,capture):
    from deepeval.models import DeepEvalBaseLLM

    class CapturingJudge(DeepEvalBaseLLM):
        def load_model(self):return None
        def get_model_name(self):return delegate.get_model_name()

        def begin(self,prompt,schema,method):
            if not isinstance(prompt,str):raise ValueError('Unsupported non-text GEval prompt capture')
            # Redact the entire prompt before chunking: secrets can cross chunk boundaries.
            text=INLINE_SECRET.sub('[REDACTED]',SECRET_TEXT.sub('[REDACTED]',prompt))
            calls=capture['calls']
            if len(calls)>=8 or sum(c['prompt_chars'] for c in calls)+len(text)>MAX_CAPTURE_CHARS:
                raise ValueError('DeepEval generated prompt capture budget exceeded; call not sent')
            fields=getattr(schema,'model_fields',{})
            stage='evaluation_steps' if 'steps' in fields else 'scoring' if 'score' in fields else 'judge_call'
            call={'number':len(calls)+1,'stage':stage,'method':method,'status':'started',
                'prompt_chars':len(text),'prompt_sha256':hashlib.sha256(text.encode()).hexdigest(),
                'prompt_chunks':[text[i:i+PROMPT_CHUNK_CHARS] for i in range(0,len(text),PROMPT_CHUNK_CHARS)],
                'redacted':True,'truncated':False,
                'response_schema':sanitize(schema.model_json_schema()) if hasattr(schema,'model_json_schema') else None}
            calls.append(call)
            return call,text

        def generate(self,prompt,schema=None):
            call,text=self.begin(prompt,schema,'generate')
            try:
                result=delegate.generate(text,schema=schema)
                call['status']='completed'
                return result
            except BaseException as exc:
                call.update(status='error',error=type(exc).__name__)
                raise

        async def a_generate(self,prompt,schema=None):
            call,text=self.begin(prompt,schema,'a_generate')
            try:
                result=await delegate.a_generate(text,schema=schema)
                call['status']='completed'
                return result
            except BaseException as exc:
                call.update(status='cancelled' if isinstance(exc,asyncio.CancelledError) else 'error',error=type(exc).__name__)
                raise

    return CapturingJudge()
