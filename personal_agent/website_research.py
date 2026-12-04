"""Trusted research skill shared by the planner and browser worker instructions."""
from .skill_runtime import load_skill


def skill_instructions():
    return load_skill('website-research')


def needs_continuation(result,attempt):
    followup=result.get('browser_followup') or {}
    return (result.get('status')=='unverified'
            and result.get('research_continuation_allowed',True)
            and bool(followup.get('links') or followup.get('missing_information'))
            and attempt<2)
