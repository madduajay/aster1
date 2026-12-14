'use strict';
// All requests inspect persisted state. Opening this view never invokes retrieval.
var selectedSession='', sessionUser='', sessionActiveOnly=true, sessionGeneration=0;
var conversationActivityBusy=false, conversationLoadedThrough=0;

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
function sessionContextLabel(label){return /^[CF]\d+$/.test(label||'')?'S'+label:label;}
function longTermLabels(resolution){return resolution.durable_context_labels?.length?resolution.durable_context_labels:resolution.durable_context_label?[resolution.durable_context_label]:[];}
function cacheContextLabel(entry,resolution){const sessionIds=[resolution?.context_id,...(resolution?.supporting_contexts||[]).map(r=>r.context_id)];return entry.context_namespace==='session'||sessionIds.includes(entry.context_id)?'Session '+sessionContextLabel(entry.context_label):'Long-term '+entry.context_label;}
function resolvedContextCard(resolution,cache,container){
    if(!resolution)return;
    const card=make('section','resolved-context-card'),head=make('div','cache-card-heading');
    const names={new:'New context',continue:'Continued context',refine:'Refined context',return:'Returned to context'};
    head.append(make('strong','',(resolution.turn_label?resolution.turn_label+' · ':'')+'Session '+sessionContextLabel(resolution.context_label)+' · '+resolution.label),pill(cache?.lookup_result==='hit'?'Cache hit':cache?.lookup_result==='partial_hit'?'Partial cache hit':cache?.lookup_result==='miss'?'Cache miss':cache?.lookup_result==='not_requested'?'No LTM lookup':'Lookup pending'));
    card.append(head,sessionNote((names[resolution.transition]||resolution.transition)+' · Revision '+resolution.revision+' · '+resolution.method));
    if(resolution.topic)card.append(sessionNote('Topic: '+resolution.topic+' · '+(resolution.scope==='topic'?'General user-level memory':'Specific task or entity memory')));
    if(resolution.durable_context_id)card.append(sessionNote('Long-term context: '+longTermLabels(resolution).join(' + ')+' · '+resolution.durable_context_id));
    if(cache?.head_version)card.append(details({head_version:cache.head_version,backend:cache.backend,contexts:cache.contexts,next_check_at:cache.expires_at,overlay_events:cache.overlay_events,overlay_omitted:cache.overlay_omitted},'Publication versions & conversation watermarks'));
    if(resolution.supporting_contexts?.length)card.append(sessionNote('Supporting session contexts: '+resolution.supporting_contexts.map(r=>sessionContextLabel(r.context_label)+' · '+r.label+(longTermLabels(r).length?' → Long-term '+longTermLabels(r).join(' + '):'')).join(' + ')));
    if(cache?.contexts?.length)card.append(details(cache.contexts.map(r=>({context:cacheContextLabel(r,resolution),label:r.label,role:r.role,lookup:r.cache_hit?'hit':'miss',content:r.content_status||'not captured',entity_identity:r.entity_identity||'not captured',expires_at:r.expires_at,trace:r.id})),'Per-context cache lookups'));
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

function renderCurrentCache(data,container){
    container.replaceChildren(make('div','snapshot-section-title','Long-term memory cache'),sessionNote('Stored entries for this conversation at '+when(data.captured_at)+'. Reloading this snapshot does not fetch memory.'));
    if(data.harness_cache){
        const view=data.harness_cache.long_term_context;
        container.append(sessionNote('Harness cache backend: '+data.harness_cache.backend));
        if(view){
            container.append(details({head_version:view.head_version,created_at:view.created_at,next_check_at:view.next_check_at,manifest:view.manifest},'User publication manifest'));
            view.contexts.forEach(row=>{const card=make('article','cache-card');card.append(make('strong','',row.context_label+' · '+row.state.label+' · V'+row.version),details(row.watermarks,'Coverage by conversation (turn + event)'),details(row.memory,'Cached L1 / L2 / L3 JSON'));container.append(card);});
        }else container.append(sessionNote('No current harness publication cache is stored.'));
        container.append(details((data.harness_cache.chat_context||[]).filter(e=>e.conversation_id===data.session.id),'Stored short-term events for this conversation'));
    }
    if(!data.cache_entries.length&&!data.harness_cache)container.append(empty('No stored cache entries','Entries may have expired, been invalidated, or not yet been created. Inspect a prompt to see its original memory handoff.'));
    data.cache_entries.forEach(entry=>{
        const card=make('article','cache-card'),head=make('div','cache-card-heading');
        head.append(make('strong','',entry.kind==='context'?'Context Builder result':entry.kind.replaceAll('_',' ')),pill(entry.state));
        card.append(head,sessionNote(entry.agent+' · Created '+when(entry.created_at)+' · Expires '+when(entry.expires_at)+' · '+entry.hit_count+' cache hits'));
        if(entry.resolved_context){const r=entry.resolved_context;card.append(make('p','resolved-intent','Session '+sessionContextLabel(r.context_label)+' · '+r.label),details(r.retrieval_query,'Context retrieval query'));}
        memoryBlocks(entry.contents,card);card.append(details({cache_key:entry.cache_key,memory_revision:entry.memory_revision,ontology_version:entry.ontology_version},'Cache identity'));container.append(card);
    });
    const shared=make('details','record-details user-wide-cache');shared.append(make('summary','','User-wide cache · '+data.user_wide_cache_entries.length+' entries'),sessionNote('These entries belong to this user across conversations; they are not session-specific.'));
    data.user_wide_cache_entries.forEach(entry=>{const card=make('article','cache-card');card.append(make('strong','',entry.kind),pill(entry.state),sessionNote('Expires '+when(entry.expires_at)));memoryBlocks(entry.contents,card);shared.append(card);});container.append(shared);
}

async function loadPromptMemory(data,message,container,request){
    const mine=++sessionGeneration;container.replaceChildren(make('div','loading','Reading the original memory handoff…'));
    try{
        const result=await api(sessionBase()+'/'+encodeURIComponent(data.session.id)+'/prompts/'+message.id);
        if(request!==generation||mine!==sessionGeneration)return;
        container.replaceChildren(make('div','snapshot-section-title','Memory supplied for '+(result.message.turn_label||message.turn_label||'prompt')+' · message #'+message.id),make('p','prompt-focus',message.content));
        resolvedContextCard(result.resolution,result.lookup,container);
        if(result.status!=='captured'){container.append(empty('Original handoff unavailable',result.reason),sessionNote('No historical context was reconstructed and no cache was refreshed.'));return;}
        container.append(sessionNote(result.limitation));
        result.snapshots.forEach(snapshot=>{
            if(!result.resolution&&snapshot.resolved_context)resolvedContextCard(snapshot.resolved_context,snapshot.cache,container);
            const card=make('article','prompt-memory-card'),cache=snapshot.cache;
            const origin=snapshot.delivery==='application_response'?'Application response':snapshot.delivery==='followup_reusing_run_context'?'Reused within the same run':cache?.cache_hit===true?'Cache hit':cache?.cache_hit===false?'Fresh memory fetch':'Cache origin not captured';
            const head=make('div','cache-card-heading');head.append(make('strong','',origin),pill(snapshot.delivery==='application_response'?'No agent invocation':snapshot.supplied_to_harness===true?'Supplied to harness':snapshot.supplied_to_harness===false?'Prepared only':'Recorded handoff'));
            card.append(head,sessionNote('Recorded '+when(snapshot.captured_at)+' · '+snapshot.delivery.replaceAll('_',' ')));
            if(snapshot.delivery==='resume_prepared')card.append(sessionNote('This was prepared during a resume; it is not proof that new context was injected into the resumed graph.'));
            if(cache?.expires_at)card.append(sessionNote('Original cache expiry: '+when(cache.expires_at)+(cache.expires_at*1000<Date.now()?' · Expired now; original handoff retained.':'')));
            if(!snapshot.complete)card.append(sessionNote('Earlier capture: some short-term fields and legacy facts were not recorded.'));
            const short=make('section','memory-block');short.append(make('h4','','Short-term context supplied'));
            const s=snapshot.short_term||{};
            if(s.summary)short.append(make('blockquote','',s.summary));else short.append(sessionNote(s.summary===null?'Conversation summary was not captured.':'No older conversation summary supplied.'));
            const messages=new Map();for(const key of ['recent_messages','unsummarized_messages','active_request_messages'])for(const m of s[key]||[])if(m.id!==message.id)messages.set(m.id,m);
            if(!messages.size)short.append(sessionNote('No earlier prompt turns in the captured short-term context.'));
            [...messages.values()].sort((a,b)=>a.id-b.id).forEach(m=>{const turn=make('details','context-turn');turn.append(make('summary','',m.role+' #'+m.id+' · '+m.content.slice(0,100)),make('p','turn-text',m.content));short.append(turn);});
            if(s.current_user_message)short.append(sessionNote('Current prompt #'+s.current_user_message.id+' was supplied separately.'));
            if(s.capture_note)short.append(sessionNote(s.capture_note));card.append(short);
            memoryBlocks(snapshot.shared_memory,card);
            const legacy=make('details','record-details');legacy.append(make('summary','','Other memory supplied · legacy facts, profile & session recall'));
            if(snapshot.legacy_facts===null||snapshot.legacy_facts===undefined)legacy.append(sessionNote('Legacy facts were not captured for this older prompt.'));
            else memoryBlocks(snapshot.legacy_facts,legacy);
            if(snapshot.legacy_profile)legacy.append(details(snapshot.legacy_profile,'Legacy profile'));
            if(snapshot.session_recall)legacy.append(details(snapshot.session_recall,'Session recall evidence'));
            if(snapshot.memory_publication)legacy.append(details(snapshot.memory_publication,'Published context versions used'));
            if(snapshot.uncovered_memory_events?.length)legacy.append(details(snapshot.uncovered_memory_events,'Uncovered short-term events supplied to harness'));
            card.append(legacy,details({run_id:snapshot.run_id,cache:snapshot.cache,task_context:snapshot.task_context},'Handoff metadata'));container.append(card);
        });
        if(result.additional_memory_calls.length){container.append(make('h4','','Additional memory tools · run-level evidence'),sessionNote('A run can include several prompt turns. These calls are associated with the run, not attributed to one turn without evidence.'));result.additional_memory_calls.forEach(call=>container.append(details(call,call.tool+' · '+call.status)));}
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
        const turnHeading=make('div','snapshot-section-title','Short-term memory · prompt turns');turns.append(turnHeading,sessionNote('T = turn · SC = context within this conversation · C = stable long-term context across conversations.'));
        if(data.has_older_messages){const older=make('button','secondary','Load earlier turns');older.onclick=()=>openSession(id,host,request,data.next_before_message,data);turns.append(older);}
        if(!data.messages.length)turns.append(empty('No prompt turns yet','This conversation has been created but has no visible messages.'));
        data.messages.forEach(message=>{
            const card=make('article','prompt-turn '+message.role),meta=make('div','turn-meta');meta.append(make('strong','',(message.turn_label?message.turn_label+' · ':'')+(message.role==='user'?'Your prompt':'Aster response')),make('span','', '#'+message.id+' · '+when(message.created)));
            card.append(meta);const body=make('p','turn-text',message.content);card.append(body);
            if(message.role==='user'){
                const lookup=message.memory_lookup,strip=make('div','turn-context-strip');
                if(lookup){strip.append(pill('Session '+sessionContextLabel(lookup.context_label)),make('span','',lookup.label+' · '+lookup.transition));if(longTermLabels(lookup).length)strip.append(pill('Long-term '+longTermLabels(lookup).join(' + ')));strip.append(pill(lookup.lookup_result==='hit'?'Cache hit':lookup.lookup_result==='partial_hit'?'Partial cache hit':lookup.lookup_result==='miss'?'Cache miss':lookup.lookup_result==='not_requested'?'No LTM lookup':'Lookup pending'));}
                else strip.append(make('span','small muted','Resolved context has not been recorded for this prompt.'));
                card.append(strip);
            }
            if(message.content.length>600){body.classList.add('collapsed');const expand=make('button','quiet','Show full text');expand.onclick=()=>{const collapsed=body.classList.toggle('collapsed');expand.textContent=collapsed?'Show full text':'Collapse text';};card.append(expand);}
            if(message.role==='user'){const button=make('button','inspect-prompt','Inspect memory supplied ↗');button.onclick=()=>{host.querySelectorAll('.prompt-turn.selected').forEach(e=>e.classList.remove('selected'));card.classList.add('selected');loadPromptMemory(data,message,memory,request);};card.append(button);}turns.append(card);
        });
        const summary=details(data.short_term.summary||'No stored conversation summary.','Stored conversation summary');turns.append(summary,details(data.short_term.runs,'Agent run state'),details(data.short_term.travel_draft,'Ongoing travel work'));
        const reset=make('button','secondary','Show current conversation cache');reset.onclick=()=>openSession(id,host,request);head.append(reset);
        renderCurrentCache(data,memory);split.append(turns,memory);host.append(split);checkConversationActivity();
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
