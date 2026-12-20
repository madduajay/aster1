"""Domain guards and audit projection around native named MCP tool calls."""
import json
import time
from langchain_core.messages import ToolMessage
from availability.capabilities import CAPABILITIES
from availability.native_mcp import payload
from .harness_turns import reusable_result


def before(db,invocation,call):
    context=invocation.data;name=call['name'];parameters=call.get('args',{})
    reused=reusable_result(db,invocation.user_id,context['session_id'],context,name,parameters,exclude_call_id=call['id'])
    if reused is not None:
        db.event(invocation.run_id,'system1_result_reused',{'tool':name,'reference':reused.get('reused_system1'),
            'status':reused['status'],'current_message_id':context['current_user_message']['id'],'created_at':time.time()})
        if reused.get('sources'):db.event(invocation.run_id,'sources',reused['sources'])
        return ToolMessage(content=json.dumps(reused),name=name,tool_call_id=call['id'])
    if context.get('completed_evidence_plan'):
        return ToolMessage(content=json.dumps({'status':'existing_evidence_only',
            'message':'Use the existing native tool results for this comparison. No new lookup was executed.'}),name=name,tool_call_id=call['id'])
    return None


def after(db,invocation,call,result):
    data=payload(result);run=invocation.run_id;name=call['name'];parameters=call.get('args',{})
    db.event(run,'local_mcp_result',{'tool':name,'parameters':parameters,'result':data})
    if data.get('sources'):db.event(run,'sources',data['sources'])
    inventory={'travel_search_rooms':'hotels','travel_search_flights':'flights','dining_check_availability':'dining'}
    if name in inventory:
        from availability.discovery import inventory_result
        db.event(run,'availability_result',{'provenance':'local_catalog','data_mode':'local_demo',
            'results':[inventory_result(data,inventory[name],parameters,'main-'+run)]})
    if name=='travel_search_activities' and data.get('status')=='completed':
        attractions=[];quotes=[]
        for index,row in enumerate(data.get('records',[])[:24]):
            if not row.get('source_urls'):continue
            quote=row['name']+': '+row.get('description','');quotes.append(quote)
            attractions.append({'name':row['name'],'evidence_quote':quote,'source_url':row['source_urls'][0],
                'period':['morning','afternoon','evening'][index%3]})
        db.event(run,'research_evidence',{'answer':'\n'.join(quotes),'attractions':attractions,
            'sources':data.get('sources',[]),'provenance':'local_catalog','data_mode':'local_demo'})
    # Normalize the native adapter result once, without keeping another full
    # payload in ToolMessage.artifact as well as ToolMessage.content.
    return result.model_copy(update={'content':json.dumps(data,ensure_ascii=False),'artifact':None,
        'additional_kwargs':{**result.additional_kwargs,'executed_arguments':parameters}})
