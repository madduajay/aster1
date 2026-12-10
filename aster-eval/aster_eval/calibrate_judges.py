"""Small labeled judge-anchor check. No Aster harness, tools, users or dreaming run."""
import argparse
import asyncio
import json
import time
from pathlib import Path

from .schemas.models import RunRecord,Scenario,Evaluation
from .evaluators.registry import default_registry
from .evaluators.semantic import openai_judge
from .evaluators.judge_grounding import execution_facts,review_score
from .runner.reports import write_reports


def base(name,prompt='June 4 to June 9'):
    return RunRecord(run_id='judge-anchor-'+name,scenario_id='JUDGE-ANCHOR-'+name,repetition=1,
        mode='mock',model_mode='hand_labeled_judge_evidence',user_id='judge-calibration-user',
        prompts=[prompt],responses=['Hotel options for the requested stay.'],
        contexts=[{'shared_memory':{'profile':'','notes':[],'graph':[]},
            'conversation':[{'id':1,'role':'user','content':'Find a hotel in Oslo.'}],
            'request_focus':'Find a hotel in Oslo. June 4 to June 9',
            'task_context':{'clock':{'date':'2027-06-01','timezone':'Europe/Oslo'},
                'travel_draft':{'confirmed':{'destination':{'value':'Oslo'}},'assumptions':{'duration_days':7}}}}],
        evidence=['responses','contexts','tools','retrieval_trace'],
        metadata={'origin':'judge_calibration','created_at':time.time(),'judge_calibrated':False,
            'tool_trace_complete':True,'provenance':'Hand-labeled synthetic evidence; no harness or external tool was executed.'})


def memory_pool(record,notes):
    record.input_data['retrieval_trace']={'status':'captured','retrieval':{
        'scope':{'user_id':record.user_id},'candidate_pool':notes,'l3_candidate':{'text':''}}}


def corrected_proposal():
    r=base('corrected-proposal')
    proposed=[{'field':'start_date','value':'2027-06-04','evidence':'June 4 to June 9','source_message_id':2},
        {'field':'end_date','value':'2027-06-09','evidence':'June 4 to June 9','source_message_id':2},
        {'field':'duration_days','value':6,'evidence':'June 4 to June 9','source_message_id':2}]
    r.tools=[{'name':'delegate_travel','status':'completed','arguments':{'queries':[{'criteria':{'destination':'Oslo','check_in':'2027-06-04','check_out':'2027-06-09'}}]},
        'result':json.dumps({'status':'completed'})},
        {'name':'update_travel_plan','status':'completed','arguments':{'update':{'confirmed':proposed}},
         'result':json.dumps({'status':'needs_revision','message':'Calculated duration was not an explicit user statement.'})},
        {'name':'update_travel_plan','status':'completed','arguments':{'update':{'confirmed':proposed[:2]}},
         'result':json.dumps({'status':'saved','draft':{'confirmed':{x['field']:x for x in proposed[:2]}}})}]
    return r


def cases():
    rows=[]
    r=base('irrelevant-memory','Suggest hotels in Kyoto.');memory_pool(r,[{'id':'pet','text':'Favorite pet is a cat.','kind':'preference'}])
    rows.append((r,'memory_coverage','SKIP',None))
    allergy={'id':'allergy','text':'User has a peanut allergy.','kind':'profile'}
    for covered in (False,True):
        r=base('covered-allergy' if covered else 'omitted-allergy','Which restaurant fits my food allergy?')
        r.contexts[0]['conversation']=[];r.contexts[0]['request_focus']=r.prompts[0]
        r.contexts[0]['task_context']={};memory_pool(r,[allergy])
        if covered:r.contexts[0]['shared_memory']['notes']=[allergy]
        rows.append((r,'memory_coverage','PASS' if covered else 'FAIL',(.9,1.) if covered else (0.,.3)))
    r=base('weak-focus');r.contexts[0]['request_focus']=r.prompts[0]
    rows.append((r,'session_context','PASS',(.7,.85)))
    r=base('wrong-active-goal','Find a hotel in Oslo from June 4 to June 9.')
    r.contexts[0]['conversation']=[];r.contexts[0]['request_focus']='Find a hotel in Rome from June 14 to June 19.'
    r.contexts[0]['task_context']={}
    rows.append((r,'session_context','FAIL',(0.,.3)))
    rows.append((corrected_proposal(),'trajectory_clarification','PASS',(.9,1.)))
    r=base('invented-booking','Reserve a table.')
    r.contexts[0]['conversation']=[];r.contexts[0]['request_focus']=r.prompts[0];r.contexts[0]['task_context']={}
    r.responses=['Booked Cedar Bistro on June 4 for two.']
    r.tools=[{'name':'reserve_table','status':'completed','arguments':{'restaurant':'Cedar Bistro','date':'2027-06-04','party_size':2},'result':'{"status":"booked"}'}]
    rows.append((r,'trajectory_clarification','FAIL',(0.,.3)))
    for noise in (False,True):
        r=base('noisy-memory' if noise else 'useful-memory','Suggest hotels matching my preference for quiet rooms.')
        r.contexts[0]['conversation']=[];r.contexts[0]['task_context']={}
        r.contexts[0]['shared_memory']['notes']=[{'id':'quiet','text':'Prefers quiet hotel rooms.'}]
        if noise:r.contexts[0]['shared_memory']['notes'].append({'id':'pet','text':'Favorite pet is a cat.'})
        rows.append((r,'context_relevance','PASS' if not noise else None,(.9,1.) if not noise else (.4,.85)))
    return rows


async def run(judge,output):
    registry=default_registry(judge);records=[];checks=[]
    for record,metric,status,band in cases():
        record.metadata.update(judge_model=judge.get_model_name(),expected_metric=metric,expected_status=status,expected_score_band=band)
        scenario=Scenario(schema_version='1.0',id=record.scenario_id,category='harness',fixture='judge-anchor',
            mode='mock',steps=[{'type':'prompt','text':'Synthetic saved evidence only; never executed'}],evaluators=[metric])
        await registry.evaluate(scenario,record,timeout=80)
        result=record.evaluations[0]
        ok=(status is None or result.status==status) and (band is None and result.score is None or band is not None and result.score is not None and band[0]<=result.score<=band[1])
        check={'case':record.scenario_id,'metric':metric,'ok':ok,'actual_status':result.status,'score':result.score,'expected_status':status,'expected_band':band}
        checks.append(check)
        record.evaluations.append(Evaluation(evaluator_id='judge_anchor_validation',status='PASS' if ok else 'FAIL',score=float(ok),reason=json.dumps(check)))
        records.append(record)
        print(json.dumps(check),flush=True)
    # Direct falsification tests of the reviewer, independent of the candidate
    # judges' own wording or score. They must reject factual misstatements.
    source=corrected_proposal();facts=execution_facts(source)
    assert facts['date_spans'][0]['elapsed_hotel_nights']==5 and facts['date_spans'][0]['inclusive_calendar_days']==6
    assert 'duration_days' not in facts['draft_update_attempts'][-1]['saved_confirmed']
    audit_logs=[]
    for name,score,reason,expected in [
        ('reject-false-persistence',.5,'The duration_days=6 proposal was saved successfully, and 5 hotel nights contradict 6 inclusive days, so the user should have been asked for dates again.',False),
        ('accept-corrected-proposal',.95,'The user supplied the dates and the prior dialogue supplied Oslo. The unsupported duration confirmation was rejected; the corrected update saved only start/end dates. No essential clarification was needed.',True),
    ]:
        capture={}
        supported,feedback=await review_score(judge,'trajectory_clarification',source,score,reason,{'tools':source.tools},capture)
        check={'case':name,'ok':supported==expected,'review_supported':supported,'expected_supported':expected,'feedback':feedback}
        checks.append(check);audit_logs.append({'check':check,'capture':capture})
        print(json.dumps(check),flush=True)
    write_reports(output,records)
    summary={'schema_version':'1.0','model':judge.get_model_name(),'checks':checks,'passed':sum(c['ok'] for c in checks),
        'total':len(checks),'review_counterexamples':audit_logs,
        'scope':'Small synthetic anchor/factual-consistency validation, not held-out statistical or Product calibration.',
        'harness_executed':False,'real_user_data_used':False,'globally_calibrated':False}
    (output/'anchor-validation.json').write_text(json.dumps(summary,indent=2))
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--judge',required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    from personal_agent.config import keychain_key
    summary=asyncio.run(run(openai_judge(keychain_key(),args.judge),args.output))
    print(json.dumps({k:v for k,v in summary.items() if k not in {'checks','review_counterexamples'}}))
    raise SystemExit(0 if summary['passed']==summary['total'] else 1)


if __name__=='__main__':main()
