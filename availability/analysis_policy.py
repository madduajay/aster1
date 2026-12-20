"""Inherited execution policy. Models cannot choose or weaken this control."""
from contextvars import ContextVar

mode_context=ContextVar('specialist_analysis_mode',default='llm')


def prompt_mode(db,user,session,message,default='auto'):
    row=db.one('''SELECT a.requested_mode FROM prompt_analysis a JOIN messages m ON m.id=a.message_id
        JOIN sessions s ON s.id=m.session_id WHERE a.message_id=? AND a.user_id=? AND a.session_id=?
        AND s.user_id=? AND m.id>s.context_floor
        AND NOT EXISTS(SELECT 1 FROM context_exclusions x WHERE x.message_id=m.id)''',(message,user,session,user))
    return row['requested_mode'] if row else default


def gliner_allowed():
    """Only Auto GLiNER may invoke the local span extractor."""
    return mode_context.get()=='auto'


def policy(mode,extractions=None):
    if mode not in {'auto','laya','llm'}:raise ValueError('Unknown specialist analysis mode')
    used=bool(extractions and any(e.get('gliner_used') for e in extractions))
    return {'version':1,'mode':mode,'source':'task_envelope',
        'gliner_allowed':mode=='auto','gliner_used':used,
        'note':'Complete validated briefs reuse grounded queries without duplicate extraction. Specialist planning and execution use the native DeepAgent model/tool loop; simple zero-LLM tasks stay in the main harness System 1 middleware. Auto GLiNER retains confident local spans; Auto Laya uses LLM entity fallback and bypasses GLiNER. LLM only bypasses both local models. Production Dining/Travel discovery uses the local MCP catalog without web research or model extraction.'}
