"""Execution completion and structured business outcomes are separate evidence."""
import json

FAILED = {'error', 'failed', 'blocked', 'rejected', 'needs_input', 'needs_checks',
          'needs_revision', 'needs_clarification', 'needs_plan', 'needs_research',
          'requires_correction', 'planning_gap', 'recovery_stopped', 'cancelled'}


def business_failures(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    if isinstance(value, dict):
        status = value.get('status')
        found = [status] if isinstance(status, str) and status in FAILED else []
        for child in value.values():
            if isinstance(child, (dict, list)):
                found.extend(business_failures(child))
        return found
    if isinstance(value, list):
        return [status for child in value for status in business_failures(child)]
    return []


def tool_failures(tool):
    return ([tool.get('status', 'missing_status')] if tool.get('status') != 'completed' else []) + business_failures(tool.get('result'))
