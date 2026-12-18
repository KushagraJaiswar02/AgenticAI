"""Task-local enforcement of generation transport attempts."""
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Lock
import os


class CallCapReached(BaseException):
    """Stops provider retries and fallbacks before another HTTP request."""


@dataclass
class AttemptBudget:
    limit: int
    count: int = 0
    purposes: list[str] = field(default_factory=list)
    lock: Lock = field(default_factory=Lock)


active_budget = ContextVar('llm_attempt_budget', default=None)
active_transport = ContextVar('llm_attempt_transport', default=False)


def new_budget():
    try:
        limit = int(os.environ.get('JARVIS_MAX_LLM_ATTEMPTS_PER_TASK', '20'))
        if limit <= 0:
            raise ValueError('limit must be positive')
    except (ValueError, TypeError):
        limit = 20
    return AttemptBudget(limit)


def reserve():
    budget = active_budget.get()
    if budget is None:
        return
    with budget.lock:
        if budget.count >= budget.limit:
            raise CallCapReached()
        # Purpose is diagnostic only; enforcement must work if metrics fails.
        try:
            from app.metrics import purpose
            label = purpose.get()
        except Exception:
            label = 'other'
        budget.count += 1
        budget.purposes.append(label)


def request_hook(request):
    if active_transport.get():
        reserve()


def perform(operation, *, uses_hook):
    token = active_transport.set(True)
    try:
        if not uses_hook:
            reserve()
        return operation()
    finally:
        active_transport.reset(token)
