"""Deterministic routing inside DeepAgent. Execution belongs to its native tool node."""
import json
import re
import time

from . import config
from .nlu_schema import stage

READ_INTENTS={'research','recommend','check_availability','account_lookup','transaction_lookup',
    'spending_aggregation','benefit_lookup','offer_lookup','recall_history','answer_question','check_status'}
COMPLEX_INTENTS={'plan','compare','explain','prepare_booking','request_booking','modify_booking','cancel_booking',
    'monitor_availability','stop_monitoring','create_content','generate_image','navigate_website','website_interaction',
    'state_preference','correct_preference','forget_memory','summarize'}
from .task_parameters import parameters_for



def render_result(result):
    """Render actual MCP records, without another language-model call."""
    status=result.get('status');records=result.get('records',[])
    banner='**Local demonstration catalog — availability and prices are simulated.**'
    if status=='needs_input':
        labels={'location':'city or location','destination':'destination','venue':'restaurant','party_size':'number of diners',
            'check_in':'check-in date','check_out':'checkout date','guests':'number of guests','rooms':'number of rooms',
            'origin':'departure city','departure_date':'departure date','passengers':'number of passengers','cabin':'cabin class','date':'dining date'}
        fields=[labels.get(k,k.replace('_',' ')) for k in result.get('missing_fields',[])]
        choices=result.get('choices',[])
        return 'Please provide '+', '.join(fields)+'.'+('\n\nMatches: '+', '.join(str(v) for v in choices[:8]) if choices else '')
    if status not in {'completed','not_found'}:return result.get('message') or 'The local tool could not complete this request.'
    if not records:return banner+'\n\nNo matching local catalog records were found.'
    lines=[banner]
    for row in records:
        name=str(row.get('name') or row.get('carrier') or row.get('id','')).replace('[','\\[').replace(']','\\]')
        urls=row.get('source_urls',[])
        label='['+name+']('+urls[0]+')' if urls else name
        details=[]
        for key in ('city','neighborhood','cuisine','brand','stars','cabin','departure_date','return_date','check_in','check_out','room_type'):
            if row.get(key) is not None:details.append(key.replace('_',' ')+': '+str(row[key]))
        for key in ('times','amenities','dietary_requirements'):
            if row.get(key):details.append(key.replace('_',' ')+': '+', '.join(str(v).replace('_',' ') for v in row[key]))
        for key in ('total_price','nightly_rate','average_price','price'):
            if row.get(key) is not None:details.append(key.replace('_',' ')+': '+str(row[key])+' '+str(row.get('currency','')));break
        lines.append('- **'+label+'**'+(' — '+'; '.join(details) if details else '')+(' '+row.get('description','') if row.get('description') else ''))
        if row.get('menu'):
            lines.extend('  - '+item['name']+' — '+str(item['price'])+' '+item['currency'] for item in row['menu'])
    return '\n\n'.join(lines)


class Gatekeeper:
    def __init__(self,service):
        self.service=service;self.db=service.db

    def record(self,user,session,run,context,decision):
        decision={**decision,'source_message_id':context['current_user_message']['id'],
            'context_id':(context.get('active_context') or {}).get('context_id'),
            'analysis_mode':context.get('turn_analysis',{}).get('requested_mode','auto')}
        self.db.event(run,'system1_gate',decision)
        from .eval_capture import capture_event
        capture_event(user,run,'system1_gate',decision,force=True)
        stage(self.db,user,session,context['current_user_message']['id'],'system1_gate',decision['route'],decision['reason'])
        context['system1_gate']=decision
        from .nlu_schema import stored,save
        analysis=stored(self.db,user,session,context['current_user_message']['id'])
        if analysis:
            if analysis.get('tool_task'):
                analysis['tool_task'].update(execution_route=decision['route'],parameters=decision.get('parameters',{}),
                    source_message_ids=decision.get('source_message_ids',analysis['tool_task']['source_message_ids']),
                    missing_parameters=decision.get('task_contract',{}).get('missing_parameters',[]),
                    parameter_evidence=decision.get('field_evidence',[]))
            analysis['gatekeeper']=decision;save(self.db,user,session,context['current_user_message']['id'],analysis)
        return decision

    async def plan(self,user,session,run,context):
        started=time.perf_counter();analysis=context.get('turn_analysis') or {};p=analysis.get('prediction') or {}
        text=context['current_user_message']['content']
        def escalate(reason):
            self.record(user,session,run,context,{'route':'system2','reason':reason,
                'duration_ms':round((time.perf_counter()-started)*1000,2),'deepagent_required':True})
            return None
        if not config.SYSTEM1_ENABLED:return escalate('System 1 execution is disabled')
        if analysis.get('requested_mode')=='llm':return escalate('LLM only explicitly selects System 2; local classifiers and direct execution are bypassed')
        if not analysis.get('accepted'):return escalate('Classification remains unresolved')
        intents=set(p.get('intents',[]))
        if p.get('complexity') not in {'low','medium'} or intents&COMPLEX_INTENTS:return escalate('Reasoning, planning, comparison or an approved action is required')
        if not intents or not intents<=READ_INTENTS:return escalate('No registered direct workflow covers this intent')
        if context.get('attached_files') or context.get('browser_preview'):return escalate('An attachment or browser context needs interpretation')
        from .nlu_policy import confidence_threshold
        if min(p.get('confidence',{}).get(k,0) for k in ('topics','intents','complexity','action'))<confidence_threshold(analysis.get('requested_mode','auto')):
            return escalate('Routing confidence is below the direct-execution threshold')
        if 'recall_history' in intents:
            return await self.other_topic(user,session,run,context,escalate)
        contract=analysis.get('tool_task') or {}
        if not contract:
            return await self.other_topic(user,session,run,context,escalate)
        if not contract.get('bounded') or contract.get('action_status')!='resolved':
            return escalate('The model-selected task requires reasoning or additional interpretation')
        domain=contract['domain']
        parameters,evidence,unknown,source_ids=parameters_for(self.db,user,session,context,domain)
        context['system1_parameters']={'domain':domain,'parameters':parameters,'field_evidence':evidence,
            'unresolved':unknown,'source_message_ids':source_ids}
        if unknown:return escalate('Unresolved constraints or entity polarity require interpretation')
        tool=contract['action']
        from availability.capabilities import CAPABILITIES,check_parameters
        try:missing=check_parameters(CAPABILITIES[tool],parameters)
        except (ValueError,TypeError):return escalate('Tool parameters require clarification or interpretation')
        self.record(user,session,run,context,{'route':'clarification' if missing else 'direct_tool',
            'reason':'Required arguments are missing' if missing else 'Known read-only workflow with supported parameters',
            'tool':tool,'domain':domain,'parameters':parameters,'source_message_ids':source_ids,'field_evidence':evidence,
            'deepagent_required':False,'memory_contexts':context.get('memory_publication',{}).get('contexts',[]),
            'task_contract':{'action':tool,'required_parameters':list(CAPABILITIES[tool].required),
                'missing_parameters':missing,'parameter_evidence':evidence,'route_authority':'capability_registry'}})
        if missing:return render_result({'status':'needs_input','missing_fields':missing})
        return None # The native DeepAgent tool node executes the selected call.

    async def other_topic(self,user,session,run,context,escalate):
        p=context['turn_analysis']['prediction'];intents=set(p['intents'])
        text=context['current_user_message']['content']
        if re.fullmatch(r'\s*(?:hi|hello|hey|good morning|good evening|thanks|thank you)[!. ]*',text,re.I):
            context['system1_memory_use']={'kind':'none','reason':'Fixed greeting or acknowledgement'}
            self.record(user,session,run,context,{'route':'direct_response','reason':'Known greeting or acknowledgement',
                'deepagent_required':False})
            return 'You’re welcome.' if re.search(r'thank',text,re.I) else 'Hello! How can I help?'
        if 'recall_history' in intents and re.search(r'\b(?:my|our)\b.*\bpreferences?\b',text,re.I):
            notes=[n for n in context.get('shared_memory',{}).get('notes',[]) if n.get('kind')=='preference']
            context['system1_memory_use']={'kind':'preference_recall','preferences':notes}
            self.record(user,session,run,context,{'route':'direct_response','reason':'Read the authenticated user’s scoped saved preferences',
                'deepagent_required':False})
            return '\n'.join('- '+n['text'] for n in notes) or 'No saved preferences were found for this context.'
        if 'spending_aggregation' in intents:
            from .knowledge.spending import spending_task,SpendingRequest
            task=spending_task(context);arguments=(task or {}).get('suggested_arguments',{})
            if not arguments:return escalate('Spending date range needs interpretation')
            if task.get('comparison'):return escalate('A spending comparison needs reasoning')
            categories=[e['text'].casefold().replace(' ','_') for e in p.get('entities',[]) if e['type']=='category']
            try:request=SpendingRequest(**arguments,categories=categories)
            except ValueError:return escalate('Spending category needs interpretation')
            parameters=request.model_dump();mid=context['current_user_message']['id']
            context['system1_memory_use']={'kind':'live_ledger','reason':'Exact transaction totals; saved summaries are not used as totals'}
            context['system1_parameters']={'domain':'spending','parameters':parameters,
                'source_message_ids':[mid]}
            self.record(user,session,run,context,{'route':'direct_tool','tool':'aggregate_spending',
                'parameters':parameters,'reason':'Exact ledger aggregation with a resolved range','deepagent_required':False})
            return None # Aggregate through the native harness tool node.
        return escalate('This topic has no applicable registered deterministic workflow; use System 2')
