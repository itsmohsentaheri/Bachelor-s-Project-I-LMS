"""Chapter analysis for adaptive teaching.

Turns a chapter's atoms, its prerequisite edges, and the learner's evidence into
normalized metrics:

* ``importance`` -- how central the concept is to the course;
* ``complexity`` -- how hard the concept is to understand;
* ``prerequisite_centrality`` -- PageRank over the *real* prerequisite graph;
* ``learner_gap`` -- ``1 - mastery`` from observed evidence, never an invented one;
* ``learning_value`` -- the educational payoff, boosted by the learner's goals.

The module is free of database and model imports: callers pass plain data and an
optional ``llm_estimates`` mapping, which is validated and normalized here so an
LLM can suggest values but never decide the plan. Everything is deterministic
without that mapping.
"""
from __future__ import annotations

import math
import re
from typing import Any, Iterable, Mapping

from . import config as adaptive_config

_NUMBER = (int, float)


# ----------------------------- helpers -----------------------------

def clamp(value: Any, low: float = 0.0, high: float = 1.0) -> float:
    """Clamp a numeric value into ``[low, high]``; non-numbers clamp to ``low``."""
    if isinstance(value, bool) or not isinstance(value, _NUMBER) or not math.isfinite(float(value)):
        return float(low)
    return min(float(high), max(float(low), float(value)))


def normalize(values: Mapping[str, float]) -> dict[str, float]:
    """Min-max normalize values into ``[0, 1]``; an even spread becomes 0.5."""
    if not values:
        return {}
    numbers = {key: float(value) for key, value in values.items()}
    low = min(numbers.values())
    high = max(numbers.values())
    if high - low < 1e-12:
        return {key: 0.5 for key in numbers}
    return {key: (value - low) / (high - low) for key, value in numbers.items()}


def _title_index(atoms: Iterable[Mapping]) -> dict[str, str]:
    index: dict[str, str] = {}
    for atom in atoms:
        title = str(atom.get("title") or "").strip()
        node_id = atom.get("node_id")
        if title and node_id and title not in index:
            index[title] = node_id
    return index


def dependency_edges(edges: Iterable[Mapping], atoms: Iterable[Mapping]) -> list[tuple[str, str]]:
    """Resolve prerequisite edges to ``(prerequisite_id, dependent_id)`` pairs.

    Published graphs return ids; older callers and tests only carry titles, so
    both shapes are accepted. Unknown endpoints are dropped: the analyser never
    invents a relationship.
    """
    atoms = list(atoms)
    titles = _title_index(atoms)
    known = {atom.get("node_id") for atom in atoms}
    resolved: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for edge in edges or ():
        if not isinstance(edge, Mapping):
            continue
        prereq = edge.get("prerequisite_id") or titles.get(str(edge.get("prerequisite") or "").strip())
        dependent = edge.get("dependent_id") or titles.get(str(edge.get("topic") or "").strip())
        if not prereq or not dependent or prereq == dependent:
            continue
        if prereq not in known or dependent not in known:
            continue
        pair = (str(prereq), str(dependent))
        if pair not in seen:
            seen.add(pair)
            resolved.append(pair)
    return resolved


def page_rank(edges: Iterable[tuple[str, str]], atom_ids: Iterable[str],
              damping: float = 0.85, iterations: int = 40) -> dict[str, float]:
    """PageRank where flow runs from a dependent to its prerequisites.

    A prerequisite many concepts depend on therefore earns a high rank. The
    iteration is damped, so cycles converge instead of looping forever.
    """
    nodes = list(dict.fromkeys(str(node) for node in atom_ids))
    if not nodes:
        return {}
    known = set(nodes)
    incoming: dict[str, list[str]] = {node: [] for node in nodes}
    outdegree: dict[str, int] = {node: 0 for node in nodes}
    for prereq, dependent in edges:
        if prereq == dependent or prereq not in known or dependent not in known:
            continue
        incoming[prereq].append(dependent)
        outdegree[dependent] += 1

    damping = clamp(damping, 0.01, 0.99)
    rank = {node: 1.0 / len(nodes) for node in nodes}
    for _ in range(max(1, int(iterations))):
        dangling = sum(rank[node] for node in nodes if not outdegree[node])
        base = (1.0 - damping) / len(nodes) + damping * dangling / len(nodes)
        updated = {
            node: base + damping * sum(rank[source] / outdegree[source] for source in incoming[node])
            for node in nodes
        }
        delta = sum(abs(updated[node] - rank[node]) for node in nodes)
        rank = updated
        if delta < 1e-10:
            break
    return rank


def _difficulty_norm(atom: Mapping) -> float:
    value = atom.get("difficulty_weight")
    if isinstance(value, bool) or not isinstance(value, _NUMBER):
        return 0.5
    return clamp((float(value) - 1.0) / 4.0)


def _time_norm(atom: Mapping) -> float:
    value = atom.get("estimated_time_min")
    if isinstance(value, bool) or not isinstance(value, _NUMBER):
        return 0.5
    return clamp(float(value) / 10.0)


def _misconception_norm(atom: Mapping) -> float:
    value = atom.get("misconceptions")
    if isinstance(value, str):
        try:
            import json

            value = json.loads(value)
        except (ValueError, TypeError):
            value = []
    if isinstance(value, (list, tuple)):
        return clamp(len(value) / 4.0)
    return 0.0


def _tokens(text: Any) -> set[str]:
    from knowledge_graph.text import normalize_text
    return {word for word in re.findall(r"[^\W_]+", normalize_text(str(text or ""))) if len(word) >= 3}


def _goal_tokens(profile: Mapping | None) -> set[str]:
    profile = profile or {}
    wanted = []
    for key in ("goals", "needs", "topics"):
        value = profile.get(key)
        if isinstance(value, (list, tuple)):
            wanted.extend(str(item) for item in value)
        elif value:
            wanted.append(str(value))
    tokens: set[str] = set()
    for item in wanted:
        tokens |= _tokens(item)
    return tokens


def _prior_mastery(profile: Mapping | None, cfg: Mapping) -> tuple[float, str]:
    """Estimated starting mastery when no assessment evidence exists."""
    analysis = cfg["analysis"]
    text = " ".join(str((profile or {}).get(key) or "")
                    for key in ("prior_knowledge", "notes")).lower()
    if re.search(r"\b(advanced|expert|experienced|strong|comfortable|پیشرفته|حرفه‌ای|حرفه ای|متخصص)\b", text):
        return float(analysis["prior_advanced"]), "profile_prior"
    if re.search(r"\b(intermediate|medium|some|basic|familiar|متوسط|آشنا)\b", text):
        return float(analysis["prior_intermediate"]), "profile_prior"
    if re.search(r"\b(beginner|novice|new|none|zero|no experience|مبتدی|تازه‌کار|تازه کار|بی‌تجربه)\b", text):
        return float(analysis["prior_beginner"]), "profile_prior"
    return float(analysis["neutral_mastery"]), "neutral"


def learner_mastery(node_id: str, evidence: Mapping | None,
                    profile: Mapping | None, cfg: Mapping) -> tuple[float, str]:
    """Mastery in ``[0, 1]`` from observed evidence or a documented prior."""
    item = (evidence or {}).get(node_id) or {}
    score = item.get("score")
    if isinstance(score, _NUMBER) and not isinstance(score, bool) and math.isfinite(float(score)):
        return clamp(float(score) / 100.0), "observed"
    if item.get("status") == "complete":
        return 0.85, "observed"
    return _prior_mastery(profile, cfg)


def _llm_value(value: Any) -> float | None:
    """Validate one LLM metric, accepting a 0-1 or a 0-10 rating scale."""
    if isinstance(value, bool) or not isinstance(value, _NUMBER) or not math.isfinite(float(value)):
        return None
    number = float(value)
    if number < 0:
        return None
    if number <= 1.0:
        return number
    if number <= 10.0:
        return number / 10.0
    return None


def atom_score(metrics: Mapping, cfg: Mapping | None = None) -> float:
    """``S_atom = 0.25I + 0.20C + 0.20P + 0.20G + 0.15V`` (weights configurable)."""
    cfg = cfg or adaptive_config.CONFIG
    weights = cfg["weights"]
    score = (
        float(weights["importance"]) * clamp(metrics.get("importance"))
        + float(weights["complexity"]) * clamp(metrics.get("complexity"))
        + float(weights["prerequisite_centrality"]) * clamp(metrics.get("prerequisite_centrality"))
        + float(weights["learner_gap"]) * clamp(metrics.get("learner_gap"))
        + float(weights["learning_value"]) * clamp(metrics.get("learning_value"))
    )
    return clamp(score)


def classify_depth(score: float, cfg: Mapping | None = None) -> str:
    """Map a score to the teaching depth using the configured thresholds."""
    return adaptive_config.depth_for(score, cfg)


# ----------------------------- analysis -----------------------------

def atom_metrics(atoms: Iterable[Mapping], prerequisite_edges: Iterable[Mapping],
                 learner_profile: Mapping | None = None,
                 learner_evidence: Mapping | None = None,
                 llm_estimates: Mapping | None = None,
                 all_atom_ids: Iterable[str] | None = None,
                 config: Mapping | None = None) -> dict[str, dict[str, Any]]:
    """Normalized metrics and priority score for every atom in a chapter."""
    cfg = config or adaptive_config.CONFIG
    atoms = list(atoms)
    ids = [str(atom["node_id"]) for atom in atoms if atom.get("node_id")]
    if not ids:
        return {}

    graph_ids = list(dict.fromkeys([*(str(node) for node in (all_atom_ids or [])), *ids]))
    edges = dependency_edges(prerequisite_edges, atoms)
    raw_rank = page_rank(edges, graph_ids,
                         damping=float(cfg["analysis"]["pagerank_damping"]),
                         iterations=int(cfg["analysis"]["pagerank_iterations"]))
    rank = normalize({node: raw_rank.get(node, 0.0) for node in graph_ids})
    goals = _goal_tokens(learner_profile)
    estimates = llm_estimates if isinstance(llm_estimates, Mapping) else {}

    result: dict[str, dict[str, Any]] = {}
    for position, atom in enumerate(atoms):
        node_id = str(atom["node_id"])
        centrality = clamp(rank.get(node_id, 0.5))
        difficulty = _difficulty_norm(atom)
        minutes = _time_norm(atom)
        early = 1.0 - position / (len(atoms) - 1) if len(atoms) > 1 else 0.5
        goal_match = 1.0 if (goals & _tokens(f"{atom.get('title') or ''} {atom.get('learning_objective') or ''}")) else 0.0

        importance = 0.5 * centrality + 0.3 * difficulty + 0.2 * early
        complexity = 0.65 * difficulty + 0.35 * minutes
        value = 0.5 * importance + 0.3 * goal_match + 0.2 * centrality
        mastery, basis = learner_mastery(node_id, learner_evidence, learner_profile, cfg)

        estimate = estimates.get(node_id) if isinstance(estimates.get(node_id), Mapping) else {}
        metrics = {
            "importance": clamp(importance),
            "complexity": clamp(complexity),
            "prerequisite_centrality": centrality,
            "learner_gap": clamp(1.0 - mastery),
            "learning_value": clamp(value),
        }
        sources = {
            "importance": "heuristic",
            "complexity": "heuristic",
            "learning_value": "heuristic",
            "prerequisite_centrality": "pagerank",
            "learner_gap": basis,
        }
        for key in ("importance", "complexity", "learning_value"):
            candidate = _llm_value(estimate.get(key))
            if candidate is not None:
                metrics[key] = clamp(candidate)
                sources[key] = "llm"
        metrics["priority_score"] = atom_score(metrics, cfg)
        metrics["unit_id"] = None
        metrics["mastery"] = mastery
        metrics["sources"] = sources
        metrics["label"] = str(estimate.get("rationale") or "")[:300]
        result[node_id] = metrics
    return result


def chapter_metrics(atoms: Iterable[Mapping], metrics: Mapping[str, Mapping],
                    unit_minutes: int | None = None,
                    config: Mapping | None = None) -> dict[str, Any]:
    """Aggregate metrics for a chapter: means, max, and the chapter priority."""
    cfg = config or adaptive_config.CONFIG
    atoms = list(atoms)
    ids = [str(atom["node_id"]) for atom in atoms if atom.get("node_id")]
    scores = [float(metrics[node_id]["priority_score"]) for node_id in ids if node_id in metrics]
    imports = [float(metrics[node_id]["importance"]) for node_id in ids if node_id in metrics]
    complexities = [float(metrics[node_id]["complexity"]) for node_id in ids if node_id in metrics]
    gaps = [float(metrics[node_id]["learner_gap"]) for node_id in ids if node_id in metrics]
    weights = cfg["chapter_weights"]
    mean_priority = sum(scores) / len(scores) if scores else 0.0
    max_priority = max(scores) if scores else 0.0
    high = float(cfg["analysis"]["high_importance_threshold"])
    return {
        "mean_priority": round(mean_priority, 4),
        "max_priority": round(max_priority, 4),
        "chapter_priority": round(
            float(weights["mean_priority"]) * mean_priority + float(weights["max_priority"]) * max_priority, 4),
        "mean_complexity": round(sum(complexities) / len(complexities), 4) if complexities else 0.0,
        "mean_importance": round(sum(imports) / len(imports), 4) if imports else 0.0,
        "mean_learner_gap": round(sum(gaps) / len(gaps), 4) if gaps else 0.0,
        "atoms_count": len(ids),
        "highly_important_count": sum(1 for value in imports if value >= high),
        "total_estimated_minutes": int(unit_minutes or 0),
        "metric_sources": {
            key: sorted({str(metrics[node_id].get("sources", {}).get(key)) for node_id in ids if node_id in metrics})
            for key in ("importance", "complexity", "learning_value", "learner_gap")
        },
    }
