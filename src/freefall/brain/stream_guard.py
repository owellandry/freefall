"""Compatibility exports; the planner and structured decider share one guard."""

from ..providers.stream_guard import MAX_PENDING, StreamGuard

__all__ = ["MAX_PENDING", "StreamGuard"]
