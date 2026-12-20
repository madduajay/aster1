"""Public DeepAgents harness profile configuration for supported providers."""
from deepagents import GeneralPurposeSubagentProfile,HarnessProfile,register_harness_profile
from langchain_openai import ChatOpenAI


def no_general_agent(model=None,*,provider=None):
    # Production uses OpenAI. Explicit provider configuration avoids private
    # framework introspection; custom integrations can pass their registry key.
    provider=provider or ('openai' if model is None or isinstance(model,ChatOpenAI) else
        type(model).__name__.removeprefix('Chat').removesuffix('Chat').lower())
    profile=HarnessProfile(general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False))
    register_harness_profile(provider,profile)
    identifier=getattr(model,'model_name',None) or getattr(model,'model',None)
    if isinstance(identifier,str):register_harness_profile(provider+':'+identifier,profile)
