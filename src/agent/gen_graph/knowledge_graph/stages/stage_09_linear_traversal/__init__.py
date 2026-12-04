"""Traversal strategies for a generated course graph.

Two ways to move through the same nodes:

- ``linear`` follows the book's table of contents: chapters and topics in
  document order, exactly as a reader would work through the textbook.
- The prerequisite graph (``PREREQUISITE_OF`` in Neo4j) answers request-driven
  questions such as "what should I learn before this topic?".

Only the linear strategy lives here; the prerequisite graph is read directly
from Neo4j by the tutor runtime.

Exports are lazy so ``python -m knowledge_graph.stages.stage_09_linear_traversal.linear``
does not import the submodule twice.
"""

__all__ = [
    "ReadingStep",
    "build_reading_path",
    "load_atoms",
    "load_tree",
    "run",
    "steps_from_atoms",
    "steps_from_tree",
]


def __getattr__(name):
    if name in __all__:
        from knowledge_graph.stages.stage_09_linear_traversal import linear

        return getattr(linear, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
