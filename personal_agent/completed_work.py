"""Source-backed reuse policy shared by the main and specialist harnesses."""
import json
import re
import time

from .harness_turns import valid_records,current_history

DOMAIN_TOPIC={'dining':'Dining','hotels':'Travel','flights':'Travel','travel':'Travel',
    'activities':'Entertainment','destinations':'Travel','cars':'Travel','transfers':'Travel','spending':'Spending'}


def evidence_plan(context):
    current=context['current_user_message'];text=current['content']
    p=(context.get('turn_analysis') or {}).get('prediction') or {}
    intents=set(p.get('intents',[]))
    if intents&{'request_booking','prepare_booking','modify_booking','cancel_booking','monitor_availability',
        'navigate_website','website_interaction','state_preference','correct_preference','forget_memory'}:return None
    no_new=bool(re.search(r'\b(?:do not|don[’\']t|without)\s+(?:search(?:ing)?|research(?:ing)?|recheck(?:ing)?|look(?:ing)?\s+up)\b',text,re.I))
    referred=bool(re.search(r'\b(?:these|those|first|second|third|already|previous|existing|returned|you (?:just )?listed)\b',text,re.I))
    reasoning=bool(intents&{'compare','explain','summarize'}) and intents<={'compare','explain','recommend','summarize','answer_question','recall_history'}
    if not no_new and not (reasoning and referred):return None
    if not no_new and re.search(r'\b(?:refresh|recheck|search again|latest|currently|updated)\b',text,re.I):return None
    topics=set(p.get('topics',[]))
    subjects={'restaurant','hotel','product','person','organization','venue','event','model','website','other_entity'}
    new_subject=any(e.get('source_message')==current['id'] and e.get('type') in subjects for e in p.get('entities',[]))
    closed=no_new and referred and not new_subject
    selected=[]
    for row in context.get('harness_turns',[]):
        if row['source_message_id']>=current['id']:continue
        domain=(row.get('resolved_task') or {}).get('domain') or (row.get('decision') or {}).get('domain')
        topic=row.get('resolved_context',{}).get('topic') or DOMAIN_TOPIC.get(domain)
        if not closed and topics-{'General','Unknown'} and topic not in topics:continue
        for call in row.get('tool_calls',[]):
            result=call.get('result') or {}
            if call['status']!='returned' or result.get('status') not in {'completed','not_found'}:continue
            if not result.get('records'):continue
            selected.append({'source_message_id':row['source_message_id'],'context_id':row.get('resolved_context',{}).get('context_id'),
                'domain':domain,'topic':topic,'call_id':call['call_id'],'tool':call['tool'],'parameters':call['parameters'],
                'executed_at':call['finished_at'],'result':result})
    if not selected:return None
    covered={item['topic'] for item in selected}
    if not closed and topics-{'General','Unknown'}-covered:return None
    # Keep the latest result for each exact task; a later response never changes
    # the ordering or facts in the original inventory evidence.
    latest={}
    for item in selected:latest[json.dumps([item['domain'],item['parameters']],sort_keys=True)]=item
    return {'mode':'existing_records_only','explicit_no_new_lookup':no_new,'references_existing_results':referred,'calls':list(latest.values()),
        'instruction':'Compare or explain these existing records. Do not discover new candidates or recheck inventory. '
        'Preserve the user’s requested ranking, recommendation, tradeoffs and total prices in the final answer. '
        'Old availability/prices are historical evidence, not live guarantees. State missing evidence instead of inventing it. '
        'Current user corrections override old inputs; do not relabel old quotes as satisfying changed dates or criteria.'}


def checkpoint_context_reference(context):
    """Reference one context already attached to actual native tool results."""
    plan=evidence_plan(context)
    if not plan or not plan['references_existing_results']:return None
    calls=plan['calls'];ids={c['context_id'] for c in calls}
    if len(calls)!=1 or len(ids)!=1 or None in ids:return None
    latest=max(calls,key=lambda c:c['source_message_id'])
    return {k:latest[k] for k in ('context_id','source_message_id','call_id')}


def record_synthesis_reuse(db,user,run,context,response):
    plan=context.get('completed_evidence_plan')
    if not plan:return
    messages=getattr(response,'result',[])
    text='\n'.join(m.content if isinstance(m.content,str) else json.dumps(m.content) for m in messages
        if getattr(m,'type',None)=='ai' and not getattr(m,'tool_calls',None))
    structured=getattr(response,'structured_response',None)
    if structured is not None:
        value=structured.model_dump() if hasattr(structured,'model_dump') else structured
        text+='\n'+json.dumps(value,ensure_ascii=False)
    if not text:return
    visible=valid_records(db,user,context['session_id'],context.get('harness_turns',[]),context['current_user_message']['id'])
    valid_calls={c['call_id'] for r in visible for c in r['tool_calls'] if c['status']=='returned'}
    for item in plan['calls']:
        if item['call_id'] not in valid_calls:continue
        records=item['result'].get('records',[])
        cited=[r['id'] for r in records if r.get('id') and (r.get('name','\0').casefold() in text.casefold()
            or any(url in text for url in r.get('source_urls',[])))]
        if not cited:continue
        mid=context['current_user_message']['id']
        if db.one("SELECT id FROM events WHERE run_id=? AND kind='system1_result_reused' AND json_extract(payload,'$.current_message_id')=? AND json_extract(payload,'$.reference.call_id')=?",(run,mid,item['call_id'])):continue
        db.event(run,'system1_result_reused',{'current_message_id':mid,'tool':item['tool'],'created_at':time.time(),
            'status':'completed','reference':{'source_message_id':item['source_message_id'],'call_id':item['call_id'],
                'executed_at':item['executed_at'],'historical':True,'reuse_kind':'existing_record_synthesis',
                'referenced_record_ids':cited}})


def specialist_evidence(db,user,session,message,queries,role,prompt):
    """Owner-scoped exact-task evidence; only discovery may reuse old quotes."""
    no_new=bool(re.search(r'\b(?:reuse|existing|previous|already|returned|you (?:just )?listed)\b',prompt,re.I))
    positive=re.sub(r'\b(?:do not|don[’\']t)\s+(?:search again|recheck|refresh|check again)\b','',prompt,flags=re.I)
    if not no_new or re.search(r'\b(?:refresh|recheck|search again|latest|currently|updated)\b',positive,re.I):return []
    rows=valid_records(db,user,session,current_history.get(),message)
    output=[]
    domains={'dining'} if role=='dining' else {'hotels','flights'}
    for index,query in enumerate(queries):
        if not query.research_only or query.domain not in domains:continue
        for row in reversed(rows):
            if row['source_message_id']>=message:continue
            for call in reversed(row['tool_calls']):
                if call['status']!='returned' or call.get('result',{}).get('status')!='completed':continue
                domain=(row.get('resolved_task') or {}).get('domain')
                if domain!=query.domain:continue
                old=call['parameters'];new=query.criteria
                if any(k not in old or str(old[k]).casefold()!=str(v).casefold() for k,v in new.items() if k not in {'context_id'}):continue
                if not call['result'].get('records'):continue
                output.append({'query_index':index,'user_id':user,'session_id':session,'source_message_id':row['source_message_id'],
                    'call_id':call['call_id'],'tool':call['tool'],'parameters':old,'result':call['result'],
                    'executed_at':call['finished_at']})
                break
            if output and output[-1]['query_index']==index:break
    return output
