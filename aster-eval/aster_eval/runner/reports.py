import json
import hashlib
import statistics
from collections import Counter,defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

LEGACY_REEVALUATION_JUDGES=('relevance','context_relevance','trajectory_accuracy','trajectory_efficiency',
    'trajectory_clarification','trajectory_recovery')
REEVALUATION_JUDGES=('relevance','context_relevance','memory_coverage','session_context',*LEGACY_REEVALUATION_JUDGES[2:])
EXECUTION_FIELDS=('user_id','session_ids','prompts','responses','tools','contexts','state','execution_error',
    'mode','model_mode','trace_id','model_calls','tokens','duration_seconds','spans','evidence','unavailable')


def execution_fingerprint(record):
    value={field:getattr(record,field) for field in EXECUTION_FIELDS}
    # Pydantic defaults may be integer 0 while a report round-trip yields 0.0.
    value['duration_seconds']=float(record.duration_seconds)
    value['input_evidence']={k:v for k,v in record.input_data.items() if k not in {'provenance','trajectory_judges','deepeval_judges'}}
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def retain_technical_checks(source,reevaluation,source_report):
    """Carry forward measured checks only when the saved execution evidence matches."""
    for field in EXECUTION_FIELDS:
        if getattr(source,field)!=getattr(reevaluation,field):
            raise ValueError('Cannot retain technical checks: changed execution evidence '+field)
    if execution_fingerprint(source)!=execution_fingerprint(reevaluation):
        raise ValueError('Cannot retain technical checks: changed execution evidence input diagnostics')
    ids=[e.evaluator_id for e in reevaluation.evaluations]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate reevaluation checks')
    retained=[]
    provenance=reevaluation.metadata.setdefault('retained_technical_checks',{})
    technical=[e for e in source.evaluations if e.group=='technical']
    if len({e.evaluator_id for e in technical})!=len(technical):raise ValueError('Duplicate source technical checks')
    for e in source.evaluations:
        if e.group!='technical' or e.evaluator_id in ids:continue
        retained.append(e.model_copy(deep=True));ids.append(e.evaluator_id)
        provenance[e.evaluator_id]=source.metadata.get('retained_technical_checks',{}).get(e.evaluator_id,{'source_run_id':source.run_id,'source_report':str(source_report),
            'evaluated_at':source.metadata.get('evaluated_at',source.metadata.get('created_at')),
            'rerun':False}).copy()
        reevaluation.metadata.setdefault('evaluator_versions',{})[e.evaluator_id]=e.version
    reevaluation.evaluations=retained+reevaluation.evaluations
    reevaluation.metadata['reevaluation']={'source_run_id':source.run_id,'source_report':str(source_report),
        'policy_version':2,
        'execution_sha256':execution_fingerprint(source),
        'technical_checks':[e.model_dump() for e in technical],
        'required_judges':list(REEVALUATION_JUDGES)}
    return reevaluation


def validate_reevaluation(record):
    manifest=record.metadata.get('reevaluation')
    if not manifest:
        if record.run_id.startswith('reeval-') or record.metadata.get('reeval_source_run_id') or record.metadata.get('retained_technical_checks'):
            raise ValueError('Reevaluation requires a source technical-check manifest')
        return
    if manifest.get('execution_sha256')!=execution_fingerprint(record):
        raise ValueError('Reevaluation execution evidence changed')
    checks=manifest.get('technical_checks',[])
    if not checks:raise ValueError('Reevaluation source has no technical checks; use the original complete report')
    actual={e.evaluator_id:e for e in record.evaluations}
    if len(actual)!=len(record.evaluations):raise ValueError('Duplicate reevaluation checks')
    for check in checks:
        eid=check['evaluator_id']
        if eid not in actual or actual[eid].model_dump()!=check:
            raise ValueError('Reevaluation must retain the original technical check '+eid)
        if record.metadata.get('retained_technical_checks',{}).get(eid,{}).get('rerun') is not False:
            raise ValueError('Retained technical check requires original provenance '+eid)
    required=REEVALUATION_JUDGES if manifest.get('policy_version',1)>=2 else LEGACY_REEVALUATION_JUDGES
    for eid in required:
        if eid not in actual or actual[eid].group!='reference_free':
            raise ValueError('Reevaluation must include DeepEval and AgentEvals judge '+eid)


def case_status(record):
    if record.execution_error:return 'ERROR'
    if any(e.status=='ERROR' or (e.mandatory and e.status=='SKIP') for e in record.evaluations):return 'ERROR'
    if any(e.status=='FAIL' and (e.group=='technical' or e.mandatory) for e in record.evaluations):return 'FAIL'
    if not record.evaluations or all(e.status=='SKIP' for e in record.evaluations):return 'SKIP'
    return 'PASS'


def exit_code(records):
    states=[case_status(r) for r in records]
    if not states or 'ERROR' in states or all(s=='SKIP' for s in states):return 2
    return 1 if 'FAIL' in states else 0


def summarize(records):
    groups={}
    for name in ('technical','reference_free','product'):
        es=[e for r in records for e in r.evaluations if e.group==name]
        counts=Counter(e.status for e in es)
        groups[name]={'counts':{s:counts[s] for s in ('PASS','FAIL','SKIP','ERROR')},
            'measured_pass_rate':counts['PASS']/(counts['PASS']+counts['FAIL']) if counts['PASS']+counts['FAIL'] else None}
    repeats=defaultdict(list)
    for r in records:repeats[r.scenario_id].append(r)
    variability={k:{'runs':len(rs),'pass_rate':sum(case_status(r)=='PASS' for r in rs)/len(rs),
        'latency_min':min(r.duration_seconds for r in rs),'latency_max':max(r.duration_seconds for r in rs),
        'latency_stddev':statistics.pstdev(r.duration_seconds for r in rs)} for k,rs in repeats.items()}
    latencies=sorted(r.duration_seconds for r in records)
    return {'cases':dict(Counter(case_status(r) for r in records)),'groups':groups,'repetitions':variability,
        'latency':{'samples':len(latencies),'median_seconds':statistics.median(latencies) if latencies else None,
            'p95_seconds':latencies[max(0,int(len(latencies)*.95)-1)] if len(latencies)>=20 else None},
        'cost_estimate':None,'cost_note':'No validated provider price table; unknown is not zero.',
        'product_acceptance':'NOT ESTABLISHED: engineering cases and uncalibrated judges are not Product acceptance.',
        'exit_code':exit_code(records)}


def compare_baseline(records,path):
    baseline=json.loads(Path(path).read_text())
    if baseline.get('schema_version')!='1.0':raise ValueError('Unsupported baseline version')
    old={(r['scenario_id'],r['repetition']):r for r in baseline['runs']}
    current_keys={(r.scenario_id,r.repetition) for r in records}
    if set(old)!=current_keys:raise ValueError('Baseline scenario/repetition coverage mismatch')
    changes=[]
    for r in records:
        key=(r.scenario_id,r.repetition)
        if key not in old:raise ValueError('Baseline does not cover '+r.scenario_id)
        previous=old[key]
        for field in ('mode','model_mode'):
            if previous[field]!=getattr(r,field):raise ValueError('Baseline mode mismatch: '+field)
        for field in ('fixture_sha256','scenario_sha256','runtime_config','model','judge_model','rubric_version','package_versions','evaluator_versions'):
            if previous['metadata'].get(field)!=r.metadata.get(field):raise ValueError('Baseline configuration mismatch: '+field)
        old_evals={e['evaluator_id']:e for e in previous['evaluations']}
        for e in r.evaluations:
            before=old_evals.get(e.evaluator_id,{})
            if before.get('status')=='PASS' and e.status!='PASS':
                changes.append({'scenario_id':r.scenario_id,'repetition':r.repetition,'evaluator_id':e.evaluator_id,'before':'PASS','after':e.status})
    return changes


def write_reports(directory,records,regressions=None):
    for record in records:validate_reevaluation(record)
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=False);directory.chmod(0o700)
    summary=summarize(records);summary['regressions']=regressions or []
    if regressions:summary['exit_code']=max(1,summary['exit_code'])
    report={'schema_version':'1.0','summary':summary,'runs':[r.model_dump() for r in records]}
    (directory/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
    tests=sum(len(r.evaluations)+bool(r.execution_error) for r in records)
    suite=ET.Element('testsuite',name='aster-eval',tests=str(tests),failures='0',errors='0',skipped='0',time=str(sum(r.duration_seconds for r in records)))
    counters=Counter()
    for r in records:
        for e in r.evaluations:
            test=ET.SubElement(suite,'testcase',classname=r.scenario_id,name=f'{e.evaluator_id}[{r.repetition}]',time=str(e.duration_seconds))
            status=e.status
            if status=='FAIL':ET.SubElement(test,'failure',message=e.reason);counters['failures']+=1
            elif status=='ERROR' or (e.mandatory and status=='SKIP'):
                ET.SubElement(test,'error',message=e.reason);counters['errors']+=1
            elif status=='SKIP':ET.SubElement(test,'skipped',message=e.reason);counters['skipped']+=1
        if r.execution_error:
            test=ET.SubElement(suite,'testcase',classname=r.scenario_id,name=f'execution[{r.repetition}]')
            ET.SubElement(test,'error',message=r.execution_error);counters['errors']+=1
    for k in ('failures','errors','skipped'):suite.set(k,str(counters[k]))
    ET.ElementTree(suite).write(directory/'junit.xml',encoding='utf-8',xml_declaration=True)
    def esc(x):return str(x).replace('|','\\|').replace('\n',' ').replace('<','&lt;').replace('>','&gt;')
    lines=['# Aster Eval report','',f"Exit code: {summary['exit_code']}",summary['product_acceptance'],'',
        '| Scenario / repeat | Model mode | Evaluator | Status | Score | Explanation |','|---|---|---|---|---|---|']
    for r in records:
        for e in r.evaluations:lines.append('| '+' | '.join(esc(x) for x in [f'{r.scenario_id} / {r.repetition}',r.model_mode,e.evaluator_id,e.status,e.score,e.reason])+' |')
        if r.execution_error:lines.append(f'\nExecution error ({esc(r.scenario_id)}): {esc(r.execution_error)}\n')
    lines.extend(['','## Grouped metrics','', '```json',json.dumps(summary,indent=2),'```','',
        'Full build/configuration, trace references, observed state and redacted spans are in report.json. Missing costs are unknown, not zero.'])
    (directory/'report.md').write_text('\n'.join(lines))
    for file in directory.iterdir():file.chmod(0o600)
    return summary
