import hashlib
import json
from pathlib import Path
import yaml
from pydantic import ValidationError
from ..schemas.models import Scenario, Fixture


def read(path):
    if path.stat().st_size > 2_000_000:
        raise ValueError(f'{path}: dataset file exceeds 2 MB')
    return yaml.safe_load(path.read_text()) if path.suffix in {'.yaml', '.yml'} else json.loads(path.read_text())


def load_fixtures(path):
    value=read(Path(path))
    try:fixtures=[Fixture.model_validate(x) for x in value['fixtures']]
    except ValidationError as exc:
        raise ValueError('Invalid fixture: '+json.dumps(exc.errors(include_input=False,include_context=False,include_url=False))) from None
    if len({x.id for x in fixtures}) != len(fixtures):
        raise ValueError('Duplicate fixture IDs')
    return {x.id:x for x in fixtures}


def load_dataset(path, fixtures, registry):
    path=Path(path)
    files=sorted(p for p in path.iterdir() if p.suffix in {'.json','.yaml','.yml'}) if path.is_dir() else [path]
    scenarios=[]
    for file in files:
        try:
            doc=read(file)
            rows=doc['scenarios'] if isinstance(doc,dict) and 'scenarios' in doc else [doc]
            scenarios.extend(Scenario.model_validate(row) for row in rows)
        except ValidationError as exc:
            raise ValueError(f'{file}: '+json.dumps(exc.errors(include_input=False,include_context=False,include_url=False))) from None
        except yaml.YAMLError:
            raise ValueError(f'{file}: malformed YAML (source content omitted)') from None
        except Exception as exc:
            raise ValueError(f'{file}: {exc}') from exc
    if not scenarios:raise ValueError('Dataset has no scenarios')
    if len({s.id for s in scenarios}) != len(scenarios):raise ValueError('Duplicate scenario IDs')
    for scenario in scenarios:
        if scenario.fixture not in fixtures:raise ValueError(f'{scenario.id}: unknown fixture {scenario.fixture}')
        registry.validate(scenario)
    return scenarios


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
