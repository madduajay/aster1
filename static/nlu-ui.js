/* Shared read-only analysis display. All model text is rendered as text. */
window.renderTurnAnalysis=function(analysis){
  const make=(tag,cls,text)=>{const n=document.createElement(tag);n.className=cls||'';if(text!==undefined)n.textContent=text;return n;};
  const box=make('details','turn-analysis');
  const backend=analysis?.backend==='hybrid'?(analysis?.requested_mode==='laya'?'Laya + LLM':'GLiNER + LLM'):analysis?.backend==='laya'?'Laya':analysis?.backend==='gliner'?'GLiNER':analysis?.backend==='llm'?'LLM':analysis?.status==='pending'?'Pending':'Not recorded';
  box.append(make('summary','',`Prompt analysis · ${backend}${analysis?.requested_mode==='llm'?' · LLM only':''}`));
  if(!analysis){box.append(make('p','small muted','Analysis was not recorded for this older prompt. Opening it does not rerun it.'));return box;}
  if(analysis.rerun_of_message_id)box.append(make('p','small muted','Rerun of prompt #'+analysis.rerun_of_message_id+' using current conversation and memory.'));
  box.append(make('p','small muted',`${analysis.requested_mode==='llm'?'LLM only':analysis.requested_mode==='laya'?'Auto — Laya with grounded parameters and uncertain-field fallback':'Auto — GLiNER with grounded parameters and uncertain-field fallback'} · ${analysis.model||'No model result'}${analysis.elapsed_ms!==undefined?' · '+Math.round(analysis.elapsed_ms)+' ms':''}`));
  if(analysis.fallback_reason)box.append(make('p','analysis-reason','Reason: '+analysis.fallback_reason.replaceAll('_',' ')));
  if(analysis.error)box.append(make('p','analysis-reason',analysis.error));
  if(analysis.llm_requested_fields?.length)box.append(make('p','small muted','Fields sent for LLM resolution: '+analysis.llm_requested_fields.join(', ')));
  else if(analysis.tool_task?.action_status==='resolved'&&analysis.requested_mode!=='llm')box.append(make('p','small muted','No LLM field repair was required.'));
  if(analysis.analysis_llm_calls)box.append(make('p','small muted','Analysis LLM invocations: '+analysis.analysis_llm_calls.length));
  if(analysis.timings_ms)box.append(make('p','small muted',`Local analysis: GLiNER ${analysis.timings_ms.gliner??0} ms · Laya ${analysis.timings_ms.laya??0} ms · LLM analysis: ${analysis.timings_ms.llm} ms`));
  if(analysis.tool_task){
    const task=analysis.tool_task;
    box.append(make('p','',`Capability action: ${task.action} · ${task.action_backend||'unresolved'}${Number.isFinite(task.action_confidence)?' · '+(task.action_confidence*100).toFixed(1)+'%':''} · ${task.execution_route||'pending gate'}`));
    if(task.action_status==='resolved')box.append(make('p','small muted','Routing, complexity and memory scopes derive from the bounded capability contract. Their displayed scores inherit action confidence; they are not seven independent model judgments.'));
    if(analysis.shared_parameter_resolution_ms!==undefined)box.append(make('p','small muted','Shared parameter resolution: '+analysis.shared_parameter_resolution_ms+' ms · catalog matches and parsing are shared across all modes.'));
    const details=make('details','analysis-raw');details.append(make('summary','','Task contract, parameter provenance and uncertainty'),make('pre','',JSON.stringify(task,null,2)));box.append(details);
  }
  const p=analysis.prediction;
  if(p){
    const grid=make('dl','analysis-grid');
    const labels={topics:'Topics',intents:'Intents',complexity:'Complexity',memory_required:'Long-term memory needed',memory_scopes:'Memory scopes',subagents:'Suggested subagents',dialogue_act:'Dialogue'};
    for(const [key,label]of Object.entries(labels)){
      let value=p[key];if(Array.isArray(value))value=value.join(', ')||'None';if(typeof value==='boolean')value=value?'Yes':'No';
      const source=analysis.field_sources?.[key];if(source?.status==='unresolved')value='Unresolved';
      const score=source?.confidence??p.confidence?.[key];
      grid.append(make('dt','',label),make('dd','',String(value??'Unknown')+(Number.isFinite(score)&&source?.score_type!=='derived_policy'?' · '+(score*100).toFixed(1)+'%':'')+(source?' · '+source.backend.toUpperCase():'')+(source?.derived_from?' · derived from '+source.derived_from.replaceAll('_',' '):'')+(source?.verification?' · checked: '+source.verification.question.replaceAll('_',' '):'')));
    }
    box.append(grid,make('p','small muted',analysis.score_type==='per_field'?'Sources are shown per field. Local model scores have not been calibrated on Aster; LLM scores are self-reports. They are not interchangeable probabilities.':analysis.score_type==='llm_self_reported'?'Confidence values are LLM self-reports, not calibrated probabilities.':'Local confidence values have not been calibrated on Aster.'));
    if(p.entities?.length){
      const table=make('table','analysis-entities'),head=make('tr');
      ['Entity / parameter','Value','Condition','Confidence','Source','Backend'].forEach(h=>head.append(make('th','',h)));table.append(head);
      for(const entity of p.entities){const source=analysis.entity_sources?.find(e=>e.source_message===entity.source_message&&e.start===entity.start&&e.end===entity.end&&e.type===entity.type);const row=make('tr');[entity.name?entity.type+' · '+entity.name:entity.type,entity.text,entity.condition,source?.score_type==='deterministic_source_match'?'Exact source match':(entity.confidence*100).toFixed(1)+'%',`#${entity.source_message} [${entity.start}, ${entity.end})`,source?source.backend.toUpperCase()+(source.condition_backend!==source.backend?' · condition '+source.condition_backend.toUpperCase():''):'Not recorded'].forEach(v=>row.append(make('td','',v)));table.append(row);}
      const scroll=make('div','analysis-table-scroll');scroll.append(table);box.append(scroll);
    }else box.append(make('p','small muted','No explicit entity or parameter spans recorded. Missing values are not filled with defaults.'));
  }
  if(analysis.stages&&Object.keys(analysis.stages).length){
    const steps=make('ul','analysis-stages');for(const [key,step]of Object.entries(analysis.stages))steps.append(make('li','',key.replaceAll('_',' ')+': '+step.backend+(step.reason?' · '+step.reason:'')));box.append(steps);
  }
  if(analysis.gatekeeper){
    const gate=analysis.gatekeeper;box.append(make('p','',
      'System 1: '+gate.route.replaceAll('_',' ')+' · DeepAgent '+(gate.deepagent_required?'required':'bypassed')));
    const details=make('details','analysis-raw');details.append(make('summary','','System 1 decision, tool and conversation evidence'),
      make('pre','',JSON.stringify(gate,null,2)));box.append(details);
  }
  if(analysis.gliner_attempt){const raw=make('details','analysis-raw');raw.append(make('summary','','GLiNER attempt and scores'),make('pre','',JSON.stringify(analysis.gliner_attempt,null,2)));box.append(raw);}
  if(analysis.laya_attempt){const raw=make('details','analysis-raw');raw.append(make('summary','','Laya attempt, option probabilities and scores'),make('pre','',JSON.stringify(analysis.laya_attempt,null,2)));box.append(raw);}
  return box;
};
