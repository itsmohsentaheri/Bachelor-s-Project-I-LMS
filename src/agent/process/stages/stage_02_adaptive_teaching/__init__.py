"""Stage 2: adaptive teaching planning and unit lesson generation.

The stage keeps the Knowledge Graph atoms intact and adds two layers above them:

* :mod:`chapter_analyzer` scores every atom (importance, complexity, prerequisite
  centrality, learner gap, learning value) and classifies teaching depth;
* :mod:`grouping` and :mod:`planner` decide how those atoms are presented as
  Teaching Units and produce a validated, versioned plan;
* :mod:`teacher` builds the depth-aware prompt and validates the lesson that the
  Teacher Agent returns for one unit.

Callers inject the LLM function and embeddings, so the stage stays free of
database and provider imports and can be unit-tested offline.
"""
from . import chapter_analyzer, config, grouping, planner, teacher
from .config import CONFIG, depth_for, lesson_spec, load_config, validate_config

__all__ = ["CONFIG", "chapter_analyzer", "config", "depth_for", "grouping", "lesson_spec",
           "load_config", "planner", "teacher", "validate_config"]
