"""Project main's complete task into a specialist's own instructions and facts."""
from .contracts import ROLE_DOMAINS
from .task_brief import FIELDS
from .capabilities import DISCOVERY_FILTERS


def focus(task,role):
    domains={q.domain for q in task.queries}
    if not domains<=set(ROLE_DOMAINS[role]):raise ValueError('Task domains do not belong to this specialist')
    brief=task.task_brief
    prompt=brief.get('role_prompt') or (
        'Research the requested restaurant options and details using the authorized queries and Dining memory.' if role=='dining' else
        'Research the requested travel, hotel or flight options and details using the authorized queries and Travel memory.')
    prompt+=' Preserve all supplied criteria. Check availability only for queries that are not research_only. Do not ask again for known details.'
    requirements=[r for r in brief.get('requirements',[]) if set(r.get('domains',[])) & domains]
    # Full source quotes stay in main's audit. The specialist needs the verified
    # values once (queries) and provenance IDs, not mixed-domain source messages.
    evidence=[]
    for field in brief.get('field_evidence',[]):
        index=field.get('query_index',0)
        if index>=len(task.queries):continue
        domain=task.queries[index].domain
        if field.get('field') not in FIELDS[domain]|DISCOVERY_FILTERS[domain]:continue
        evidence.append({k:v for k,v in field.items() if k!='sources'} |
            {'source_message_ids':list(dict.fromkeys([*field.get('source_message_ids',[]),
                *(s['message_id'] for s in field.get('sources',[]) if 'message_id' in s)]))})
    scoped={'method':brief.get('method','scoped'),
        'field_evidence':evidence,'requirements':requirements,
        'unknown_fields':brief.get('unknown_fields',[]),'validation_errors':brief.get('validation_errors',[]),
        'hotel_dining':None}
    queries=[q.model_copy(update={'research_goal':''}) for q in task.queries]
    return task.model_copy(update={'prompt':prompt,'queries':queries,'task_brief':scoped})
