"""Map an existing protected baseline into DeepEval; never run a quality judge."""
import argparse
import hashlib
import json
from pathlib import Path

from .deepeval_bridge import (NoInferenceModel, StructuredGateMetric, expected_tools,
    to_conversation, to_tool_test, tool_metric, validate_human_labels)


def map_report(dataset_file, baseline_file, output_file, human_labels=None):
    dataset_path, baseline_path = Path(dataset_file), Path(baseline_file)
    data, report = json.loads(dataset_path.read_text()), json.loads(baseline_path.read_text())
    if hashlib.sha256(dataset_path.read_bytes()).hexdigest() != report['metadata']['dataset_sha256']:
        raise ValueError('Dataset hash does not match the recorded baseline')
    cases = {c['id']:c for c in data['cases']}
    ids = [r['case_id'] for r in report['results']]
    if human_labels:
        validate_human_labels(human_labels, ids, hashlib.sha256(baseline_path.read_bytes()).hexdigest())
    mapped = []
    for result in report['results']:
        case = cases[result['case_id']]
        entry = {'case_id':case['id'],'baseline_status':result['grading']['status'],
                 'quality_score':None,'quality_status':'not_calibrated',
                 'release_approved':False}
        if result['mode'] == 'component':
            entry['conversation_status'] = 'not_applicable_component_result'
        elif result['trace'].get('messages'):
            entry['conversation'] = to_conversation(case,result).model_dump(mode='json')
        if expected_tools(case):
            metric = tool_metric(model=NoInferenceModel())
            entry['tool_correctness'] = metric.measure(to_tool_test(case,result),_show_indicator=False)
        try:
            entry['structured_gate'] = StructuredGateMetric(result).measure(to_tool_test(case,result))
        except ValueError:
            entry['structured_gate'] = None
            entry['structured_status'] = 'no_applicable_structured_assertions'
        mapped.append(entry)
    output = {'framework':'deepeval','version':'4.3.6','source':str(baseline_path),
              'quality_judge_executed':False,'human_labels_complete':bool(human_labels),'results':mapped}
    path = Path(output_file)
    with path.open('x') as stream:
        stream.write(json.dumps(output,indent=2,ensure_ascii=False)+'\n')
    return output


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',default='evals/golden/v1/cases.json')
    parser.add_argument('--baseline',required=True)
    parser.add_argument('--output',required=True)
    parser.add_argument('--human-labels')
    args=parser.parse_args()
    result=map_report(args.dataset,args.baseline,args.output,args.human_labels)
    print(json.dumps({'mapped_cases':len(result['results']),'quality_judge_executed':False,'output':args.output}))
