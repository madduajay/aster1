'use strict';

// Persisted inspection only. This component never executes or refreshes memory.
window.renderSystem1Journal=function(data){
    const section=make('section','system1-inspection');section.setAttribute('aria-label','DeepAgent execution and memory');
    section.append(make('h3','','DeepAgent execution & memory'));
    const record=data?.record;
    const journalNames={handled_by_system1:'Handled by System 1',requires_deepagent:'DeepAgent required',processing:'System 1 in progress',interrupted:'Interrupted'};
    const mainNames={not_invoked:'DeepAgent not invoked for this earlier turn',middleware_completed_without_model:'DeepAgent harness ran · LLM skipped',submitted_to_graph:'Context submitted to DeepAgent graph',submitted_to_model:'Checkpoint evidence supplied in DeepAgent model request',resume_reference_only:'Resumed graph · new context not injected',not_recorded:'DeepAgent handoff not recorded',not_available:'Historical handoff hidden'};
    const received=data?.reuse?.used_by_this_prompt||[],later=data?.reuse?.this_prompt_results_used_later||[];
    const flow=make('div','system1-flow');
    for(const [label,text] of [['System 1',record?journalNames[record.status]||record.status:data?.journal_status==='hidden'?'Execution record hidden':'No execution record recorded'],
        ['Main DeepAgent',mainNames[data?.main_status]||'Handoff not recorded'],
        ['Completed-work reuse',received.length?received.length+' prior result'+(received.length===1?'':'s')+' reused':later.length?later.length+' later reuse'+(later.length===1?'':'s')+' of this turn’s results':'No reuse recorded']]){
        const step=make('div','system1-flow-step');step.append(make('span','small muted',label),make('strong','',text));flow.append(step);
    }
    section.append(flow);
    section.append(sessionNote('Shared conversation memory holds chat turns. The main DeepAgent checkpoint holds System 1 parameters, tool results and execution state. Execution logs support this read-only view.'));
    if(!record){section.append(sessionNote(data?.reason||'No execution record is available for this prompt. Older turns are not reconstructed.'));}
    else{
        section.append(sessionNote('User '+record.user_id+' · conversation '+record.conversation_id+' · prompt #'+record.source_message_id));
        section.append(sessionNote('Recorded '+when(record.created_at)+' · Updated '+when(record.updated_at)+' · Run '+record.run_id));
        if(record.decision?.reason)section.append(make('p','system1-reason',record.decision.reason));
        const task=record.resolved_task||{},params=task.parameters||record.decision?.parameters||record.analysis?.tool_task?.parameters||{};
        const parameters=make('section','system1-block');parameters.append(make('h4','','Resolved parameters'));
        if(Object.keys(params).length){
            const list=make('dl','system1-parameters');
            Object.entries(params).filter(([key])=>key!=='preferences').forEach(([key,value])=>list.append(make('dt','',key.replaceAll('_',' ')),make('dd','',typeof value==='string'?value:JSON.stringify(value))));
            parameters.append(list);
        }else parameters.append(sessionNote('No resolved tool parameters were recorded.'));
        const inherited=new Map();
        for(const h of data?.handoffs||[])if(h.relationship==='this_prompt')for(const evidence of h.completed_evidence||[])if(evidence.source_message_id!==record.source_message_id&&evidence.resolved_task?.parameters)inherited.set(evidence.source_message_id,evidence.resolved_task);
        if(inherited.size){parameters.append(sessionNote('Prior resolved inputs supplied to DeepAgent as historical evidence. Current corrections take precedence.'));
            for(const [source,prior] of inherited)parameters.append(details(prior,'Prior parameters & provenance · prompt #'+source));}
        if(task.unresolved?.length)parameters.append(details(task.unresolved,'Unresolved fields carried into handoff'));
        parameters.append(details({context:record.resolved_context,source_message_ids:task.source_message_ids,
            evidence:task.field_evidence||record.decision?.field_evidence,classification:record.analysis},'Context, classification & parameter evidence'));
        section.append(parameters);
        const memory=make('section','system1-block');memory.append(make('h4','','System 1 — memory available and applied'));
        const applied=record.memory_applied,available=record.memory_available;
        const prefs=applied?.preferences||params.preferences||[];
        if(prefs.length){memory.append(sessionNote(applied?.kind==='preference_recall'?'Saved preferences used for the direct response:':'Saved preferences passed to the tool for ranking:'));
            prefs.forEach(note=>memory.append(make('p','system1-preference',note.text||String(note))));
        }else memory.append(sessionNote(applied?.kind==='live_ledger'?'Exact totals came from the live transaction lookup; saved summaries were not used as totals.':applied?.kind==='none'?'No saved memory was needed for this fixed response.':'No explicit preference use was recorded. Memory availability alone does not establish use.'));
        const publication=record.memory_reference?.publication;
        if(publication){
            const contexts=publication.contexts||[];
            if(contexts.length)memory.append(sessionNote('Recorded cache contexts: '+contexts.map(c=>(c.context_label||c.context_id||'Context')+(c.version!=null?' · V'+c.version:'')+(c.cache_hit===true?' · hit':c.cache_hit===false?' · miss':'')).join(' | ')));
            memory.append(details(record.memory_reference,'Memory versions, cache status & watermarks'));
        }
        if(available){
            memory.append(details(available.short_term,'Short-term source turns & summary available to System 1'));
            if(available.uncovered_events?.length)memory.append(details(available.uncovered_events,'Uncovered conversation events available'));
            const bundle=make('details','record-details');bundle.append(make('summary','','L1 / L2 / L3 memory available to System 1'));
            memoryBlocks(available.long_term,bundle);memory.append(bundle);
        }else memory.append(sessionNote('This earlier journal retained memory references only; its full available memory payload was not recorded.'));
        section.append(memory);
        const tools=make('section','system1-block');tools.append(make('h4','','System 1 — tool attempts & results · '+(record.tool_calls||[]).length));
        if(!record.tool_calls?.length)tools.append(sessionNote('No deterministic tool attempt was recorded.'));
        (record.tool_calls||[]).forEach(call=>{
            const card=make('article','system1-tool'),head=make('div','cache-card-heading');
            head.append(make('strong','',call.tool),pill(call.status==='returned'?'Returned · '+(call.result?.status||'status not reported'):call.status==='uncertain'?'Unconfirmed outcome':'Started · no result recorded'));
            card.append(head,sessionNote('Started '+when(call.started_at)+(call.finished_at?' · Finished '+when(call.finished_at):'')+' · '+call.call_id));
            if(call.result?.records?.length)card.append(sessionNote('Records: '+call.result.records.map(r=>r.name||r.id||'Record').join(' · ')));
            card.append(details(call.parameters,'Exact tool input'),details(call.result??'No confirmed result was recorded.','Recorded tool result'));
            tools.append(card);
        });section.append(tools);
        const response=make('section','system1-block');response.append(make('h4','','System 1 — response'));
        response.append(record.response?details(record.response.content,'Saved response · message #'+record.response.message_id):record.prepared_response?details(record.prepared_response,'Prepared response · not sent as a final response'):sessionNote('No final System 1 response was recorded; see the handoff status.'));
        section.append(response);
    }
    const handoffs=make('section','system1-block');handoffs.append(make('h4','','DeepAgent — checkpoint and model execution'));
    if(!data?.handoffs?.length)handoffs.append(sessionNote(data?.main_status==='not_invoked'?'System 1 answered this turn without invoking DeepAgent.':'No graph/model execution evidence is available for this prompt.'));
    (data?.handoffs||[]).forEach(h=>{
        const card=make('article','system1-tool');card.append(make('strong','',h.relationship==='this_prompt'?'This prompt → main DeepAgent':'This turn’s history → a later DeepAgent request'));
        card.append(sessionNote((mainNames[h.status]||h.status)+' · consuming prompt #'+h.current_message_id+' · '+when(h.created_at)));
        const ids=make('dl','system1-parameters');[['Run',h.run_id],['Checkpoint thread',h.parent_thread_id],['Checkpoint turns supplied',(h.journal_message_ids||[]).map(id=>'#'+id).join(', ')],['Completed tool references',(h.completed_call_ids||[]).join(', ')||'None']].forEach(([k,v])=>ids.append(make('dt','',k),make('dd','',v||'Not recorded')));
        card.append(ids,details(h.memory_reference,h.status==='resume_reference_only'?'Prepared memory references · not newly injected on resume':'Long-term memory references at handoff'));
        if(h.completed_evidence?.length)card.append(details(h.completed_evidence,'Referenced checkpoint parameters, tool results & responses'));
        handoffs.append(card);
    });section.append(handoffs);
    const reuse=make('section','system1-block');reuse.append(make('h4','','Completed work — observed reuse'));
    if(!received.length&&!later.length)reuse.append(sessionNote('No completed-result reuse event was recorded. Supplying history does not by itself count as reuse.'));
    for(const [label,items] of [['Used by this prompt',received],['This turn’s results used later',later]])if(items.length){reuse.append(make('strong','',label));items.forEach(r=>reuse.append(sessionNote(r.tool+' · original prompt #'+r.source_message_id+' → consuming prompt #'+r.consumer_message_id+' · '+(r.created_at?when(r.created_at):'Time not recorded')),details(r,'Reuse evidence')));}
    section.append(reuse,sessionNote(data?.limitation||'Recorded evidence shows supplied context and tool reuse, not an LLM’s internal reasoning.'));
    return section;
};
