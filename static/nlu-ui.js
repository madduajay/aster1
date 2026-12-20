/* Shared read-only analysis display. All model text is rendered as text. */
window.renderTurnAnalysis=function(analysis){
  const make=(tag,cls,text)=>{const n=document.createElement(tag);n.className=cls||'';if(text!==undefined)n.textContent=text;return n;};
  const box=make('details','turn-analysis');
  const backend=analysis?.backend==='hybrid'?(analysis?.requested_mode==='laya'?'Laya + LLM':'GLiNER + LLM'):analysis?.backend==='laya'?'Laya':analysis?.backend==='gliner'?'GLiNER':analysis?.backend==='llm'?'LLM':analysis?.status==='pending'?'Pending':'Not recorded';
  box.append(make('summary','',`Prompt analysis · ${backend}${analysis?.requested_mode==='llm'?' · LLM only':''}`));
  if(!analysis){box.append(make('p','small muted','Analysis was not recorded for this older prompt. Opening it does not rerun it.'));return box;}
  if(analysis.rerun_of_message_id)box.append(make('p','small muted','Rerun of prompt #'+analysis.rerun_of_message_id+' using current conversation and memory.'));
  box.append(make('p','small muted',`${analysis.requested_mode==='llm'?'LLM only':analysis.requested_mode==='laya'?'Auto — Laya classifications + LLM entities':'Auto — GLiNER classifications + entities, uncertain-field LLM fallback'} · ${analysis.model||'No model result'}${analysis.elapsed_ms!==undefined?' · '+Math.round(analysis.elapsed_ms)+' ms':''}`));
  if(Number.isFinite(analysis.confidence_threshold))box.append(make('p','small muted',`Acceptance threshold: ${(analysis.confidence_threshold*100).toFixed(0)}% · conflicting fields still require interpretation.`));
  if(analysis.fallback_reason)box.append(make('p','analysis-reason','Reason: '+analysis.fallback_reason.replaceAll('_',' ')));
  if(analysis.error)box.append(make('p','analysis-reason',analysis.error));
  if(analysis.recovery)box.append(make('p','analysis-reason',`Analysis recovery: ${analysis.recovery.status} · native DeepAgent structured output${analysis.recovery.duration_ms!==undefined?' · '+analysis.recovery.duration_ms+' ms (included in main-model timing)':''}${analysis.recovery.fields?.length?' · fields: '+analysis.recovery.fields.join(', '):''}`));
  if(analysis.llm_requested_fields?.length)box.append(make('p','small muted','Fields sent for LLM resolution: '+analysis.llm_requested_fields.join(', ')));
  else if(!analysis.deferred_fields?.length&&analysis.tool_task?.action_status==='resolved'&&analysis.requested_mode!=='llm')box.append(make('p','small muted','No LLM field repair was required.'));
  if(analysis.deferred_fields?.length)box.append(make('p','small muted','Interpretation shared with DeepAgent reasoning: '+analysis.deferred_fields.join(', ')+(analysis.deferred_resolved_by?' · resolved in the required main model call':' · pending native structured response')+'. Laya entities still use the LLM.'));
  if(analysis.checkpoint_entities?.length)box.append(make('p','small muted','Prior model-resolved facts available from the native checkpoint: '+analysis.checkpoint_entities.length+' · source IDs retained · entity extraction covers only this prompt.'));
  if(analysis.main_resolution_ms!==undefined)box.append(make('p','small muted','Shared main reasoning + interpretation call: '+analysis.main_resolution_ms+' ms; this is included in main-model timing, not an additional analysis call.'));
  if(analysis.analysis_llm_calls)box.append(make('p','small muted','Analysis LLM invocations: '+analysis.analysis_llm_calls.length));
  if(analysis.deferred_entity_repair)box.append(make('p','small muted','Additional LLM NER repair covered only invalid entity spans. Valid classifications and entities from the main call were retained.'));
  if(analysis.timings_ms)box.append(make('p','small muted',`Local analysis: GLiNER ${analysis.timings_ms.gliner??0} ms · Laya ${analysis.timings_ms.laya??0} ms · LLM analysis: ${analysis.timings_ms.llm} ms`));
  if(analysis.tool_task){
    const task=analysis.tool_task;
    box.append(make('p','',`Capability action: ${task.action} · ${task.action_backend||'unresolved'}${Number.isFinite(task.action_confidence)?' · '+(task.action_confidence*100).toFixed(1)+'%':''} · ${task.execution_route||'pending gate'}`));
    if(analysis.interpretation_policy==='model_classification_and_entities')box.append(make('p','small muted','Classification, action and entity spans come from the selected model path. Memory scopes and execution eligibility are application policies. Shared code validates spans and normalizes values; it does not extract replacement entities.'));
    else if(task.action_status==='resolved')box.append(make('p','small muted','Historical capability-contract interpretation.'));
    if(analysis.shared_parameter_resolution_ms!==undefined)box.append(make('p','small muted','Shared parameter resolution: '+analysis.shared_parameter_resolution_ms+' ms · catalog matches and parsing are shared across all modes.'));
    const details=make('details','analysis-raw');details.append(make('summary','','Task contract, parameter provenance and uncertainty'),make('pre','',JSON.stringify(task,null,2)));box.append(details);
  }
  const p=analysis.prediction;
  if(p){
    const grid=make('dl','analysis-grid');
    const labels={action:'Selected action',topics:'Topics',intents:'Intents',complexity:'Complexity',memory_required:'Long-term memory needed',memory_scopes:'Memory scopes',subagents:'Suggested subagents',dialogue_act:'Dialogue'};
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
      'DeepAgent System 1: '+gate.route.replaceAll('_',' ')+' · System 2 reasoning '+(gate.deepagent_required?'required':'skipped')));
    const details=make('details','analysis-raw');details.append(make('summary','','System 1 decision, tool and conversation evidence'),
      make('pre','',JSON.stringify(gate,null,2)));box.append(details);
  }
  if(analysis.gliner_attempt?.inference_timings_ms){const t=analysis.gliner_attempt.inference_timings_ms;box.append(make('p','small muted',`GLiNER model inference: classification ${t.classification} ms · entity extraction ${t.entities} ms · tool action ${t.action??0} ms${analysis.gliner_attempt.action_classification_skipped?' (skipped for reasoning)':''}`));}
  if(analysis.gliner_attempt){const raw=make('details','analysis-raw');raw.append(make('summary','','GLiNER attempt and scores'),make('pre','',JSON.stringify(analysis.gliner_attempt,null,2)));box.append(raw);}
  if(analysis.laya_attempt?.inference_timings_ms){const t=analysis.laya_attempt.inference_timings_ms;box.append(make('p','small muted',`Laya model inference: current task ${t.current_task??0} ms · conversation dialogue ${t.dialogue??0} ms · label coverage ${t.coverage??0} ms · tool action ${t.action??0} ms. Intent, topic and complexity use only this prompt; dialogue uses relevant conversation. Entities use the LLM.`));}
  if(analysis.laya_attempt){const raw=make('details','analysis-raw');raw.append(make('summary','','Laya attempt, option probabilities and scores'),make('pre','',JSON.stringify(analysis.laya_attempt,null,2)));box.append(raw);}
  return box;
};
