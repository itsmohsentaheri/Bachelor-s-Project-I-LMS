"""Adaptive grouping of chapter atoms into teaching units.

The Knowledge Graph keeps one atom per learning objective; this module decides
*how atoms are presented*. Atoms are grouped only when the course material
supports it:

* they are conceptually close (cosine similarity of title + objective, or a
  validated LLM proposal when embeddings are unavailable);
* their priority scores are close (``max_priority_difference``);
* the combined lesson fits the duration budget;
* the prerequisite order is preserved inside and across units.

Every atom must end up in exactly one unit. If anything cannot be validated, the
grouping degrades to one unit per atom and records why: the learner can always
study, and no atom is ever dropped.
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Mapping, Sequence

from . import chapter_analyzer
from . import config as adaptive_config


def atom_text(atom: Mapping) -> str:
    """Text used for semantic similarity: the title plus the learning objective."""
    title = str(atom.get("title") or "").strip()
    objective = str(atom.get("learning_objective") or "").strip()
    return f"{title}. {objective}".strip(". ") or title


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or not right or len(left) != len(right):
        return -1.0
    dot = sum(float(a) * float(b) for a, b in zip(left, right))
    left_norm = math.sqrt(sum(float(value) ** 2 for value in left))
    right_norm = math.sqrt(sum(float(value) ** 2 for value in right))
    if not left_norm or not right_norm:
        return -1.0
    return max(-1.0, min(1.0, dot / (left_norm * right_norm)))


def similarity(left: Mapping, right: Mapping, embeddings: Mapping | None) -> float | None:
    """Cosine similarity for two atoms, or ``None`` when embeddings are missing."""
    if not isinstance(embeddings, Mapping):
        return None
    left_vector = embeddings.get(left.get("node_id"))
    right_vector = embeddings.get(right.get("node_id"))
    if not left_vector or not right_vector:
        return None
    value = _cosine(left_vector, right_vector)
    return None if value < -0.999 else value


# ----------------------------- order -----------------------------

def teaching_order(atoms: Iterable[Mapping], prerequisite_edges: Iterable[Mapping]) -> tuple[list[str], str]:
    """Order atom ids so prerequisites come first.

    ``atoms`` already arrive in table-of-contents order, which breaks ties and
    is the fallback when a cycle makes a strict order impossible.
    """
    atoms = list(atoms)
    ids = [str(atom["node_id"]) for atom in atoms if atom.get("node_id")]
    position = {node_id: index for index, node_id in enumerate(ids)}
    dependencies: dict[str, set[str]] = {node_id: set() for node_id in ids}
    for prereq, dependent in chapter_analyzer.dependency_edges(prerequisite_edges, atoms):
        if prereq in dependencies and dependent in dependencies:
            dependencies[dependent].add(prereq)

    ordered: list[str] = []
    pending = list(ids)
    placed: set[str] = set()
    mode = "topological"
    while pending:
        ready = sorted((node for node in pending if dependencies[node] <= placed),
                       key=lambda node: position[node])
        if not ready:
            # A cycle: place the earliest remaining atom so the course continues.
            ready = [min(pending, key=lambda node: position[node])]
            mode = "toc_fallback"
        for node in ready:
            if node in placed:
                continue
            ordered.append(node)
            placed.add(node)
            pending.remove(node)
    return ordered, mode


# ----------------------------- sizing -----------------------------

def unit_score(atom_scores: Iterable[float], importances: Iterable[float] | None = None,
               config: Mapping | None = None) -> float:
    """``S_unit = 0.60 · max(S_atom) + 0.40 · weighted_mean(S_atom)``.

    Importance is the default weight, so a very important atom cannot be hidden
    by several light ones. With no usable weights the mean is arithmetic.
    """
    cfg = config or adaptive_config.CONFIG
    scores = [chapter_analyzer.clamp(value) for value in atom_scores]
    if not scores:
        return 0.0
    weights = [max(0.0, float(value)) for value in (importances or [])]
    if len(weights) != len(scores):
        weights = [0.0] * len(scores)
    total = sum(weights)
    if total <= 1e-12:
        mean = sum(scores) / len(scores)
    else:
        mean = sum(score * weight for score, weight in zip(scores, weights)) / total
    unit_weights = cfg["unit_weights"]
    return chapter_analyzer.clamp(
        float(unit_weights["max_score"]) * max(scores)
        + float(unit_weights["weighted_mean"]) * mean)


def estimate_minutes(depth: str, atom_count: int, config: Mapping | None = None) -> int:
    """Estimated study time for a unit of ``atom_count`` atoms at ``depth``."""
    cfg = config or adaptive_config.CONFIG
    window = cfg["durations"][depth]
    low, high = float(window[0]), float(window[1])
    extra = float(cfg["grouping"]["extra_atom_minutes"])
    cap = float(cfg["grouping"]["max_duration_minutes"])
    minutes = (low + high) / 2.0 + extra * max(0, int(atom_count) - 1)
    return int(round(min(max(minutes, low), max(low, cap))))


def _candidate(atoms: Mapping[str, Mapping], metrics: Mapping[str, Mapping],
               atom_ids: Sequence[str], config: Mapping) -> dict[str, Any]:
    scores = [float(metrics[node_id]["priority_score"]) for node_id in atom_ids]
    importances = [float(metrics[node_id]["importance"]) for node_id in atom_ids]
    complexities = [float(metrics[node_id]["complexity"]) for node_id in atom_ids]
    score = unit_score(scores, importances, config)
    depth = adaptive_config.depth_for(score, config)
    return {
        "priority_score": round(score, 4),
        "teaching_depth": depth,
        "estimated_minutes": estimate_minutes(depth, len(atom_ids), config),
        "importance_score": round(max(importances), 4),
        "complexity_score": round(max(complexities), 4),
    }


def _duration_fits(minutes: int, config: Mapping) -> bool:
    return minutes <= int(config["grouping"]["max_duration_minutes"])


def _priority_spread(atom_ids: Sequence[str], metrics: Mapping[str, Mapping]) -> float:
    scores = [float(metrics[node_id]["priority_score"]) for node_id in atom_ids]
    return (max(scores) - min(scores)) if scores else 0.0


def _similarity_ok(atom_ids: Sequence[str], atoms: Mapping[str, Mapping],
                   embeddings: Mapping | None, threshold: float) -> bool:
    """Consecutive pairs (in teaching order) must clear the similarity threshold."""
    for left_id, right_id in zip(atom_ids, atom_ids[1:]):
        value = similarity(atoms[left_id], atoms[right_id], embeddings)
        if value is None or value < threshold:
            return False
    return True


def _valid_group(atom_ids: Sequence[str], atoms: Mapping[str, Mapping],
                 metrics: Mapping[str, Mapping], embeddings: Mapping | None,
                 config: Mapping) -> tuple[bool, str]:
    grouping = config["grouping"]
    if not atom_ids:
        return False, "empty group"
    if len(atom_ids) > int(grouping["max_atoms_per_unit"]):
        return False, "too many atoms"
    if len(set(atom_ids)) != len(atom_ids):
        return False, "duplicate atom"
    if any(node_id not in metrics or node_id not in atoms for node_id in atom_ids):
        return False, "unknown atom"
    if _priority_spread(atom_ids, metrics) > float(grouping["max_priority_difference"]):
        return False, "priority spread"
    if embeddings is not None and not _similarity_ok(
            atom_ids, atoms, embeddings, float(grouping["similarity_threshold"])):
        return False, "low similarity"
    candidate = _candidate(atoms, metrics, atom_ids, config)
    if not _duration_fits(candidate["estimated_minutes"], config):
        return False, "duration budget"
    return True, ""


def _grouping_reasons(atom_ids: Sequence[str], atoms: Mapping[str, Mapping],
                      metrics: Mapping[str, Mapping]) -> str:
    if len(atom_ids) == 1:
        return ""
    titles = " and ".join(f"“{atoms[node_id].get('title') or node_id}”" for node_id in atom_ids)
    return (f"{titles} are taught together because their objectives are closely related "
            f"and their teaching priorities are comparable.")


# ----------------------------- grouping -----------------------------

def _greedy_units(order: Sequence[str], atoms: Mapping[str, Mapping],
                  metrics: Mapping[str, Mapping], embeddings: Mapping | None,
                  config: Mapping) -> list[list[str]]:
    grouping = config["grouping"]
    threshold = float(grouping["similarity_threshold"])
    units: list[list[str]] = []
    current: list[str] = []
    for node_id in order:
        if not current:
            current = [node_id]
            continue
        candidate = [*current, node_id]
        ok = True
        if len(candidate) > int(grouping["max_atoms_per_unit"]):
            ok = False
        elif not _similarity_ok(candidate, atoms, embeddings, threshold):
            ok = False
        elif _priority_spread(candidate, metrics) > float(grouping["max_priority_difference"]):
            ok = False
        elif not _duration_fits(_candidate(atoms, metrics, candidate, config)["estimated_minutes"], config):
            ok = False
        if ok:
            current = candidate
        else:
            units.append(current)
            current = [node_id]
    if current:
        units.append(current)
    return units


def _proposed_units(proposal: Iterable[Any], order: Sequence[str], atoms: Mapping[str, Mapping],
                    metrics: Mapping[str, Mapping], embeddings: Mapping | None,
                    config: Mapping) -> tuple[list[dict[str, Any]], list[str]]:
    position = {node_id: index for index, node_id in enumerate(order)}
    accepted: list[dict[str, Any]] = []
    rejected: list[str] = []
    used: set[str] = set()
    for item in proposal or ():
        raw_ids = item.get("atom_ids") if isinstance(item, Mapping) else None
        if not isinstance(raw_ids, (list, tuple)) or not raw_ids:
            continue
        atom_ids = [str(node_id) for node_id in raw_ids]
        atom_ids = [node_id for node_id in dict.fromkeys(atom_ids) if node_id in position]
        if not atom_ids:
            rejected.append("proposal referenced no atom from this chapter")
            continue
        atom_ids.sort(key=lambda node_id: position[node_id])
        ok, reason = _valid_group(atom_ids, atoms, metrics, embeddings, config)
        if not ok:
            rejected.append(f"{atom_ids[0]}: {reason}")
            continue
        if used & set(atom_ids):
            rejected.append(f"{atom_ids[0]}: atom already used by another unit")
            continue
        rationale = str(item.get("rationale") or "").strip()[:300]
        accepted.append({"atom_ids": atom_ids, "rationale": rationale,
                         "title": str(item.get("title") or "").strip()[:120]})
        used.update(atom_ids)
    accepted.sort(key=lambda entry: position[entry["atom_ids"][0]])
    return accepted, rejected


def _prerequisite_order_preserved(units: Sequence[Sequence[str]],
                                  atoms: Iterable[Mapping],
                                  prerequisite_edges: Iterable[Mapping]) -> bool:
    """Every real prerequisite edge must point forward across the unit sequence."""
    atom_map = {atom["node_id"]: atom for atom in atoms}
    unit_of: dict[str, int] = {}
    position: dict[str, int] = {}
    for index, unit in enumerate(units):
        for offset, node_id in enumerate(unit):
            unit_of[node_id] = index
            position[node_id] = offset
    for prereq, dependent in chapter_analyzer.dependency_edges(prerequisite_edges, list(atom_map.values())):
        if prereq not in unit_of or dependent not in unit_of:
            continue
        left, right = unit_of[prereq], unit_of[dependent]
        if left > right:
            return False
        if left == right and position[prereq] >= position[dependent]:
            return False
    return True


def _finalize(units: Sequence[Sequence[str]], atoms: Mapping[str, Mapping],
              metrics: Mapping[str, Mapping], rationale: Mapping[str, str] | None,
              titles: Mapping[str, str] | None = None,
              config: Mapping | None = None) -> list[dict[str, Any]]:
    config = config or adaptive_config.CONFIG
    finalized: list[dict[str, Any]] = []
    for index, atom_ids in enumerate(units):
        candidate = _candidate(atoms, metrics, atom_ids, config)
        finalized.append({
            "atom_ids": list(atom_ids),
            "priority_score": candidate["priority_score"],
            "teaching_depth": candidate["teaching_depth"],
            "estimated_minutes": candidate["estimated_minutes"],
            "importance_score": candidate["importance_score"],
            "complexity_score": candidate["complexity_score"],
            "grouping_rationale": (rationale or {}).get(atom_ids[0])
            or _grouping_reasons(atom_ids, atoms, metrics),
            "title": (titles or {}).get(atom_ids[0]) or "",
            "source": "llm" if rationale and atom_ids[0] in rationale else (
                "similarity" if len(atom_ids) > 1 else "single"),
        })
    return finalized


def group_atoms(atoms: Iterable[Mapping], metrics: Mapping[str, Mapping],
                prerequisite_edges: Iterable[Mapping],
                config: Mapping | None = None,
                embeddings: Mapping | None = None,
                proposal: Iterable[Any] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Group chapter atoms into teaching units and report how it was decided."""
    cfg = config or adaptive_config.CONFIG
    atoms = list(atoms)
    atom_map = {str(atom["node_id"]): atom for atom in atoms if atom.get("node_id")}
    if not atom_map:
        return [], {"strategy": "empty", "order_mode": "none", "fallback_reason": "This chapter has no atoms.",
                    "rejected": []}

    order, order_mode = teaching_order(atoms, prerequisite_edges)
    reasons: list[str] = []
    rationale: dict[str, str] = {}
    titles: dict[str, str] = {}
    units: list[list[str]] = []
    strategy = "separate"

    grouping_enabled = bool(cfg["grouping"]["enabled"])
    if not grouping_enabled:
        reasons.append("Grouping is disabled in the configuration.")
    else:
        if proposal and bool(cfg["grouping"]["allow_llm_proposal"]):
            proposed, rejected = _proposed_units(proposal, order, atom_map, metrics, embeddings, cfg)
            if proposed:
                for entry in proposed:
                    atom_ids = entry["atom_ids"]
                    if entry.get("rationale"):
                        rationale.setdefault(atom_ids[0], entry["rationale"])
                    if entry.get("title"):
                        titles.setdefault(atom_ids[0], entry["title"])
                used = {node_id for entry in proposed for node_id in entry["atom_ids"]}
                units = [entry["atom_ids"] for entry in proposed]
                units += [[node_id] for node_id in order if node_id not in used]
                strategy = "llm_groups"
                reasons.extend(rejected)
        if not units and embeddings is not None:
            units = _greedy_units(order, atom_map, metrics, embeddings, cfg)
            if any(len(unit) > 1 for unit in units):
                strategy = "similarity"
            else:
                reasons.append("No pair of atoms cleared the semantic similarity threshold.")
        if not units:
            units = [[node_id] for node_id in order]
            if not reasons:
                reasons.append("No embeddings or valid grouping proposal were available; "
                               "atoms are taught one at a time.")

    finalized = _finalize(units, atom_map, metrics, rationale, titles, cfg)
    covered = [node_id for unit in finalized for node_id in unit["atom_ids"]]
    problems: list[str] = []
    if set(covered) != set(atom_map):
        problems.append("atom coverage mismatch")
    if len(covered) != len(set(covered)):
        problems.append("atom assigned more than once")
    if not _prerequisite_order_preserved([unit["atom_ids"] for unit in finalized], atoms, prerequisite_edges):
        problems.append("prerequisite order would be violated")

    if problems:
        # Deterministic fallback: keep every atom separate in teaching order.
        finalized = _finalize([[node_id] for node_id in order], atom_map, metrics, {}, {}, cfg)
        reasons.extend(problems)
        strategy = "separate"

    report = {
        "strategy": strategy,
        "order_mode": order_mode,
        "fallback_reason": "; ".join(reasons) if strategy == "separate" else None,
        "rejected": reasons,
    }
    return finalized, report
