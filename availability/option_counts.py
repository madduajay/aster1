"""Presentation counts from source-grounded model entities or typed queries."""

DEFAULT_OPTION_LIMIT=5


def policy(db,run,source,domains,*,analysis=None,queries=()):
    previous=db.one("SELECT payload FROM events WHERE run_id=? AND kind='option_counts' ORDER BY id DESC LIMIT 1",(run,))
    import json
    saved=json.loads(previous['payload']) if previous else {}
    for domain in domains:
        if domain not in {'dining','hotels','flights','activities','destinations'} or domain in saved:continue
        if (analysis or {}).get('interpretation_policy')=='model_classification_and_entities':
            task=analysis.get('tool_task') or {}
            from personal_agent.task_parameters import count_value
            quantities={count_value(e['text']) for e in analysis.get('prediction',{}).get('entities',[])
                if e['type']=='quantity' and e.get('condition','stated')=='stated'}
            count=next(iter(quantities)) if len(quantities)==1 and task.get('domain')==domain else None
        else:
            values={q.criteria['limit'] for q in queries if q.domain==domain and type(q.criteria.get('limit')) is int}
            count=next(iter(values)) if len(values)==1 else None
        saved[domain]={'count':count if count is not None else DEFAULT_OPTION_LIMIT,'explicit':count is not None}
    if saved:db.event(run,'option_counts',saved)
    return saved
