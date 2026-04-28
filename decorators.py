from functools import wraps
from typing import Optional
from .core import TokenTracker


def track_tokens(task_id: Optional[str] = None, agent_id: Optional[str] = None):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            tracker = TokenTracker()
            if task_id:
                tracker.set_context(task_id=task_id)
            if agent_id:
                tracker.set_context(agent_id=agent_id)
            return func(*args, **kwargs)

        return wrapper

    return decorator


def set_context(task_id: Optional[str] = None, agent_id: Optional[str] = None):
    tracker = TokenTracker()
    tracker.set_context(task_id=task_id, agent_id=agent_id)
