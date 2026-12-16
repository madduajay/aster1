'use strict';

function agentLabel(role){return role==='dining'?'Dining subagent':role==='travel'?'Travel subagent':role==='main'?'Main harness':'Other evaluation';}
function mainPromptBanner(origin){
  const section=node('section',undefined,'main-prompt-banner');
  section.append(node('h3','Originating main prompt'+(origin?.message_id?' #'+origin.message_id:'')));
  section.append(node('p',origin?.content??'The original main prompt was not captured or is no longer visible.','main-prompt-text'));
  if(origin?.username||origin?.created_at)section.append(node('div',[origin.username,origin.created_at?date(origin.created_at):null].filter(Boolean).join(' · '),'small'));
  if(origin?.report_id){const open=node('button','Open main prompt #'+origin.message_id,'secondary');open.addEventListener('click',()=>{state.tab='subagents';state.offset=0;$('agent-filter').value='all';select(origin.report_id);});section.append(open);}
  if(origin?.conversation_id||origin?.run_id)section.append(jsonBlock({conversation_id:origin.conversation_id,main_run_id:origin.run_id,user_id:origin.user_id,source:origin.source},'Conversation and main run'));
  return section;
}
function runListCard(r){
  const child=['dining','travel'].includes(r.agent_role),b=node('button',undefined,'run-card'+(r.id===state.selected?' active':''));
  const top=node('div',undefined,'top');top.append(node('b',agentLabel(r.agent_role)+(child?'':' · '+r.scenario_id)),badge(r.status));b.append(top);
  if(child)b.append(node('div','↳ Main prompt'+(r.parent_prompt?.message_id?' #'+r.parent_prompt.message_id:''),'origin-label'));
  b.append(node('p',child?(r.parent_prompt?.content==null?'Original main prompt unavailable.':r.parent_prompt.content+(r.parent_prompt.truncated?'…':'')):r.prompt));
  b.append(node('div',(r.origin==='production_observation'?'Aster conversation':r.origin==='offline_regression'?'Offline regression':r.model_mode==='component_fixture'?'Component test':r.model_mode==='live'?'Real-model test':'Scripted test')+' · '+seconds(r.duration_seconds),'small'),node('div',r.username+' · '+r.batch+' · '+date(r.created_at),'small'));
  b.addEventListener('click',()=>select(r.id));return b;
}
function specialistChecks(evaluation,status){
  if(!evaluation)return callout(['queued','processing'].includes(status)?'This subagent evaluation is '+status+' in the background. Refresh to load its own scores.':'Not evaluated separately. These are captured execution details; the main harness score is not a subagent score.',!['queued','processing'].includes(status));
  const section=node('section',undefined,'specialist-evaluations');
  section.append(metadata([['Judge',evaluation.judge_model||'Disabled'],['Evaluated',date(evaluation.evaluated_at)]]));
  const table=node('table',undefined,'checks');const head=node('tr');['Subagent evaluator','Result','Score'].forEach(x=>head.append(node('th',x)));table.append(head);
  for(const e of [...evaluation.evaluations].sort((a,b)=>evaluationOrder(a)-evaluationOrder(b))){
    const tr=node('tr'),label=node('td');label.append(node('b',e.evaluator_id),node('div',evaluationFramework(e),'small'),node('div',e.reason,'reason'));
    const deep=evaluation.input_data?.deepeval_judges?.[e.evaluator_id];if(deep)label.append(deepEvalPrompts(deep));
    const trajectory=evaluation.input_data?.trajectory_judges?.[e.evaluator_id];if(trajectory)label.append(jsonBlock(trajectory,'AgentEvals prompt and evidence'));
    tr.append(label,badgeCell(e.status),node('td',e.score==null?'—':Number(e.score).toFixed(2),'score'));table.append(tr);
  }
  const open=node('button','Open this subagent evaluation','secondary');open.addEventListener('click',()=>{state.tab='checks';select(evaluation.id);});section.append(table,open);return section;
}
function badgeCell(status){const td=node('td');td.append(badge(status));return td;}

function renderSpecialistSteps(call){
  const execution=call.execution||{},trace=execution.execution_trace||execution.response?.execution_trace;
  const section=node('section');section.append(node('h3','Steps performed by this subagent'));
  if(trace?.steps?.length){
    section.append(callout(trace.complete?'Observed execution steps, in start order. Nested steps show the work inside a tool call.':'Some execution evidence was truncated or incomplete. Missing steps are not inferred.',!trace.complete));
    const list=node('ol',undefined,'specialist-steps');
    for(const step of trace.steps){
      const item=node('li',undefined,step.parent_id?'nested':'');const heading=node('div',undefined,'step-heading');
      heading.append(node('b',step.sequence+' · '+step.name),badge(step.status==='error'?'ERROR':step.status==='completed'?'PASS':'SKIP'));
      item.append(heading,node('div',step.kind+' · '+date(step.started_at)+' · '+seconds(step.duration_seconds)+(step.parent_id?' · inside '+step.parent_id:''),'small'));
      item.append(jsonBlock(step.arguments||{},'Step inputs'));
      if(step.result!==undefined)item.append(jsonBlock(step.result,'Observed step result'));
      if(step.error)item.append(callout(step.error,true));list.append(item);
    }
    section.append(list);
  }else{
    section.append(callout('A full step timeline was not captured for this older execution. The recorded research inputs below do not reconstruct its planning or provider calls.',true));
    const memory=call.memory_trace||execution.memory_trace||{};
    for(const use of memory.research_uses||[])section.append(jsonBlock(use,'Recorded research handoff · '+use.domain+' · '+use.stage));
  }
  return section;
}

function renderSubagents(run){
  const fragment=document.createDocumentFragment(),calls=run.subagent_runs||[];
  fragment.append(callout('Each card belongs to one captured specialist attempt. Payload, independent work, memory and evaluation results are separated from the main harness.'));
  if(!calls.length)fragment.append(callout(run.subagent_unavailable||'No subagent attempts were captured for this run. This does not claim that an older uncaptured run made no delegations.',true));
  for(const call of [...calls].sort((a,b)=>(a.started||0)-(b.started||0))){
    const task=call.payload||{},execution=call.execution||{},memory=call.memory_trace||execution.memory_trace||{};
    const card=node('section',undefined,'specialist-card '+call.role),header=node('div',undefined,'specialist-heading');
    header.append(node('h2',agentLabel(call.role)),node('span',call.status,'badge '+(call.status==='returned'?'PASS':call.status==='error'?'ERROR':'SKIP')));card.append(header);
    card.append(mainPromptBanner(call.parent_prompt));
    card.append(metadata([['Call',call.id],['Started',date(call.started)],['Duration',call.duration_seconds==null?'Not captured':seconds(call.duration_seconds)],['Parent run',task.parent_run_id||call.run_id],['Own checkpoint thread',memory.checkpoint_thread_id||'Not captured'],['Planning-loop model calls',memory.model_calls_attempted??'Not captured']]));
    if(task.related_hotel?.anchor)card.append(callout('Location anchor from Travel: '+task.related_hotel.anchor.name+' · '+task.related_hotel.anchor.destination+'. Main coordinates this dependency.'));
    if(memory.model_calls_attempted===0&&task.related_hotel?.anchor)card.append(callout('This handoff uses Dining’s direct research path. Zero planning-loop calls does not mean zero research calls.'));
    card.append(block('Task instructions sent to '+call.role,task.prompt||'No focused prompt was captured.'),jsonBlock(task.queries||[],'Authorized queries and known parameters'));
    if(task.task_brief)card.append(jsonBlock(task.task_brief,'Task brief and parameter provenance'));
    card.append(jsonBlock(task,'Complete captured outbound payload (redacted)'),renderSpecialistSteps(call));
    const refs=task.memory?.contexts||[];
    card.append(node('h3','Memory received and research use'),metadata([['Cache result',task.memory?.status||'Not captured'],['Contexts',refs.map(c=>c.context_label+' @ V'+c.version).join(', ')||'None selected'],['Publication head',task.memory?.head_version??'Not captured'],['Next check',date(task.memory?.next_check_at)]]));
    card.append(jsonBlock(task.memory||{},'Exact memory bundle sent to this subagent'),jsonBlock(memory.research_uses||[],'Memory passed into its research'),jsonBlock(memory.additional_lookups||[],'Additional cache lookups performed by this subagent'));
    if(execution.response)card.append(jsonBlock(execution.response,'Structured result returned by this subagent'));
    if(call.error)card.append(callout('Dispatch error: '+call.error,true));
    card.append(node('h3','Evaluations for this subagent'),specialistChecks(call.evaluation,call.evaluation_state));fragment.append(card);
  }
  if(run.subagent_pagination?.has_more)fragment.append(callout('Showing the latest '+run.subagent_pagination.limit+' attempts of '+run.subagent_pagination.total+'.'));
  return fragment;
}
