'use strict';
// All requests inspect persisted state. Opening this view never invokes retrieval.
var selectedSession='', sessionUser='', sessionActiveOnly=false, sessionGeneration=0;
var conversationActivityBusy=false, conversationLoadedThrough=0;

function latestTurnMessages(messages){
    // Reverse turn groups, not messages: the answer stays after its prompt.
    // Stable turn numbers also join a prompt/response split across page loads.
    const groups=[];
    for(const message of [...messages].sort((a,b)=>a.id-b.id)){
        const last=groups[groups.length-1];
        if(!last||message.turn_number!=null&&message.turn_number!==last.number||message.turn_number==null&&message.role==='user'){
            groups.push({number:message.turn_number,messages:[message]});
        }else last.messages.push(message);
    }
    return groups.reverse().flatMap(group=>group.messages);
}

function showConversationActivity(activity){
    const box=document.getElementById('conversation-activity');if(!box||!activity.latest)return;
    box.replaceChildren();
    const different=activity.latest.id!==selectedSession;
    const changed=activity.selected&&activity.selected.last_message_id!==conversationLoadedThrough;
    if(!different&&!changed){box.hidden=true;return;}
    box.hidden=false;
    box.append(make('span','',different?'Latest conversation: '+activity.latest.title:'New prompt or response available in this conversation.'));
    const button=make('button','secondary',different?'Show latest conversation':'Show latest turns');
    button.onclick=()=>{selectedSession=activity.latest.id;offset=0;sessionActiveOnly=false;$('search').value='';load();};box.append(button);
}

async function checkConversationActivity(){
    if(conversationActivityBusy||layer!=='conversations'||!selectedUser||document.visibilityState==='hidden'||!document.getElementById('conversation-activity'))return;
    conversationActivityBusy=true;const user=selectedUser,session=selectedSession,request=generation;
    try{
        const data=await api('/api/memory/inspection/users/'+encodeURIComponent(user)+'/conversation-activity'+(session?'?session_id='+encodeURIComponent(session):''));
        if(user!==selectedUser||session!==selectedSession||request!==generation||layer!=='conversations')return;
        showConversationActivity(data);
    }catch{/* Keep the existing snapshot; the reload action displays access errors. */}
    finally{conversationActivityBusy=false;}
}

function startConversationUpdates(){
    window.addEventListener('focus',()=>checkConversationActivity());
    document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')checkConversationActivity();});
    setInterval(()=>checkConversationActivity(),10000);
}

function sessionBase(){return '/api/memory/inspection/users/'+encodeURIComponent(selectedUser)+'/sessions';}
function sessionNote(text){return make('p','small muted snapshot-note',text);}
function cacheAgentLabel(agent){const name=(agent||'').toLowerCase();return ['harness','main','aster','personal_agent'].includes(name)?'Main harness':['dining','travel'].includes(name)?name[0].toUpperCase()+name.slice(1)+' subagent':agent||'Agent not recorded';}
function mainCacheLabel(result){return 'Main harness · '+(({hit:'Cache hit',partial_hit:'Partial cache hit',miss:'Cache miss',not_requested:'No LTM lookup'})[result]||'Lookup pending');}
function sessionContextLabel(label){return /^[CF]\d+$/.test(label||'')?'S'+label:label;}
function longTermLabels(resolution){return resolution.durable_context_labels?.length?resolution.durable_context_labels:resolution.durable_context_label?[resolution.durable_context_label]:[];}
function cacheContextLabel(entry,resolution){const sessionIds=[resolution?.context_id,...(resolution?.supporting_contexts||[]).map(r=>r.context_id)];return entry.context_namespace==='session'||sessionIds.includes(entry.context_id)?'Session '+sessionContextLabel(entry.context_label):'Long-term '+entry.context_label;}
function resolvedContextCard(resolution,cache,container){
    if(!resolution)return;
    const card=make('section','resolved-context-card'),head=make('div','cache-card-heading');
    const names={new:'New context',continue:'Continued context',refine:'Refined context',return:'Returned to context'};
    head.append(make('strong','',(resolution.turn_label?resolution.turn_label+' · ':'')+'Main harness · Session '+sessionContextLabel(resolution.context_label)+' · '+resolution.label),pill(mainCacheLabel(cache?.lookup_result)));
    card.append(head,sessionNote((names[resolution.transition]||resolution.transition)+' · Revision '+resolution.revision+' · '+resolution.method));
    if(resolution.topic)card.append(sessionNote('Topic: '+resolution.topic+' · '+(resolution.scope==='topic'?'General user-level memory':'Specific task or entity memory')));
    if(resolution.durable_context_id)card.append(sessionNote('Long-term context: '+longTermLabels(resolution).join(' + ')+' · '+resolution.durable_context_id));
    if(cache?.head_version)card.append(details({head_version:cache.head_version,backend:cache.backend,contexts:cache.contexts,next_check_at:cache.expires_at,overlay_events:cache.overlay_events,overlay_omitted:cache.overlay_omitted},'Publication versions & conversation watermarks'));
    if(resolution.supporting_contexts?.length)card.append(sessionNote('Supporting session contexts: '+resolution.supporting_contexts.map(r=>sessionContextLabel(r.context_label)+' · '+r.label+(longTermLabels(r).length?' → Long-term '+longTermLabels(r).join(' + '):'')).join(' + ')));
    if(cache?.contexts?.length)card.append(details(cache.contexts.map(r=>({context:cacheContextLabel(r,resolution),label:r.label,role:r.role,lookup:r.cache_hit?'hit':'miss',content:r.content_status||'not captured',entity_identity:r.entity_identity||'not captured',expires_at:r.expires_at,trace:r.id})),'Main harness — per-context cache lookups'));
    if(cache?.content_status==='empty')card.append(sessionNote('No eligible long-term memory was returned for this context. The empty result can be cached.'));
    card.append(make('p','resolved-intent',resolution.intent),sessionNote(resolution.reason));
    if(resolution.scope_kind==='entity')card.append(sessionNote('Entity focus: '+(resolution.attributes||[]).filter(a=>(resolution.focus_keys||[]).includes(a.key)).map(a=>a.value).join(' + ')));
    if(resolution.routing_adjustment)card.append(sessionNote('The service applied the topic/entity identity rule when selecting this context.'));
    if(resolution.validation_errors?.length)card.append(details({attempts:resolution.resolution_attempts,validation_errors:resolution.validation_errors},'Routing validation & repair'));
    if(resolution.timing)card.append(details(resolution.timing,'Context resolver timing & attempts'));
    if(resolution.focus_entities?.length)card.append(details({targets:resolution.entity_identities||[],verification:cache?.entity_identity||cache?.contexts?.find(r=>r.context_id===resolution.context_id)?.entity_identity||'not captured'},'Entity identity & disambiguation'));
    if(resolution.attribute_warnings?.length)card.append(details(resolution.attribute_warnings,'Optional attributes omitted after evidence validation'));
    if(resolution.failure)card.append(sessionNote('Resolver fallback: '+resolution.failure+'. This lookup is isolated from reusable topic contexts.'));
    if(resolution.attributes?.length){const list=make('dl','resolved-attributes');resolution.attributes.forEach(a=>list.append(make('dt','',a.key),make('dd','',a.value+' · source #'+a.source_message)));card.append(list);}
    card.append(sessionNote('Memory needs: '+(resolution.memory_needs||[]).join(' · ')),details(resolution.retrieval_query,'Resolved retrieval query'),details({context_id:resolution.context_id,memory_signature:resolution.memory_signature,coverage_quality:resolution.coverage_quality,source_message_ids:resolution.source_message_ids,cache},'Context & cache identity'));
    container.append(card);
}
function memoryBlocks(payload,container){
    if(payload===null||payload===undefined){container.append(sessionNote('No value stored.'));return;}
    if(Array.isArray(payload)){
        if(!payload.length)container.append(sessionNote('No facts in this entry.'));
        payload.forEach(f=>{const row=make('article','memory-fact');row.append(make('p','',f.text||JSON.stringify(f)));if(f.memory_key)row.append(make('span','small muted',f.memory_key));container.append(row);});return;
    }
    if(!('profile' in payload||'notes' in payload||'graph' in payload)){container.append(details(payload,'Stored value'));return;}
    const layers=[['L3','Curated context',payload.profile],['L1','Memory notes',payload.notes],['L2','Relationships',payload.graph]];
    layers.forEach(([tag,title,value])=>{
        const box=make('section','memory-block'),heading=make('div','memory-block-heading');heading.append(pill(tag),make('h4','',title));box.append(heading);
        if(!value||Array.isArray(value)&&!value.length)box.append(sessionNote('No '+tag+' content supplied.'));
        else if(typeof value==='string')box.append(make('blockquote','',value));
        else value.forEach(item=>{
            const row=make('article','memory-fact');
            if(tag==='L2')row.append(make('p','relationship-text',item.subject+' → '+item.relationship+' → '+item.object));
            else row.append(make('p','',item.text),make('span','small muted',({durable:'Durable memory',this_conversation:'This conversation',historical_conversation:'Historical conversation'})[item.scope]||(!item.session_id?'Durable memory':'Session-scoped')));
            row.append(details(item,'Evidence & provenance'));box.append(row);
        });
        container.append(box);
    });
    if(payload.token_count!==undefined)container.append(sessionNote(payload.token_count+' context tokens · Ontology v'+payload.ontology_version));
    if(payload.agent_memory)container.append(details(payload.agent_memory,'Shared agent context supplied'));
}

function renderSubagentCalls(data,container,onPage){
    const section=make('section','subagent-calls');
    section.append(make('h3','','Subagent calls · '+(data?.total||0)),sessionNote(data?.limitation||'Recorded specialist inputs and memory handoffs.'));
    if(!data?.items?.length)section.append(sessionNote('No subagent execution was recorded for this prompt.'));
    (data?.items||[]).forEach((call,index)=>{
        const card=make('article','subagent-call-card'),head=make('div','cache-card-heading');
        const role=call.role?call.role[0].toUpperCase()+call.role.slice(1):'Unknown';
        head.append(make('strong','',role+' subagent · execution '+(data.total-data.offset-index)),pill(call.status));
        card.append(head,sessionNote(when(call.started)+' · '+call.origin.replaceAll('_',' ')+(call.duration_seconds!==null?' · '+call.duration_seconds+' seconds':'')));
        if(call.note)card.append(sessionNote(call.note));
        const analysis=call.analysis_policy||{},modeLabel=value=>value==='llm'?'LLM only':value==='auto'?'Auto GLiNER':value==='laya'?'Auto Laya':'Not recorded';
        card.append(sessionNote('Analysis mode · parent: '+modeLabel(analysis.parent_mode)+' · sent: '+modeLabel(analysis.requested_mode)+
            ' · applied: '+modeLabel(analysis.applied_mode)+(analysis.verified?' · confirmed':' · not confirmed')));
        if(typeof analysis.gliner_used==='boolean')card.append(sessionNote('GLiNER extraction used: '+(analysis.gliner_used?'Yes':'No')+'. Planning and web research use LLMs; extraction sources are shown below.'));
        for(const extraction of call.extraction_analysis||[]){
            const box=make('section',''),title=make('strong','',extraction.domain+' · '+extraction.stage+(extraction.stage==='research_records'?' · ':' extraction · ')+(extraction.backend||'incomplete')+' · '+(extraction.status||'not recorded'));
            box.append(title,sessionNote('GLiNER '+(extraction.timings_ms?.gliner??0)+' ms · LLM '+(extraction.timings_ms?.llm??0)+' ms'+(extraction.fallback_reason?' · '+extraction.fallback_reason:'')));
            if(extraction.extraction_skipped)box.append(sessionNote('Complete validated task brief reused · GLiNER skipped · Extra LLM parsing skipped. Missing or uncertain fields still use extraction fallback.'));
            if(extraction.stage==='research_records')box.append(sessionNote('Direct JSON from web research · Research calls: '+(extraction.research_attempts?.length??0)+' · Post-research extraction calls: '+extraction.post_research_extraction_calls+' · No GLiNER on research records.'));
            if(extraction.work_reuse){const reuse=extraction.work_reuse;box.append(sessionNote(
                'Extra extraction LLM calls: '+(extraction.llm_attempts?.length??0)+
                (reuse.candidate_llm_calls_avoided?' · Candidate LLM call skipped using GLiNER + cited evidence':'')+
                (reuse.records_not_sent_to_llm?' · '+reuse.records_not_sent_to_llm+' resolved records kept out of LLM repair':'')+
                (reuse.task_llm_calls_avoided?' · Task parse skipped by reusing main’s validated query (not a GLiNER saving)':'')));
            }
            const table=make('table',''),head=make('tr','');['Type','Extracted text','Used from','Confidence','Validation'].forEach(v=>head.append(make('th','',v)));table.append(head);
            for(const entity of extraction.entities||[]){const row=make('tr','');[entity.type,entity.text,entity.backend,typeof entity.confidence==='number'?(entity.confidence*100).toFixed(1)+'%':'Not reported',typeof entity.accepted==='boolean'?(entity.accepted?'Accepted candidate':'Not accepted'):'Supplemental mention'].forEach(v=>row.append(make('td','',v)));table.append(row);}
            box.append(table,sessionNote('GLiNER scores are uncalibrated model scores; LLM scores are self-reported.'),details(extraction,'Field sources, uncertain fields and fallback details'));card.append(box);
            if(extraction.reused_query_fields?.length)box.append(details(extraction.reused_query_fields,'Existing main query fields reused'));
        }
        if(call.error)card.append(sessionNote('Execution error: '+call.error));
        if(call.execution?.results?.length)card.append(sessionNote('Results: '+call.execution.results.map(r=>r.domain+' · '+r.status+(r.missing_fields?.length?' · needs '+r.missing_fields.join(', '):'')).join(' | ')));
        if(call.execution?.execution_error)card.append(details(call.execution.execution_error,'Specialist execution error'));
        const lineage=call.lineage||{},chain=make('section','thread-lineage');
        chain.append(make('h4','','Parent → subagent thread'));
        const ids=make('dl');
        [['Conversation session',lineage.session_id],['Parent run',lineage.parent_run_id],
            ['Parent harness thread',lineage.parent_thread_id],[role+' checkpoint thread',lineage.subagent_thread_id]]
            .forEach(([label,value])=>ids.append(make('dt','',label),make('dd','',value||'Not recorded')));
        chain.append(ids,sessionNote(lineage.verified?'Parent identifiers echoed by the specialist match the sent payload.':
            lineage.source==='sent_in_payload'?'Parent identifiers were sent; specialist confirmation has not been recorded.':
            lineage.source==='derived_from_main_audit'?'Parent identity derived from the main audit; it was not explicitly sent in this older payload.':'Parent identifiers were not recorded for this older call.'));
        card.append(chain);
        card.append(details({call_id:call.id,request_id:call.request_id,run_id:call.run_id,checkpoint_thread_id:call.memory_trace?.checkpoint_thread_id},'Execution identity'));
        card.append(details(call.payload,'Payload sent to '+role+' · credentials redacted'));
        const bundle=call.payload?.memory||{payload:call.payload?.preferences?.shared_memory||{}},trace=call.memory_trace;
        const memory=make('section','memory-block');memory.append(make('h4','',role+' subagent — memory received from main harness'));
        memory.append(sessionNote('This is the bundle handed to '+role+'. Its cache status describes main’s bundle selection, not a separate lookup by '+role+'.'));
        if(bundle.status)memory.append(pill('Main-provided bundle · '+bundle.status.replaceAll('_',' ')));
        memory.append(sessionNote(trace?(trace.initial_bundle_supplied?'Initial bundle supplied during '+trace.model_calls_attempted+' model call attempts.':'The specialist did not report supplying the initial bundle to a model.'):'Saved payload only; execution memory usage was not recorded.'));
        const refs=bundle.contexts||[];
        if(refs.length)memory.append(sessionNote(refs.map(r=>(r.context_label||r.context_id)+' · '+(r.version===null?'unpublished':'V'+r.version)).join(' · ')));
        memory.append(details({head_version:bundle.head_version,status:bundle.status,next_check_at:bundle.next_check_at,contexts:refs},'Context versions & conversation watermarks'));
        memoryBlocks(bundle.payload||{},memory);
        memory.append(details(call.payload?.task_brief||{},'Conversation task brief & cited turns'),details(bundle.uncovered_events||[],'Uncovered conversation memory sent'));
        card.append(memory);
        const lookups=trace?.additional_lookups||[];
        card.append(make('h4','',role+' subagent — own cache lookups · '+lookups.length));
        if(!lookups.length)card.append(sessionNote(trace?'No additional specialist cache lookup was recorded.':'Additional cache lookups were not captured for this older or incomplete execution.'));
        lookups.forEach(read=>card.append(details(read,role+' subagent · '+(read.arguments?.context_id||'Context lookup')+' · '+(read.result?.status||read.status))));
        const research=trace?.research_uses||[];
        card.append(make('h4','',role+' subagent — memory passed to research · '+research.length));
        research.forEach(use=>card.append(details(use,use.domain+' · '+use.stage.replaceAll('_',' ')+' · '+(use.note_ids?.length||0)+' preference notes')));
        if(trace?.effective_research_memory&&lookups.length)card.append(details(trace.effective_research_memory,'Combined memory after cache lookups'));
        section.append(card);
    });
    if(onPage&&data?.total>data.limit){
        const pager=make('div','subagent-call-pager');
        if(data.offset>0){const prev=make('button','secondary','Newer calls');prev.onclick=()=>onPage(Math.max(0,data.offset-data.limit));pager.append(prev);}
        if(data.has_more){const next=make('button','secondary','Older calls');next.onclick=()=>onPage(data.offset+data.limit);pager.append(next);}
        section.append(pager);
    }
    if(data?.redaction)section.append(sessionNote(data.redaction));
    container.append(section);
}

async function loadSubagentCalls(data,message,container,request,offset=0){
    const mine=++sessionGeneration;
    container.replaceChildren(make('div','loading','Reading recorded subagent executions…'));
    try{
        const result=await api(sessionBase()+'/'+encodeURIComponent(data.session.id)+'/prompts/'+message.id+'/subagents?offset='+offset);
        if(request!==generation||mine!==sessionGeneration)return;
        container.replaceChildren(make('div','snapshot-section-title','Subagent handoffs for '+(message.turn_label||'prompt')+' · #'+message.id));
        const reload=make('button','secondary','Reload call snapshot');reload.onclick=()=>loadSubagentCalls(data,message,container,request,offset);container.append(reload);
        renderSubagentCalls(result,container,page=>loadSubagentCalls(data,message,container,request,page));
    }catch(error){if(request===generation&&mine===sessionGeneration)container.replaceChildren(empty('Could not read subagent calls',error.message));}
}

function renderCurrentCache(data,container){
    container.replaceChildren(make('div','snapshot-section-title','Main harness — long-term memory cache'),sessionNote('Stored entries for this conversation at '+when(data.captured_at)+'. Reloading this snapshot does not fetch memory.'));
    if(data.harness_cache){
        const view=data.harness_cache.long_term_context;
        container.append(sessionNote('Main harness cache backend: '+data.harness_cache.backend));
        if(view){
            container.append(details({head_version:view.head_version,created_at:view.created_at,next_check_at:view.next_check_at,manifest:view.manifest},'User publication manifest'));
            view.contexts.forEach(row=>{const card=make('article','cache-card');card.append(make('strong','',row.context_label+' · '+row.state.label+' · V'+row.version),details(row.watermarks,'Coverage by conversation (turn + event)'),details(row.memory,'Cached L1 / L2 / L3 JSON'));container.append(card);});
        }else container.append(sessionNote('No current harness publication cache is stored.'));
        container.append(details((data.harness_cache.chat_context||[]).filter(e=>e.conversation_id===data.session.id),'Stored short-term events for this conversation'));
    }
    if(!data.cache_entries.length&&!data.harness_cache)container.append(empty('No stored cache entries','Entries may have expired, been invalidated, or not yet been created. Inspect a prompt to see its original memory handoff.'));
    if(data.cache_entries.length)container.append(make('h4','','Memory Service cache entries — labeled by requesting agent'));
    data.cache_entries.forEach(entry=>{
        const card=make('article','cache-card'),head=make('div','cache-card-heading');
        head.append(make('strong','',cacheAgentLabel(entry.agent)+' · '+(entry.kind==='context'?'Context Builder result':entry.kind.replaceAll('_',' '))),pill(entry.state));
        card.append(head,sessionNote(entry.agent+' · Created '+when(entry.created_at)+' · Expires '+when(entry.expires_at)+' · '+entry.hit_count+' cache hits'));
        if(entry.resolved_context){const r=entry.resolved_context;card.append(make('p','resolved-intent','Session '+sessionContextLabel(r.context_label)+' · '+r.label),details(r.retrieval_query,'Context retrieval query'));}
        memoryBlocks(entry.contents,card);card.append(details({cache_key:entry.cache_key,memory_revision:entry.memory_revision,ontology_version:entry.ontology_version},'Cache identity'));container.append(card);
    });
    const shared=make('details','record-details user-wide-cache');shared.append(make('summary','','User-wide service cache · '+data.user_wide_cache_entries.length+' entries'),sessionNote('These entries belong to this user across conversations. Each entry identifies its requesting agent.'));
    data.user_wide_cache_entries.forEach(entry=>{const card=make('article','cache-card');card.append(make('strong','',cacheAgentLabel(entry.agent)+' · '+entry.kind),pill(entry.state),sessionNote('Expires '+when(entry.expires_at)));memoryBlocks(entry.contents,card);shared.append(card);});container.append(shared);
}

async function loadPromptMemory(data,message,container,request){
    const mine=++sessionGeneration;container.replaceChildren(make('div','loading','Reading the original memory handoff…'));
    try{
        const result=await api(sessionBase()+'/'+encodeURIComponent(data.session.id)+'/prompts/'+message.id);
        if(request!==generation||mine!==sessionGeneration)return;
        container.replaceChildren(make('div','snapshot-section-title','Prompt execution & memory · '+(result.message.turn_label||message.turn_label||'prompt')+' · message #'+message.id),make('p','prompt-focus',message.content));
        container.append(window.renderSystem1Journal(result.system1));
        resolvedContextCard(result.resolution,result.lookup,container);
        container.append(window.renderTurnAnalysis(result.analysis));
        if(result.subagent_calls)renderSubagentCalls(result.subagent_calls,container,page=>loadSubagentCalls(data,message,container,request,page));
        if(result.status!=='captured'){container.append(empty('Original handoff unavailable',result.reason),sessionNote('No historical context was reconstructed and no cache was refreshed.'));return;}
        container.append(sessionNote(result.limitation));
        const system1Answered=result.system1?.record?.status==='handled_by_system1';
        const insideHarness=['system1_middleware_v1','deepagent_system1_v2'].includes(result.system1?.record?.execution_architecture);
        const memoryOwner=system1Answered?'System 1':'Main DeepAgent harness';
        container.append(make('h3','',memoryOwner+' — original prepared memory'),sessionNote(system1Answered?(insideHarness?'The DeepAgent harness used its System 1 path and checkpointed this turn. Its LLM node was skipped.':'This earlier System 1 path ran outside DeepAgent. DeepAgent was not invoked for this turn.'):'These are saved memory preparation snapshots. Actual graph/model dispatch is identified in the execution section above.'));
        result.snapshots.forEach(snapshot=>{
            if(!result.resolution&&snapshot.resolved_context)resolvedContextCard(snapshot.resolved_context,snapshot.cache,container);
            const card=make('article','prompt-memory-card'),cache=snapshot.cache;
            const origin=snapshot.delivery==='application_response'?'Application response':snapshot.delivery==='followup_reusing_run_context'?'Reused within the same run':cache?.cache_hit===true?'Cache hit':cache?.cache_hit===false?'Fresh memory fetch':'Cache origin not captured';
            const head=make('div','cache-card-heading');head.append(make('strong','',memoryOwner+' · '+origin),pill(snapshot.delivery==='application_response'?'Application response':system1Answered?(insideHarness?'DeepAgent harness · LLM skipped':'Earlier external System 1 path'):'Recorded memory preparation'));
            card.append(head,sessionNote('Recorded '+when(snapshot.captured_at)+' · '+snapshot.delivery.replaceAll('_',' ')));
            if(snapshot.delivery==='resume_prepared')card.append(sessionNote('This was prepared during a resume; it is not proof that new context was injected into the resumed graph.'));
            if(cache?.expires_at)card.append(sessionNote('Original cache expiry: '+when(cache.expires_at)+(cache.expires_at*1000<Date.now()?' · Expired now; original handoff retained.':'')));
            if(!snapshot.complete)card.append(sessionNote('Earlier capture: some short-term fields and legacy facts were not recorded.'));
            const short=make('section','memory-block');short.append(make('h4','',memoryOwner+' — short-term context available'));
            const s=snapshot.short_term||{};
            if(s.summary)short.append(make('blockquote','',s.summary));else short.append(sessionNote(s.summary===null?'Conversation summary was not captured.':'No older conversation summary supplied.'));
            const messages=new Map();for(const key of ['recent_messages','unsummarized_messages','active_request_messages'])for(const m of s[key]||[])if(m.id!==message.id)messages.set(m.id,m);
            if(!messages.size)short.append(sessionNote('No earlier prompt turns in the captured short-term context.'));
            [...messages.values()].sort((a,b)=>a.id-b.id).forEach(m=>{const turn=make('details','context-turn');turn.append(make('summary','',m.role+' #'+m.id+' · '+m.content.slice(0,100)),make('p','turn-text',m.content));short.append(turn);});
            if(s.current_user_message)short.append(sessionNote('Current prompt #'+s.current_user_message.id+' was supplied separately.'));
            if(s.capture_note)short.append(sessionNote(s.capture_note));card.append(short);
            card.append(make('h4','',memoryOwner+' — long-term memory available'));memoryBlocks(snapshot.shared_memory,card);
            const legacy=make('details','record-details');legacy.append(make('summary','','Main harness — legacy facts, profile & session recall'));
            if(snapshot.legacy_facts===null||snapshot.legacy_facts===undefined)legacy.append(sessionNote('Legacy facts were not captured for this older prompt.'));
            else memoryBlocks(snapshot.legacy_facts,legacy);
            if(snapshot.legacy_profile)legacy.append(details(snapshot.legacy_profile,'Legacy profile'));
            if(snapshot.session_recall)legacy.append(details(snapshot.session_recall,'Session recall evidence'));
            if(snapshot.memory_publication)legacy.append(details(snapshot.memory_publication,'Published context versions used'));
            if(snapshot.uncovered_memory_events?.length)legacy.append(details(snapshot.uncovered_memory_events,'Uncovered short-term events supplied to harness'));
            card.append(legacy,details({run_id:snapshot.run_id,cache:snapshot.cache,task_context:snapshot.task_context},'Handoff metadata'));container.append(card);
        });
        if(result.additional_memory_calls.length){container.append(make('h4','','Main harness — additional memory tools'),sessionNote('A run can include several prompt turns. These are main-harness calls associated with the run, not attributed to one turn without evidence.'));result.additional_memory_calls.forEach(call=>container.append(details(call,'Main harness · '+call.tool+' · '+call.status)));}
        container.append(sessionNote('Original handoffs are redacted, size-bounded and retained for '+result.retention_days+' days.'));
    }catch(error){if(request===generation&&mine===sessionGeneration)container.replaceChildren(empty('Could not read handoff',error.message));}
}

async function openSession(id,host,request,before=null,previous=null){
    const mine=++sessionGeneration;selectedSession=id;
    document.querySelectorAll('.conversation-choice').forEach(b=>b.classList.toggle('selected',b.dataset.session===id));
    if(!before)host.replaceChildren(make('div','loading','Reading stored conversation memory…'));
    try{
        const url=sessionBase()+'/'+encodeURIComponent(id)+(before?'?before_message='+before:'');
        const data=await api(url);if(request!==generation||mine!==sessionGeneration)return;
        if(!before)conversationLoadedThrough=Math.max(0,...data.messages.map(m=>m.id));
        if(previous){const combined=new Map([...data.messages,...previous.messages].map(m=>[m.id,m]));data.messages=[...combined.values()].sort((a,b)=>a.id-b.id);}
        host.replaceChildren();const head=make('div','conversation-heading');head.append(make('h3','',data.session.title),make('code','session-id',data.session.id),sessionNote('Snapshot '+when(data.captured_at)+' · '+data.message_count+' visible messages'));
        host.append(head);
        const split=make('div','session-memory-columns'),turns=make('section','turns-column'),memory=make('section','session-memory-column');
        const turnHeading=make('div','snapshot-section-title','Shared short-term conversation turns');turns.append(turnHeading,sessionNote('Used by System 1 and the main harness · Latest turn first · Each prompt is followed by its response. T = turn · SC = conversation context · C = stable long-term context.'));
        if(!data.messages.length)turns.append(empty('No prompt turns yet','This conversation has been created but has no visible messages.'));
        latestTurnMessages(data.messages).forEach(message=>{
            const card=make('article','prompt-turn '+message.role),meta=make('div','turn-meta');meta.append(make('strong','',(message.turn_label?message.turn_label+' · ':'')+(message.role==='user'?'Your prompt':'Aster response')),make('span','', '#'+message.id+' · '+when(message.created)));
            card.append(meta);const body=make('p','turn-text',message.content);card.append(body);
            if(message.role==='user'){
                const lookup=message.memory_lookup,strip=make('div','turn-context-strip');
                if(lookup){strip.append(pill('Session '+sessionContextLabel(lookup.context_label)),make('span','',lookup.label+' · '+lookup.transition));if(longTermLabels(lookup).length)strip.append(pill('Long-term '+longTermLabels(lookup).join(' + ')));strip.append(pill(mainCacheLabel(lookup.lookup_result)));}
                else strip.append(make('span','small muted','Resolved context has not been recorded for this prompt.'));
                card.append(strip,window.renderTurnAnalysis(message.analysis));
            }
            if(message.content.length>600){body.classList.add('collapsed');const expand=make('button','quiet','Show full text');expand.onclick=()=>{const collapsed=body.classList.toggle('collapsed');expand.textContent=collapsed?'Show full text':'Collapse text';};card.append(expand);}
            if(message.role==='user'){
                const actions=make('div','prompt-inspection-actions');
                const select=()=>{host.querySelectorAll('.prompt-turn.selected').forEach(e=>e.classList.remove('selected'));card.classList.add('selected');};
                const button=make('button','inspect-prompt','DeepAgent execution & memory ↗');button.onclick=()=>{select();loadPromptMemory(data,message,memory,request);};
                const calls=make('button','inspect-prompt','Inspect subagent calls ↗');calls.onclick=()=>{select();loadSubagentCalls(data,message,memory,request);};
                actions.append(button,calls);
                card.append(actions);
            }turns.append(card);
        });
        if(data.has_older_messages){const older=make('button','secondary','Load earlier turns');older.onclick=()=>openSession(id,host,request,data.next_before_message,data);turns.append(older);}
        const summary=details(data.short_term.summary||'No stored conversation summary.','Stored conversation summary');turns.append(summary,details(data.short_term.runs,'Agent run state'),details(data.short_term.travel_draft,'Ongoing travel work'));
        const reset=make('button','secondary','Show current conversation cache');reset.onclick=()=>openSession(id,host,request);head.append(reset);
        renderCurrentCache(data,memory);split.append(turns,memory);host.append(split);
        if(!before)host.scrollIntoView({block:'start'});
        checkConversationActivity();
    }catch(error){if(request===generation&&mine===sessionGeneration)host.replaceChildren(empty('Conversation snapshot unavailable',error.message));}
}

async function renderConversations(request){
    if(sessionUser!==selectedUser){sessionUser=selectedUser;selectedSession='';}
    const root=$('content');root.replaceChildren();
    const activity=make('div','conversation-activity');activity.id='conversation-activity';activity.hidden=true;activity.setAttribute('role','status');root.append(activity);
    const toolbar=make('div','conversation-toolbar'),label=make('label','active-filter'),toggle=make('input');toggle.type='checkbox';toggle.checked=sessionActiveOnly;label.append(toggle,document.createTextNode('Active chats only'));
    toggle.onchange=()=>{sessionActiveOnly=toggle.checked;offset=0;load();};toolbar.append(label,sessionNote('Active = activity in the last 30 minutes or a run awaiting completion. Read-only snapshots.'));root.append(toolbar);
    const params=new URLSearchParams({limit:LIMIT,offset,q:$('search').value.trim(),active_only:String(sessionActiveOnly)});
    const data=await api(sessionBase()+'?'+params);if(request!==generation)return;
    const layout=make('div','conversations-layout'),list=make('aside','conversation-list'),detail=make('section','conversation-detail');list.setAttribute('aria-label','Conversations');layout.append(list,detail);root.append(layout);
    if(!data.items.length){detail.append(empty('No matching conversations',sessionActiveOnly?'Turn off “Active chats only” to inspect older conversations.':'Try another search.'));renderPager(data,0);checkConversationActivity();return;}
    if(!data.items.some(s=>s.id===selectedSession))selectedSession=data.items[0].id;
    data.items.forEach(session=>{
        const button=make('button','conversation-choice');button.dataset.session=session.id;button.classList.toggle('selected',session.id===selectedSession);
        button.append(make('strong','',session.title),make('code','',session.id.slice(0,12)),make('span','',when(session.last_activity)),make('span','',session.prompt_count+' prompts · '+session.live_context_entries+' live cache entries'));
        const status=make('div','conversation-status');status.append(pill(session.has_active_run?session.run_status:session.active?'recent':'history'));button.append(status);button.onclick=()=>openSession(session.id,detail,request);list.append(button);
    });
    renderPager(data,data.items.length);await openSession(selectedSession,detail,request);
}
