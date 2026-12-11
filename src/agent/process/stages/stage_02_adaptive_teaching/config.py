"""Central configuration for adaptive teaching.

Every scoring weight, threshold, grouping limit, duration range, and prompt
budget lives in this module so no other module hardcodes these numbers.
``load_config`` merges optional overrides and the environment toggle;
``validate_config`` enforces the invariants the planner relies on and runs at
import time, so a malformed configuration fails at startup instead of midway
through a course.

Adaptive teaching can be disabled with ``ADAPTIVE_TEACHING_ENABLED=0`` (also
``false``/``off``/``no``). Disabled mode falls back to the original
one-atom-at-a-time teaching path and never writes teaching plans.
"""
from __future__ import annotations

import copy
import os
from typing import Any, Mapping

DEPTHS = ("brief", "standard", "deep")
WEIGHT_KEYS = (
    "importance",
    "complexity",
    "prerequisite_centrality",
    "learner_gap",
    "learning_value",
)

ADAPTIVE_TEACHING: dict[str, Any] = {
    "enabled": True,
    "schema_version": 1,
    "weights": {
        "importance": 0.25,
        "complexity": 0.20,
        "prerequisite_centrality": 0.20,
        "learner_gap": 0.20,
        "learning_value": 0.15,
    },
    "chapter_weights": {
        "mean_priority": 0.70,
        "max_priority": 0.30,
    },
    "unit_weights": {
        "max_score": 0.60,
        "weighted_mean": 0.40,
    },
    "depth_thresholds": {
        "brief": 0.35,
        "standard": 0.65,
    },
    "durations": {
        "brief": [3, 5],
        "standard": [6, 10],
        "deep": [12, 20],
    },
    "grouping": {
        "enabled": True,
        "max_atoms_per_unit": 3,
        "max_duration_minutes": 20,
        "similarity_threshold": 0.72,
        "max_priority_difference": 0.35,
        "extra_atom_minutes": 2,
        "allow_llm_proposal": True,
    },
    "assessment": {
        "atom_pass_threshold": 80,
        "atom_test_size": 3,
        "chapter_quiz_size": 5,
        "expansion_threshold": 80,
        "max_expansions_per_atom": 2,
    },
    "analysis": {
        "max_source_chars_per_atom": 1500,
        "high_importance_threshold": 0.70,
        "pagerank_damping": 0.85,
        "pagerank_iterations": 40,
        "prior_advanced": 0.75,
        "prior_intermediate": 0.50,
        "prior_beginner": 0.20,
        "neutral_mastery": 0.50,
    },
    "lesson": {
        "max_tokens": {"brief": 1800, "standard": 3200, "deep": 5200},
        "max_source_chars": 24000,
        "max_text_chars": 4000,
        "content_structure": {
            "brief": [
                "Concept definition",
                "Short explanation",
                "One simple example",
                "Key takeaway",
            ],
            "standard": [
                "Introduction and motivation",
                "Clear conceptual explanation",
                "Step-by-step explanation where needed",
                "One or two examples",
                "Relationship to related concepts",
                "Summary",
            ],
            "deep": [
                "Motivation: why this concept matters",
                "Detailed definition",
                "Full conceptual explanation",
                "Mechanism and internal logic",
                "Mathematical derivation or formulas when relevant",
                "Worked examples",
                "Practical applications",
                "Common mistakes and misconceptions",
                "Connection to prerequisite and subsequent concepts",
                "Summary and key takeaways",
            ],
        },
    },
    "expansion": {
        "max_tokens": 3200,
    },
    "storage": {
        "max_plan_units": 60,
    },
}


def _merge(base: dict, overrides: Mapping) -> dict:
    for key, value in overrides.items():
        if isinstance(value, Mapping) and isinstance(base.get(key), Mapping):
            _merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base


def _truthy(value: Any) -> bool:
    return str(value).strip().lower() not in {"0", "false", "off", "no", ""}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def load_config(overrides: Mapping | None = None, env: Mapping | None = None) -> dict:
    """Return a validated configuration, optionally merged with overrides/env."""
    config = copy.deepcopy(ADAPTIVE_TEACHING)
    if overrides:
        _merge(config, overrides)
    environment = os.environ if env is None else env
    enabled = environment.get("ADAPTIVE_TEACHING_ENABLED")
    if enabled is not None:
        config["enabled"] = _truthy(enabled)
    return validate_config(config)


def _weights_sum(section: Mapping, keys: tuple[str, ...], name: str) -> None:
    missing = [key for key in keys if key not in section]
    if missing:
        raise ValueError(f"ADAPTIVE_TEACHING[{name}] is missing: {', '.join(missing)}")
    for key in keys:
        value = section[key]
        if not _is_number(value) or not 0 <= float(value) <= 1:
            raise ValueError(f"ADAPTIVE_TEACHING[{name}][{key}] must be a number between 0 and 1.")
    total = sum(float(section[key]) for key in keys)
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"ADAPTIVE_TEACHING[{name}] weights must sum to 1 (got {total:.4f}).")


def _positive(section: Mapping, key: str, name: str, *, minimum: float = 0) -> None:
    value = section.get(key)
    if not _is_number(value) or float(value) < minimum:
        raise ValueError(f"ADAPTIVE_TEACHING[{name}][{key}] must be a number >= {minimum}.")


def validate_config(config: Mapping) -> dict:
    """Raise ``ValueError`` for a configuration the planner cannot trust."""
    cfg = dict(config)
    if not isinstance(cfg.get("enabled"), bool):
        raise ValueError("ADAPTIVE_TEACHING[enabled] must be a boolean.")

    _weights_sum(cfg.get("weights") or {}, WEIGHT_KEYS, "weights")
    _weights_sum(cfg.get("chapter_weights") or {}, ("mean_priority", "max_priority"), "chapter_weights")
    _weights_sum(cfg.get("unit_weights") or {}, ("max_score", "weighted_mean"), "unit_weights")

    thresholds = cfg.get("depth_thresholds") or {}
    brief = thresholds.get("brief")
    standard = thresholds.get("standard")
    if not (_is_number(brief) and _is_number(standard)):
        raise ValueError("ADAPTIVE_TEACHING[depth_thresholds] must define numeric brief and standard.")
    if not 0 < float(brief) < float(standard) < 1:
        raise ValueError("ADAPTIVE_TEACHING[depth_thresholds] must satisfy 0 < brief < standard < 1.")

    durations = cfg.get("durations") or {}
    for depth in DEPTHS:
        window = durations.get(depth)
        if (not isinstance(window, (list, tuple)) or len(window) != 2
                or not all(_is_number(value) for value in window)):
            raise ValueError(f"ADAPTIVE_TEACHING[durations][{depth}] must be [min, max].")
        low, high = float(window[0]), float(window[1])
        if not 0 < low <= high:
            raise ValueError(f"ADAPTIVE_TEACHING[durations][{depth}] must satisfy 0 < min <= max.")

    grouping = cfg.get("grouping") or {}
    if not isinstance(grouping.get("enabled"), bool):
        raise ValueError("ADAPTIVE_TEACHING[grouping][enabled] must be a boolean.")
    _positive(grouping, "max_atoms_per_unit", "grouping", minimum=1)
    if int(grouping["max_atoms_per_unit"]) != grouping["max_atoms_per_unit"]:
        raise ValueError("ADAPTIVE_TEACHING[grouping][max_atoms_per_unit] must be a whole number.")
    _positive(grouping, "max_duration_minutes", "grouping", minimum=3)
    for key in ("similarity_threshold", "max_priority_difference"):
        value = grouping.get(key)
        if not _is_number(value) or not 0 < float(value) <= 1:
            raise ValueError(f"ADAPTIVE_TEACHING[grouping][{key}] must be a number in (0, 1].")
    _positive(grouping, "extra_atom_minutes", "grouping", minimum=0)

    assessment = cfg.get("assessment") or {}
    for key, low, high in (("atom_pass_threshold", 1, 100), ("atom_test_size", 1, 10),
                           ("chapter_quiz_size", 1, 10), ("expansion_threshold", 1, 100),
                           ("max_expansions_per_atom", 1, 5)):
        value = assessment.get(key)
        if not _is_number(value) or not low <= float(value) <= high:
            raise ValueError(f"ADAPTIVE_TEACHING[assessment][{key}] must be between {low} and {high}.")
        if int(value) != value:
            raise ValueError(f"ADAPTIVE_TEACHING[assessment][{key}] must be a whole number.")

    analysis = cfg.get("analysis") or {}
    _positive(analysis, "max_source_chars_per_atom", "analysis", minimum=100)
    damping = analysis.get("pagerank_damping")
    if not _is_number(damping) or not 0 < float(damping) < 1:
        raise ValueError("ADAPTIVE_TEACHING[analysis][pagerank_damping] must be in (0, 1).")
    iterations = analysis.get("pagerank_iterations")
    if not _is_number(iterations) or not 1 <= int(iterations) <= 500:
        raise ValueError("ADAPTIVE_TEACHING[analysis][pagerank_iterations] must be between 1 and 500.")
    high = analysis.get("high_importance_threshold")
    if not _is_number(high) or not 0 < float(high) <= 1:
        raise ValueError("ADAPTIVE_TEACHING[analysis][high_importance_threshold] must be in (0, 1].")
    for key in ("prior_advanced", "prior_intermediate", "prior_beginner", "neutral_mastery"):
        value = analysis.get(key)
        if not _is_number(value) or not 0 <= float(value) <= 1:
            raise ValueError(f"ADAPTIVE_TEACHING[analysis][{key}] must be between 0 and 1.")

    lesson = cfg.get("lesson") or {}
    tokens = lesson.get("max_tokens") or {}
    for depth in DEPTHS:
        value = tokens.get(depth)
        if not _is_number(value) or int(value) < 256:
            raise ValueError(f"ADAPTIVE_TEACHING[lesson][max_tokens][{depth}] must be >= 256.")
    _positive(lesson, "max_source_chars", "lesson", minimum=1000)
    _positive(lesson, "max_text_chars", "lesson", minimum=200)
    structure = lesson.get("content_structure") or {}
    for depth in DEPTHS:
        items = structure.get(depth)
        if not isinstance(items, list) or not items or not all(isinstance(item, str) and item.strip() for item in items):
            raise ValueError(f"ADAPTIVE_TEACHING[lesson][content_structure][{depth}] must be a non-empty list of strings.")

    _positive(cfg.get("expansion") or {}, "max_tokens", "expansion", minimum=256)
    _positive(cfg.get("storage") or {}, "max_plan_units", "storage", minimum=1)
    return cfg


CONFIG: dict = load_config()


def depth_for(score: float, config: Mapping | None = None) -> str:
    """Classify a normalized priority score as ``brief``, ``standard`` or ``deep``."""
    cfg = config or CONFIG
    thresholds = cfg["depth_thresholds"]
    value = float(score)
    if value < float(thresholds["brief"]):
        return "brief"
    if value < float(thresholds["standard"]):
        return "standard"
    return "deep"


def lesson_spec(depth: str, config: Mapping | None = None) -> list[str]:
    """Ordered content structure the Teacher Agent should cover for ``depth``."""
    cfg = config or CONFIG
    return list(cfg["lesson"]["content_structure"].get(depth) or cfg["lesson"]["content_structure"]["standard"])
