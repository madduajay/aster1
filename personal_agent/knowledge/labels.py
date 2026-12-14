"""Display namespaces: T=conversation turn, SC=session context, C=durable context.

Resolver model references remain private, stable routing tokens. Relabel only
session-resolution metadata, never durable cache contexts or historical text.
"""
import copy
import re


def session_label(value):
    if not isinstance(value,str):return value
    if re.fullmatch(r'C\d+',value):return 'S'+value
    if re.fullmatch(r'F\d+',value):return 'S'+value
    return value


def turn_identity(c,session,message):
    number=c.execute("SELECT COUNT(*) FROM messages WHERE session_id=? AND role='user' AND id<=?",(session,message)).fetchone()[0]
    return {'turn_number':number,'turn_label':'T'+str(number)} if number else {}


def session_resolution(value,turn=None):
    if not isinstance(value,dict):return value
    result=copy.deepcopy(value)
    label=session_label(result.get('context_label'))
    if label:
        result.update(context_label=label,session_context_label=label,context_namespace='session')
    for scope in result.get('supporting_contexts',[]):
        label=session_label(scope.get('context_label'))
        if label:scope.update(context_label=label,session_context_label=label,context_namespace='session')
    if result.get('routing_adjustment'):
        for key in ('selected_ref','proposed_ref'):
            if key in result['routing_adjustment']:
                result['routing_adjustment'][key]=session_label(result['routing_adjustment'][key])
    if turn:result.update(turn)
    return result
