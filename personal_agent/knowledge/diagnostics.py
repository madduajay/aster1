"""Request-scoped, optional retrieval diagnostics. Never part of model context."""
from contextvars import ContextVar

collector=ContextVar('aster_retrieval_diagnostics',default=None)


def enabled():
    from ..eval_capture import evaluation_enabled
    return evaluation_enabled()


def record(section,value):
    sink=collector.get()
    if sink is not None:sink[section]=value
