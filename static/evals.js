'use strict';
const $=id=>document.getElementById(id);
const state={offset:0,total:0,selected:null,detail:null,tab:'overview',unlocked:false};
function node(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=String(text);if(cls)e.className=cls;return e;}
function date(t){return t?new Date(t*1000).toLocaleString(): 'Not recorded';}
function seconds(v){return Number(v||0).toFixed(2)+'s';}
function badge(status){return node('span',status,'badge '+status);}
function notice(text){$('notice').textContent=text;$('notice').hidden=!text;}
async function api(path,options={}){const r=await fetch('/api/evals'+path,{...options,headers:{'Content-Type':'application/json',...(options.headers||{})}});if(!r.ok){let d;try{d=await r.json();}catch{}throw Object.assign(new Error(typeof d?.detail==='string'?d.detail:'Request failed ('+r.status+')'),{status:r.status});}return r.json();}
function jsonBlock(value,label){const d=node('details');d.append(node('summary',label||'View structured data'));d.append(node('pre',JSON.stringify(value,null,2)));return d;}
function block(title,text,cls=''){const d=node('section',undefined,'block');d.append(node('h3',title),node('div',text,'prose '+cls));return d;}
function callout(text,warning=false){return node('div',text,'callout'+(warning?' warning':''));}
function metadata(items){const d=node('div',undefined,'meta-grid');for(const [label,value] of items){const item=node('div');item.append(node('span',label),node('b',value??'Not recorded'));d.append(item);}return d;}
function setAccess(ok){state.unlocked=ok;$('user-filter').disabled=!ok;$('access').hidden=ok;$('workspace').hidden=!ok;$('lock').hidden=!ok;}
async function loadRuns(){try{const serial=(state.loadSerial||0)+1;state.loadSerial=serial;const query=new URLSearchParams({q:$('search').value,origin:$('origin').value,status:$('status').value,user_id:$('user-filter').value,offset:state.offset,limit:50});const d=await api('/runs?'+query);if(serial!==state.loadSerial)return;setAccess(true);state.total=d.total;$('total').textContent=d.total;$('pass').textContent=d.counts.PASS;$('fail').textContent=d.counts.FAIL;$('other').textContent=d.counts.ERROR+d.counts.SKIP;$('list-count').textContent=d.total+' runs';$('previous').disabled=state.offset===0;$('next').disabled=state.offset+50>=d.total;$('runs').replaceChildren();for(const r of d.items){const b=node('button',undefined,'run-card'+(r.id===state.selected?' active':''));const top=node('div',undefined,'top');top.append(node('b',r.scenario_id),badge(r.status));b.append(top,node('p',r.prompt),node('div',(r.origin==='production_observation'?'Aster conversation':r.origin==='offline_regression'?'Offline regression':r.model_mode==='component_fixture'?'Component test':r.model_mode==='live'?'Real-model test':'Scripted test')+' · '+seconds(r.duration_seconds),'small'),node('div',r.username+' · '+r.batch+' · '+date(r.created_at),'small'));b.addEventListener('click',()=>select(r.id));$('runs').append(b);}if(!d.items.length)$('runs').append(node('div','No runs match these filters.','empty'));return d;}catch(e){if(e.status===401)setAccess(false);else notice(e.message);}}
async function loadObserver(){try{const d=await api('/observer');$('auto').checked=d.enabled;$('judge').checked=d.judge;$('observer-dot').classList.toggle('live',d.running);$('observer-description').textContent=d.running?'Separate background worker · '+(d.judge?'technical checks + LLM judge on every new prompt':'technical checks on every new prompt'):d.enabled?'Worker is not running. Reapply settings to restart it.':'Automatic evaluation is paused.';$('observer-queue').textContent=d.queued+' queued · '+d.completed+' evaluated · Judge: '+(d.judge?(d.judge_model||'configured model'):'off')+' · No replay of user actions';}catch(e){if(e.status!==401)notice(e.message);}}
async function select(id){try{if(state.selected!==id)state.retrievalIndex=0;state.selected=id;const detail=await api('/runs/'+id);if(state.selected!==id)return;state.detail=detail;$('empty-detail').hidden=true;$('detail').hidden=false;renderDetail();await loadRuns();}catch(e){notice(e.message);}}
function renderDetail(){const r=state.detail;if(!r)return;const m=r.metadata||{};const observed=m.origin==='production_observation';$('detail-source').textContent=observed?'ASTER CONVERSATION · ASYNC OBSERVATION':m.origin==='offline_regression'?'OFFLINE REGRESSION · CODE CHANGE':r.model_mode==='component_fixture'?'ENGINEERING · COMPONENT INTEGRATION':r.model_mode==='live'?'ENGINEERING · REAL MODEL':'ENGINEERING · SCRIPTED MODEL';$('detail-title').textContent=r.scenario_id;$('detail-meta').textContent='Run '+r.run_id+' · '+r.batch;$('detail-status').replaceWith(Object.assign(badge(r.status),{id:'detail-status'}));document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('selected',b.dataset.tab===state.tab));const content=$('detail-content');content.replaceChildren();
if(state.tab==='overview'){
content.append(metadata([['Model',m.model||r.model_mode],['Elapsed',observed?'Not captured':seconds(r.duration_seconds)],['Model calls',observed&&!m.model_usage_captured?'Not captured':r.model_calls],['Tokens',r.tokens?.total_tokens??'Not captured'],['Repetition',r.repetition],['Created',date(m.created_at)]]));
if(observed)content.append(callout('Observed after the response was delivered. The harness was not rerun. Missing tool trajectories and context snapshots are not treated as successful checks.'));
if(r.execution_error)content.append(callout('Execution error: '+r.execution_error,true));
const q=(r.evaluations||[]).filter(e=>e.group==='reference_free');if(q.length)content.append(callout('LLM judgment is an experimental relevance signal, not calibrated Product acceptance. '+q.map(e=>e.status+(e.score!=null?' · '+e.score.toFixed(2):'')).join(', ')));
content.append(block('Prompt',r.prompts?.join('\n\n')||'No conversational prompt. This run checks an application boundary.'));
content.append(block('Observed response',r.responses?.join('\n\n')||'No response captured.','response'));
content.append(metadata([['User',m.username||r.user_id],['User ID',r.user_id],['Session',r.session_ids?.join(', ')],['Build',m.commit?.slice(0,12)||'Not recorded'],['Cost',r.cost_estimate==null?'Not estimated':r.cost_estimate],['State cleanup',observed?'Read-only observation':r.cleaned_up?'Verified':'Not verified']]));
}
if(state.tab==='inputs'){
const inputs=r.input_data||{};content.append(callout(inputs.provenance||'Original input snapshot was not captured.'));
(r.prompts||[]).forEach((text,i)=>content.append(block('User prompt '+(i+1),text)));
if(inputs.fixture){const f=inputs.fixture;content.append(metadata([['Fixture',f.id],['Version',f.version],['Verified hash',inputs.fixture_verified?'Yes':'No']]));const facts=f.seed_facts||[];content.append(block('Seeded memory',facts.length?facts.map(x=>(x.owner==='other'?'OTHER USER':'TEST USER')+' · '+x.key+'\n'+x.text+'\nEvidence: '+x.evidence).join('\n\n'):'No memory was seeded.'));
content.append(callout(r.model_mode==='scripted'?'Scripted model messages below are test inputs, not observed output.':'This run used a real model. The fixture’s scripted responses were not used.'));
content.append(jsonBlock(f.script||[],'Fixture model script'),jsonBlock(f.fail_tools||[],'Injected tool failures'));}
else if(m.origin==='production_observation')content.append(callout('No synthetic fixture: this is an actual Aster exchange. Secrets are redacted. Only recorded evidence is evaluated.'));
else content.append(callout('No matching original fixture is available for this older report.',true));
if(inputs.batch)content.append(jsonBlock(inputs.batch,'Actual dreaming batch record IDs'));
if(inputs.scenario)content.append(jsonBlock(inputs.scenario,'Scenario steps, expectations and selected evaluators'));
content.append(jsonBlock(m,'Build, fixture hashes and configuration'));
}
if(state.tab==='retrieval'){
const inputs=r.input_data||{};const traces=inputs.retrieval_traces|| (inputs.retrieval_trace?[{trace:inputs.retrieval_trace}]:[]);
if(!traces.length)content.append(callout('This older run has no retrieval/ranking trace. Scores and intermediate inputs are not reconstructed.',true));
else{
if(traces.length>1){const picker=node('select');picker.setAttribute('aria-label','Retrieval snapshot');traces.forEach((t,i)=>{const option=node('option','Snapshot '+(i+1)+' · message '+(t.message_id??'unknown'));option.value=i;picker.append(option);});picker.value=state.retrievalIndex||0;picker.addEventListener('change',()=>{state.retrievalIndex=Number(picker.value);renderDetail();});content.append(picker);}
const t=traces[Math.min(state.retrievalIndex||0,traces.length-1)].trace;
if(t.status!=='captured')content.append(callout(t.reason||'Trace capture was unavailable or incomplete.',true));
else{
const retrieval=t.retrieval||{};const pool=retrieval.candidate_pool||[];const policy=retrieval.ranking_policy||{};const selection=t.llm_selection||{};
content.append(callout(t.cache_hit?'Cache hit: this is the original build trace. Search, ranking and selection were reused, not rerun.':'Fresh retrieval: these are the recorded inputs, rankings and decisions that produced the context.'));
content.append(metadata([['L1 candidate pool',pool.length],['L2 eligible edges',retrieval.graph_pool?.length??0],['Built',date(t.built_at)],['Selection',selection.status||'Not captured'],['Token budget',t.builder_inputs?.budget],['Output tokens',t.builder_output?.token_count]]));
content.append(block('1 · Current request and retrieval query',JSON.stringify(t.request||{retrieval_query:retrieval.query},null,2)));
content.append(block('2 · Ranking policy','Reciprocal-rank fusion: weight / (60 + rank). Lexical 1.0; semantic 1.0; graph 0.7. Recency is an additional arm for query-free reads; otherwise updated time and ID break ties. BM25 is lower-is-better; cosine is higher-is-better. Graph ranking is an evidence signal, not a fabricated similarity score.'));
const byId=new Map(pool.map(n=>[n.id,n]));const finalIds=new Set((t.builder_output?.notes||[]).map(n=>n.id));const reasons=new Map((t.pre_builder_selection?.excluded_notes||[]).map(n=>[n.id,n.reason]));for(const d of t.builder_decisions||[])if(d.layer==='L1'&&d.decision==='excluded')reasons.set(d.id,d.reason);
const scroll=node('div',undefined,'ranking-scroll');const table=node('table',undefined,'checks ranking-table');const head=node('tr');['Fused rank','Memory / disposition','Lexical rank / score','Semantic rank / cosine','Graph rank','Fused score'].forEach(x=>head.append(node('th',x)));table.append(head);
for(const row of retrieval.ranking||[]){const tr=node('tr');const memory=node('td');memory.append(node('b',row.id),node('div',byId.get(row.id)?.text||'','reason'),node('div',finalIds.has(row.id)?'Included':reasons.get(row.id)||'Not included','small'));tr.append(node('td',row.fused_rank),memory,node('td',(row.lexical_rank??'—')+' / '+(row.lexical_score==null?'—':Number(row.lexical_score).toPrecision(5))),node('td',(row.semantic_rank??'—')+' / '+(row.semantic_cosine==null?'—':Number(row.semantic_cosine).toFixed(5))),node('td',row.graph_rank??'—'),node('td',Number(row.fused_score).toFixed(6)));table.append(tr);}scroll.append(table);content.append(scroll);
content.append(jsonBlock(retrieval,'All eligible L1/L2/L3 candidates, exact scores and per-arm contributions'));
content.append(block('3 · Selection outcome',JSON.stringify({status:selection.status,reason:selection.reason,method:t.pre_builder_selection?.method,selected_note_ids:t.pre_builder_selection?.selected_note_ids,selected_edge_ids:t.pre_builder_selection?.selected_edge_ids,include_profile:t.pre_builder_selection?.include_profile},null,2)));
content.append(jsonBlock(selection,'Exact LLM selection input, reference mapping and structured output'),jsonBlock(t.graph_traversals||[],'Graph traversal limits and edge exclusions'));
content.append(block('4 · Exact Context Builder inputs',JSON.stringify(t.builder_inputs||{},null,2)));
const decisions=node('table',undefined,'checks');const dh=node('tr');['Layer / record','Decision','Reason / tokens'].forEach(x=>dh.append(node('th',x)));decisions.append(dh);for(const d of t.builder_decisions||[]){const tr=node('tr');tr.append(node('td',d.layer+' · '+(d.id||'profile')),node('td',d.decision),node('td',d.reason+(d.candidate_tokens!=null?' · '+d.candidate_tokens+' / '+d.budget:'')));decisions.append(tr);}content.append(block('5 · Budget and deduplication','Whole records are included or excluded. Each attempted addition below records its actual token-budget outcome.'));content.append(decisions);
content.append(block('6 · Final Context Builder output',JSON.stringify(t.builder_output||{},null,2)),jsonBlock(t,'Complete recorded trace'));
}}}
if(state.tab==='context'){
const contexts=r.contexts||[];
if(!contexts.length)content.append(callout('No actual Context Builder snapshot was captured for this run. Context checks are not treated as passes.',true));
for(const [i,item] of contexts.entries()){
const c=item.shared_memory||item;content.append(metadata([['Snapshot',i+1],['Tokens',c.token_count??'Not captured'],['Ontology version',c.ontology_version??'Not captured']]));
content.append(block('L3 · Curated profile',c.profile||'No L3 profile text supplied.'));
for(const n of c.notes||[])content.append(block('L1 · '+n.id+' · '+n.kind,n.text+'\nSource message: '+n.source_message+' · Confidence: '+n.confidence));
if(!c.notes?.length)content.append(callout('No L1 notes were supplied.'));
for(const edge of c.graph||[])content.append(block('L2 · Knowledge relationship',edge.subject+' → '+edge.relationship+' → '+edge.object+'\nSupporting notes: '+(edge.note_ids||[]).join(', ')));
content.append(jsonBlock(c,'Exact captured Context Builder object'));}
}
if(state.tab==='output'){
(r.responses||[]).forEach((text,i)=>content.append(block('Response '+(i+1),text,'response')));
if(!r.responses?.length)content.append(callout('No final response was captured.'));
if(!r.tools?.length)content.append(callout(m.origin==='production_observation'?'Complete tool execution evidence was not captured for this observed chat. No zero-tool claim is made.':'No tool starts were recorded for this engineering run.'));
for(const t of r.tools||[]){const d=node('section',undefined,'tool');const title=node('h3');title.append(node('span',t.name),badge(t.status==='completed'?'PASS':t.status==='error'?'ERROR':'SKIP'));d.append(title,jsonBlock(t.arguments||{},'Actual tool arguments'));if(t.result!==undefined)d.append(block('Tool result',typeof t.result==='string'?t.result:JSON.stringify(t.result,null,2)));if(t.error)d.append(callout('Tool error: '+t.error,true));content.append(d);}
}
if(state.tab==='checks'){
const table=node('table',undefined,'checks');const head=node('tr');['Evaluator','Result','Score'].forEach(s=>head.append(node('th',s)));table.append(head);
for(const e of r.evaluations||[]){const tr=node('tr');const label=node('td');label.append(node('b',e.evaluator_id),node('div',(e.group||'technical')+' · v'+e.version+(e.mandatory?' · mandatory':''),'small'),node('div',e.reason,'reason'));tr.append(label);const result=node('td');result.append(badge(e.status));tr.append(result,node('td',e.score==null?'—':e.score.toFixed(2),'score'));table.append(tr);}content.append(table);
}
if(state.tab==='trace'){
if(!r.spans?.length)content.append(callout('No distributed trace was captured for this run. Stored run metadata is shown below.'));
for(const span of r.spans||[]){const d=node('div',undefined,'trace-row');const left=node('div',span.name);left.append(node('small','Span '+span.span_id+' · '+span.status));const right=node('div',seconds(span.duration_seconds));d.append(left,right);content.append(d);}
content.append(jsonBlock(r.metadata?.captured_events||[],'Observed execution events'),jsonBlock(r.state?.subagent_tasks||[],'Actual subagent task envelopes and results'),jsonBlock(r.state?.browser_tasks||[],'Browser task outcomes'),jsonBlock(r.state?.browser_actions||[],'Browser actions and decisions'),jsonBlock(r.contexts||[],'Captured context supplied to the harness'),jsonBlock(r.state||{},'Observed state'),jsonBlock(r.spans||[],'Structured spans'),jsonBlock(r.unavailable||[],'Unavailable capabilities'));}
}
$('unlock-form').addEventListener('submit',async e=>{e.preventDefault();try{await api('/owner-session',{method:'POST',body:JSON.stringify({token:$('key').value})});$('key').value='';notice('');await loadRuns();await loadObserver();await loadOffline();await loadUsers();}catch(e){notice(e.message);}});
$('lock').addEventListener('click',async()=>{await api('/owner-session',{method:'DELETE'});setAccess(false);$('runs').replaceChildren();$('detail-content').replaceChildren();state.detail=null;});
$('refresh').addEventListener('click',async()=>{notice('');await loadRuns();await loadObserver();await loadOffline();await loadUsers();if(state.selected)await select(state.selected);});
$('save-observer').addEventListener('click',async()=>{try{$('save-observer').disabled=true;await api('/observer',{method:'PUT',body:JSON.stringify({enabled:$('auto').checked,judge:$('judge').checked})});notice('');await loadObserver();}catch(e){notice(e.message);}finally{$('save-observer').disabled=false;}});
let searchTimer;for(const id of ['search','origin','status','user-filter'])$(id).addEventListener(id==='search'?'input':'change',()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{state.offset=0;state.selected=null;state.detail=null;$('detail').hidden=true;$('empty-detail').hidden=false;loadRuns();},220);});
$('previous').addEventListener('click',()=>{state.offset=Math.max(0,state.offset-50);loadRuns();});$('next').addEventListener('click',()=>{state.offset+=50;loadRuns();});document.querySelectorAll('[data-tab]').forEach(b=>b.addEventListener('click',()=>{state.tab=b.dataset.tab;renderDetail();}));
async function loadOffline(){try{const d=await api('/offline');$('offline-description').textContent=d.running?'Watching code · '+(d.state||'starting')+(d.last_exit_code!=null?' · Last result: '+(d.last_exit_code===0?'passed':'needs attention'):'')+' · Scripted models, no paid inference':'Run repeatable engineering scenarios automatically after code changes.';$('enable-offline').hidden=d.running;}catch{}}
$('enable-offline').addEventListener('click',async()=>{try{await api('/offline',{method:'POST',body:'{}'});await loadOffline();}catch(e){notice(e.message);}});
async function loadUsers(){try{const d=await api('/users');const select=$('user-filter');const value=select.value;select.replaceChildren();select.append(Object.assign(node('option','All users'),{value:''}),Object.assign(node('option','All synthetic test users'),{value:'__synthetic__'}),Object.assign(node('option','Unspecified user'),{value:'__unknown__'}));for(const kind of ['actual','synthetic']){const group=node('optgroup');group.label=kind==='actual'?'Aster users':'Synthetic test users';for(const u of d.users.filter(u=>u.kind===kind)){const option=node('option',u.username+' · '+u.id.slice(0,12)+' · '+u.count+' runs');option.value=u.id;option.title=u.id;group.append(option);}if(group.children.length)select.append(group);}select.value=value;if(select.selectedIndex<0)select.value='';}catch(e){if(e.status!==401)notice(e.message);}}
loadRuns().then(()=>{if(state.unlocked){loadObserver();loadOffline();loadUsers();}});setInterval(()=>{if(state.unlocked&&!document.hidden){loadRuns();loadObserver();loadOffline();loadUsers();}},10000);
