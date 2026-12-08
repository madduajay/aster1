"""Independent CLI. No production server or evaluation endpoint is installed."""
import argparse
import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4
from .evaluators.registry import default_registry
from .runner.loader import load_dataset,load_fixtures
from .runner.run import Runner
from .adapters.tracing import sanitize
from .runner.reports import write_reports,compare_baseline

os.environ.setdefault('DEEPEVAL_TELEMETRY_OPT_OUT','YES')
os.environ.setdefault('CONFIDENT_TRACE_ENABLED','false')
os.environ.setdefault('LANGSMITH_TRACING','false')

APP=Path(__file__).resolve().parents[1]

async def execute(args):
    if args.output and args.output.exists():raise ValueError('Output directory already exists; choose a fresh directory')
    key=None
    if args.model=='live' or args.judge:
        key=os.environ.get('ASTER_EVAL_OPENAI_API_KEY')
        if not key and args.keychain:
            from personal_agent.config import keychain_key
            key=keychain_key()
        if not key:raise ValueError('Set ASTER_EVAL_OPENAI_API_KEY or explicitly use --keychain for real-model/judge execution')
    judge=None
    if args.judge:
        from .evaluators.semantic import openai_judge
        judge=openai_judge(key,args.judge)
    registry=default_registry(judge)
    fixtures=load_fixtures(args.fixtures)
    scenarios=load_dataset(args.dataset,fixtures,registry)
    if args.scenario:
        scenarios=[s for s in scenarios if s.id==args.scenario]
        if not scenarios:raise ValueError('Unknown scenario: '+args.scenario)
    if args.mode:scenarios=[s.model_copy(update={'mode':args.mode}) for s in scenarios]
    runner=Runner(registry,args.model,key,args.model_name)
    records=await runner.run(scenarios,fixtures,args.repeat)
    regressions=compare_baseline(records,args.baseline) if args.baseline else []
    output=args.output or APP/'reports'/uuid4().hex
    summary=write_reports(output,records,regressions)
    print(json.dumps({'output':str(Path(output).resolve()),'summary':summary},indent=2))
    return summary['exit_code']


def main(argv=None):
    parser=argparse.ArgumentParser(prog='aster-eval')
    sub=parser.add_subparsers(dest='command',required=True)
    run=sub.add_parser('run')
    run.add_argument('--dataset',type=Path,default=APP/'datasets/engineering')
    run.add_argument('--fixtures',type=Path,default=APP/'fixtures/engineering.json')
    run.add_argument('--scenario')
    run.add_argument('--mode',choices=['mock','integration','restricted_live'])
    run.add_argument('--model',choices=['scripted','live'],default='scripted')
    run.add_argument('--model-name')
    run.add_argument('--judge',metavar='MODEL',help='Enable experimental, uncalibrated DeepEval judge')
    run.add_argument('--keychain',action='store_true',help='Explicitly use Aster Keychain inference credential')
    run.add_argument('--repeat',type=int,choices=range(1,21))
    run.add_argument('--output',type=Path)
    run.add_argument('--baseline',type=Path)
    args=parser.parse_args(argv)
    try:code=asyncio.run(execute(args))
    except (ValueError,OSError) as exc:
        print(json.dumps({'error':sanitize(str(exc)),'exit_code':2}));code=2
    raise SystemExit(code)
