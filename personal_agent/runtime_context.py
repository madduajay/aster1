"""Invocation dependencies injected by the native LangGraph runtime.

Conversation evidence is persisted in graph state. Policy is invocation-local
scratch data derived from the current request and existing guarded services.
"""
from dataclasses import dataclass,field
from typing import Any

@dataclass(frozen=True)
class RunContext:
    user_id:str
    run_id:str
    data:dict
    max_calls:int=24
    max_searches:int=3
    policy:Any=field(default=None,repr=False)
