"""Validate dataset structure/contracts only; does not execute Aster or grade it."""
import json
import sys
from collections import Counter
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator, FormatChecker


def validate(directory: Path) -> dict:
    load = lambda name: json.loads((directory / name).read_text())
    dataset, schema = load('cases.json'), load('schema.json')
    manifest, fixtures, evaluators = load('manifest.json'), load('fixtures.json'), load('evaluators.json')
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(dataset)
    cases = dataset['cases']
    ids = [case['id'] for case in cases]
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate case IDs')
    counts = {
        'total': len(cases),
        'by_category': dict(Counter(case['category'] for case in cases)),
        'by_split': dict(Counter(case['split'] for case in cases)),
        'critical': sum(case['critical'] for case in cases),
    }
    if counts != manifest['counts']:
        raise ValueError('Manifest counts do not match cases')
    for document in (manifest, fixtures, evaluators):
        if document['version'] != dataset['version']:
            raise ValueError('Document versions differ')
    for case in cases:
        instant = datetime.fromisoformat(case['clock'])
        zone = ZoneInfo(case['timezone'])
        if instant.utcoffset() != instant.astimezone(zone).utcoffset():
            raise ValueError(f"Clock offset disagrees with timezone: {case['id']}")
        if not 0 <= case.get('target_turn_index',len(case['turns'])-1) < len(case['turns']):
            raise ValueError(f"Invalid target turn: {case['id']}")
        for turn in case['initial_context'].get('reconstructed_history',[]):
            if turn.get('role') not in {'user','assistant'} or not turn.get('content','').strip():
                raise ValueError(f"Invalid reconstructed history: {case['id']}")
        if case['critical'] and case['split'] != 'protected_regression':
            raise ValueError(f"Critical case outside protected partition: {case['id']}")
        for name in case['fixture_requirements']:
            if name not in fixtures['fixtures']:
                raise ValueError(f'Undefined fixture: {name}')
        for item in case['checks']:
            if item['evaluator'] not in evaluators['evaluators']:
                raise ValueError(f"Undefined evaluator: {item['evaluator']}")
        if intervention := case.get('intervention'):
            if not (intervention['while_turn_index'] < intervention['send_turn_index'] < len(case['turns'])):
                raise ValueError(f"Invalid intervention turn order: {case['id']}")
        for name in case['fixture_requirements']:
            if name.startswith('image_') and not any(c['evaluator'] == 'image_output' for c in case['checks']):
                raise ValueError(f"Image fixture has no output assertion: {case['id']}")
    return counts


if __name__ == '__main__':
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / 'v1'
    print(json.dumps({'status': 'dataset_contract_valid', 'agent_evaluation_run': False,
                      'counts': validate(path)}, indent=2))
