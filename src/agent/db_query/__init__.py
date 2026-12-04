"""Document-scoped database and learning-record tools for the agent."""

from .tools import TOOL_DEFINITIONS, authorize_document, dispatch_tool

__all__ = ["TOOL_DEFINITIONS", "authorize_document", "dispatch_tool"]
