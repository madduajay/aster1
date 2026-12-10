"""Use captured dialogue to interpret follow-ups; never reconstruct hidden history."""
import json
from ..adapters.tracing import sanitize


def task_input(record, budget=18000):
    request = sanitize('\n'.join(record.prompts))[-8000:]
    context = record.contexts[-1] if record.contexts else {}
    conversation = context.get('conversation', [])
    task=context.get('task_context',{})
    if not conversation and not task:
        return request
    value = {'current_request': request, 'preceding_dialogue': [],
             'dialogue_truncated': bool(context.get('conversation_truncated')),
             'evidence_note': 'Interpret the current request in this preceding dialogue. Earlier assistant offers explain acceptances; they are not evidence that actions succeeded.'}
    # The clock and disclosed assumptions are runtime evidence, not user choices.
    # Keep them distinct so judges do not demand confirmation of an established
    # current year or describe application defaults as invented user facts.
    if task.get('clock'):value['runtime_clock']=sanitize(task['clock'])
    draft=task.get('travel_draft') or {}
    state={k:sanitize(draft[k]) for k in ('confirmed','assumptions','selected') if draft.get(k)}
    if state and len(json.dumps({**value,'task_state':state},ensure_ascii=False))<=budget-1000:
        value['task_state']=state
    if task.get('travel_date_resolution'):
        resolved=sanitize(task['travel_date_resolution'])
        if len(json.dumps({**value,'date_resolution':resolved},ensure_ascii=False))<=budget-1000:value['date_resolution']=resolved
    # Retain whole messages, favoring the latest offer and user constraints.
    for message in reversed(conversation):
        row = sanitize(message)
        candidate = {**value, 'preceding_dialogue': [row, *value['preceding_dialogue']]}
        if len(json.dumps(candidate, ensure_ascii=False)) > budget:
            value['dialogue_truncated'] = True
            break
        value = candidate
    return json.dumps(value, ensure_ascii=False)
