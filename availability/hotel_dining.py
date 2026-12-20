"""Requested dining recommendations anchored to the returned hotel, not old prose."""
import asyncio

from .contracts import canonical


def handoff(task,response):
    request=task.task_brief.get('hotel_dining')
    if not request:return None
    index=request['query_index']
    if index>=len(response['results']) or task.queries[index].domain!='hotels':return None
    result=response['results'][index]
    evidence=next((r for r in response.get('research',[]) if r.get('query_index')==index),{})
    options=result.get('options',[]) if result.get('available') else []
    candidates=evidence.get('candidates',[])
    hotel=(options or candidates or [{}])[0].get('name')
    if hotel:
        return {'request':request,'anchor':{'name':hotel,'destination':task.queries[index].criteria.get('destination',''),
            'description':(options or candidates)[0].get('description','')}}
    return {'request':request,'anchor':None}


async def complete(client,task,response,preference_context=None,*,timeout=45,research_observer=None):
    related=task.related_hotel or handoff(task,response)
    if not related:return
    request=related['request'];anchor=related['anchor']
    section={'kind':'hotel_dining','status':'error','title':'Dining around the first hotel',
        'placement':request['placement'],'items':[],'sources':[],
        'reservation_check_requested':request.get('check_availability',False),
        'request_source':request['source']}
    response.setdefault('response_sections',[]).append(section)
    if not anchor:
        section['message']='Nearby dining research could not be completed because no first hotel recommendation was established.'
        return
    hotel=anchor['name']
    section['anchor']=anchor
    section['title']=('Dining inside ' if request['placement']=='onsite' else 'Dining around ')+hotel
    if client is None or timeout<=0:
        section['message']='Dining research for this hotel was unavailable.'
        return
    from .discovery import MCPDiscovery
    if isinstance(client,MCPDiscovery):
        async def search(client,domain,criteria,**kwargs):
            return await client.search(domain,criteria,user=task.user_id,**kwargs)
    else:
        from .research import search
    try:
        if research_observer:research_observer(preference_context)
        async with asyncio.timeout(timeout):
            researched=await search(client,'dining',{'location':anchor['destination'] or hotel,
                '_hotel_anchor':anchor,'_placement':request['placement'],'_option_limit':5},
                preference_context=preference_context)
        sources={s['url']:s for s in researched.get('sources',[])}
        if researched.get('candidate_validation'):section['candidate_validation']=researched['candidate_validation']
        items=[];seen=set()
        for item in researched.get('candidates',[]):
            name=canonical(item['name']);placement=item.get('placement')
            if name in seen or not item.get('proximity_evidence'):continue
            if placement not in {'nearby','onsite'}:continue
            if request['placement']!='both' and placement!=request['placement']:continue
            links=[url for url in item.get('source_urls',[]) if url in sources]
            if not links:continue
            items.append({'name':item['name'],'description':item.get('description',''),
                'placement':placement,'proximity_evidence':item['proximity_evidence'],'source_urls':links,
                **{k:item[k] for k in ('supporting_evidence','evidence_policy') if k in item}})
            seen.add(name)
        section.update(status='completed' if items else 'error',items=items,
            sources=list({url:sources[url] for item in items for url in item['source_urls']}.values()))
        if not items:
            section['message']=('I could not verify dining venues inside this hotel.' if request['placement']=='onsite'
                else 'I could not verify dining venues around or inside this hotel.' if request['placement']=='both'
                else 'I could not verify restaurants matching the requested location around this hotel; on-site venues were not substituted.')
        elif request['placement']=='both' and not any(i['placement']=='nearby' for i in items):
            section.update(status='partial',message='Only on-site options were verified; nearby off-property restaurants could not be verified.')
        elif request['placement']=='both' and not any(i['placement']=='onsite' for i in items):
            section.update(status='partial',message='Only nearby off-property restaurants were verified; on-site dining could not be verified.')
    except Exception as exc:
        section.update(error=type(exc).__name__,message='Dining research for this hotel could not be completed. The hotel results are retained.')
