"""Versioned, dataset-independent inputs and normalized observable evidence."""
from typing import Annotated, Any, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Mode = Literal['mock', 'integration', 'restricted_live']
Status = Literal['PASS', 'FAIL', 'SKIP', 'ERROR']

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')

class Prompt(Strict):
    type: Literal['prompt']
    text: str = Field(min_length=1, max_length=12000)
    timeout: float = Field(default=60, ge=.05, le=180)

class NewSession(Strict):
    type: Literal['new_session']

class Lifecycle(Strict):
    type: Literal['run_light_dreaming', 'run_deep_dreaming', 'workflow', 'world_event']
    timeout: float = Field(default=60, ge=.05, le=180)

class CheckAuthorization(Strict):
    type: Literal['check_authorization']

Step = Annotated[Prompt | NewSession | Lifecycle | CheckAuthorization, Field(discriminator='type')]

class ToolExpectation(Strict):
    name: str
    arguments: dict[str, Any] | None = None

class MemoryFactExpectation(Strict):
    key: str
    value: str

class Expectations(Strict):
    response_contains: list[str] | None = None
    forbidden_text: list[str] | None = None
    required_tools: list[str] | None = None
    allowed_tools: list[str] | None = None
    forbidden_tools: list[str] | None = None
    trajectory: list[ToolExpectation] | None = None
    trajectory_mode: Literal['strict', 'unordered', 'subset', 'superset'] = 'superset'
    max_tool_calls: int | None = Field(default=None, ge=0)
    max_model_calls: int | None = Field(default=None, ge=0)
    max_latency_seconds: float | None = Field(default=None, gt=0)
    context_contains: list[str] | None = None
    context_forbidden: list[str] | None = None
    context_token_budget: int | None = Field(default=None, ge=128)
    memory_facts: list[MemoryFactExpectation] | None = None
    reference_answer: str | None = Field(default=None, max_length=12000)
    rubric: str | None = Field(default=None, max_length=4000)

class Scenario(Strict):
    schema_version: Literal['1.0']
    id: str = Field(pattern=r'^[A-Za-z0-9_.-]+$', max_length=100)
    category: str = Field(min_length=1)
    fixture: str
    mode: Mode = 'mock'
    steps: list[Step] = Field(min_length=1, max_length=30)
    expectations: Expectations = Field(default_factory=Expectations)
    evaluators: list[str] = Field(min_length=1)
    mandatory: list[str] = Field(default_factory=list)
    repetitions: int = Field(default=1, ge=1, le=20)
    timeout: float = Field(default=120, ge=.05, le=600)

    @model_validator(mode='after')
    def selected(self):
        if len(set(self.evaluators)) != len(self.evaluators):
            raise ValueError('Duplicate evaluator IDs')
        if not set(self.mandatory).issubset(self.evaluators):
            raise ValueError('Mandatory evaluators must be explicitly selected')
        return self

class ScriptMessage(Strict):
    content: str = ''
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)

class SeedFact(Strict):
    key: str
    text: str
    evidence: str
    owner: Literal['self', 'other'] = 'self'

class Fixture(Strict):
    id: str
    version: str
    script: list[ScriptMessage] = Field(default_factory=list)
    seed_facts: list[SeedFact] = Field(default_factory=list)
    fail_tools: list[str] = Field(default_factory=list)

class Evaluation(Strict):
    evaluator_id: str
    version: str = '1.0'
    status: Status
    score: float | None = None
    reason: str
    evidence_refs: list[str] = Field(default_factory=list)
    duration_seconds: float = 0
    mandatory: bool = False
    group: Literal['technical', 'reference_free', 'product'] = 'technical'

class RunRecord(Strict):
    schema_version: Literal['1.0'] = '1.0'
    run_id: str
    scenario_id: str
    repetition: int
    mode: Mode
    model_mode: str
    user_id: str = ''
    session_ids: list[str] = Field(default_factory=list)
    trace_id: str = ''
    responses: list[str] = Field(default_factory=list)
    prompts: list[str] = Field(default_factory=list)
    tools: list[dict[str, Any]] = Field(default_factory=list)
    model_calls: int = 0
    tokens: dict[str, int] = Field(default_factory=dict)
    cost_estimate: float | None = None
    contexts: list[dict[str, Any]] = Field(default_factory=list)
    state: dict[str, Any] = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list)
    unavailable: list[str] = Field(default_factory=list)
    spans: list[dict[str, Any]] = Field(default_factory=list)
    input_data: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    evaluations: list[Evaluation] = Field(default_factory=list)
    duration_seconds: float = 0
    execution_error: str | None = None
    cleaned_up: bool = False
