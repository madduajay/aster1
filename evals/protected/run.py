"""Usage: python -m evals.protected.run --live [--case CASE_ID]."""
import argparse
import asyncio
import hashlib
import html
import json
import os
import subprocess
import tempfile
from importlib.metadata import PackageNotFoundError, version
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .adapter import preview_case, run_case
from .checks import grade


def write_reports(root, results, metadata):
    document = {'metadata': metadata, 'summary': dict(Counter(r['grading']['status'] for r in results)), 'results': results}
    (root / 'baseline.json').write_text(json.dumps(document, indent=2, ensure_ascii=False, default=str)+'\n')
    labels = {'labeling_status': 'pending_human_review',
              'baseline_sha256':hashlib.sha256((root/'baseline.json').read_bytes()).hexdigest(), 'labels': [
        {'case_id': r['case_id'], 'label': None, 'reason': '', 'reviewer': '',
         'reviewer_type': 'human', 'agent_suggestion': r['grading']['status'],
         'result_file': 'baseline.json'} for r in results]}
    (root / 'human-labels.json').write_text(json.dumps(labels, indent=2)+'\n')
    content = ['<!doctype html><meta charset="utf-8"><title>Aster protected baseline</title>',
        '<style>body{font:16px system-ui;max-width:1100px;margin:40px auto;padding:0 20px;color:#172b4d}pre{white-space:pre-wrap;background:#f2f5fa;padding:16px}section{border-top:1px solid #ccd;padding:20px 0} .fail{color:#a21}small{color:#567}</style>',
        '<h1>Aster protected baseline</h1><p>Machine checks are not human labels. Component coverage is explicitly distinguished from real-model runs. Failures are retained.</p>',
        '<pre>'+html.escape(json.dumps(metadata, indent=2))+'</pre>']
    for r in results:
        content += ['<section><h2>'+html.escape(r['case_id'])+'</h2>',
                    '<p class="fail">'+html.escape(r['grading']['status'])+'</p>',
                    '<small>Mode: '+html.escape(r['mode'])+'</small>',
                    '<h3>Conversation</h3><pre>'+html.escape(json.dumps(r['trace'].get('messages', r['trace']), indent=2, ensure_ascii=False))+'</pre>',
                    '<h3>Checks</h3><pre>'+html.escape(json.dumps(r['grading'], indent=2))+'</pre>',
                    '<details><summary>Tool and state evidence</summary><pre>'+html.escape(json.dumps(r['trace'], indent=2, ensure_ascii=False, default=str))+'</pre></details></section>']
    (root / 'review.html').write_text('\n'.join(content))
    return document


async def main(args):
    from personal_agent import config
    dataset_path = Path(args.dataset)
    dataset = json.loads(dataset_path.read_text())
    cases = [c for c in dataset['cases'] if c['critical'] and (not args.case or c['id'] in args.case)]
    if not cases:
        raise SystemExit('No protected cases selected')
    supported = {c['id'] for c in json.loads(Path('evals/golden/v1/cases.json').read_text())['cases'] if c['critical']}
    unsupported = {c['id'] for c in cases} - supported
    if unsupported:
        raise SystemExit('Unsupported protected case IDs: ' + ', '.join(sorted(unsupported)))
    if not args.live and any(c['id'] != 'browser.chat_preview_isolation' for c in cases):
        raise SystemExit('Use --live to authorize bounded paid model calls, or select browser.chat_preview_isolation for a component-only run.')
    key = config.keychain_key() if args.live else ''
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    root = Path(args.output or '.runtime/evals/protected-' + stamp).resolve()
    root.mkdir(parents=True, exist_ok=False)
    os.chmod(root, 0o700)
    metadata = {'started_at': stamp, 'dataset_version': dataset['version'],
                'dataset_sha256': hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
                'git_commit': subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
                'working_tree_dirty': bool(subprocess.check_output(['git','status','--porcelain'],text=True).strip()),
                'model': args.model if args.live else None, 'max_retries': 0,
                'candidate_changes': False, 'selected_cases': len(cases),
                'not_a_release_gate': 'Manual labels pending; no calibrated quality judge.'}
    metadata['source_sha256'] = {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in
        [Path('evals/protected')/n for n in ('adapter.py','fixtures.py','checks.py','run.py')]
        + [Path('personal_agent/agent.py'),Path('personal_agent/service.py'),Path('availability/gateway.py')]}
    metadata['dependencies'] = {}
    for package in ('deepagents','langgraph','langchain-openai','openai','pytest','jsonschema'):
        try: metadata['dependencies'][package] = version(package)
        except PackageNotFoundError: metadata['dependencies'][package] = None
    results = []
    for case in cases:
        print('Running '+case['id'], flush=True)
        with tempfile.TemporaryDirectory(prefix='aster-eval-') as tmp:
            try:
                if case['id'] == 'browser.chat_preview_isolation':
                    result = await preview_case(case, Path(tmp))
                else:
                    result = await run_case(case, Path(tmp), key, args.model)
            except Exception as exc:
                result = {'case_id':case['id'],'mode':'agent_fixture','trace':{},'execution_error':type(exc).__name__}
            result['grading'] = grade(case, result)
            results.append(result)
        write_reports(root, results, metadata)
        print(result['grading']['status'], flush=True)
    metadata['finished_at'] = datetime.now(timezone.utc).isoformat()
    report = write_reports(root, results, metadata)
    print(json.dumps({'output':str(root),'summary':report['summary']}, indent=2))
    return 2 if any(r['grading']['status']=='execution_error' for r in results) else 1 if any(r['grading']['status']=='fail' for r in results) else 3


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--case', action='append')
    parser.add_argument('--dataset', default='evals/golden/v1/cases.json')
    parser.add_argument('--output')
    parser.add_argument('--model', default='gpt-5.4-mini')
    raise SystemExit(asyncio.run(main(parser.parse_args())))
