"""Adaptive Teaching Planner: turn a chapter into a validated, versioned plan.

Planning is separated from teaching. The planner decides *what* is taught,
*how deeply*, and *in what order*; the Teacher Agent later writes the lesson for
one unit. Every decision the planner takes is made by code. An LLM may supply
metric estimates and grouping proposals, but they are validated, clamped, and
rejected when they break an invariant, so a bad model response can never drop an
atom or reorder a prerequisite.

The planner is pure Python: callers inject ``complete_fn`` and ``embeddings``.
Without them it still returns a deterministic, valid plan.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Mapping

from . import chapter_analyzer, grouping
from . import config as adaptive_config

CompleteFn = Callable[[str, str, int], str]

_MAX_PROMPT_SOURCE = 1600


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def profile_revision(profile: Mapping | None) -> str:
    """Stable short hash of the learner profile, used to detect real changes."""
    payload = json.dumps(profile or {}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _json(raw: str) -> dict:
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The planning agent did not return JSON.")
    return json.loads(raw[start:end + 1])


def _analysis_prompt(chapter: Mapping, atoms: list[Mapping], source_context: Mapping | None,
                     learner_profile: Mapping | None, config: Mapping) -> tuple[str, str, int]:
    limit = int(config["analysis"]["max_source_chars_per_atom"])
    sources = {}
    for atom in atoms:
        text = str((source_context or {}).get(atom["node_id"]) or "")
        if text:
            sources[atom["node_id"]] = text[:limit]
    system = (
        "You are a curriculum analyst for an adaptive LMS. Use ONLY the supplied source "
        "excerpts and atom metadata; never use outside knowledge. For every atom estimate, "
        "on a 0 to 1 scale, importance (how central it is to this course), complexity (how "
        "hard it is to understand) and learning_value (how much educational payoff it "
        "gives). Also propose groups of 1 to 3 atoms that should be taught as ONE lesson "
        "because they share a learning objective; groups must be conceptually tight, must "
        "respect prerequisites, and must not merge atoms with very different priorities. "
        "Never invent atom ids. Return JSON only: "
        "{atoms:[{node_id:string, importance:number, complexity:number, "
        "learning_value:number, rationale:string}], "
        "groups:[{title:string, atom_ids:[string], objective:string, rationale:string}], "
        "notes:string}."
    )
    user = json.dumps({
        "course": chapter.get("course") or "",
        "chapter": chapter.get("title") or "",
        "atoms": [{
            "node_id": atom["node_id"],
            "title": atom.get("title") or "",
            "learning_objective": atom.get("learning_objective") or "",
            "difficulty_weight": atom.get("difficulty_weight"),
            "estimated_time_min": atom.get("estimated_time_min"),
        } for atom in atoms],
        "learner_goals": (learner_profile or {}).get("goals") or [],
        "learner_topics": (learner_profile or {}).get("topics") or [],
        "prior_knowledge": (learner_profile or {}).get("prior_knowledge") or "",
        "source_excerpts": sources,
    }, ensure_ascii=False)
    return system, user, 2600


def _analyze(chapter: Mapping, atoms: list[Mapping], source_context: Mapping | None,
             learner_profile: Mapping | None, complete_fn: CompleteFn | None,
             config: Mapping) -> tuple[dict[str, dict], list[dict], str]:
    """Ask the model for metric estimates and grouping proposals (best effort)."""
    if complete_fn is None or not atoms:
        return {}, [], ""
    system, user, limit = _analysis_prompt(chapter, atoms, source_context, learner_profile, config)
    try:
        data = _json(complete_fn(system, user, limit))
    except Exception:
        return {}, [], ""
    known = {str(atom["node_id"]) for atom in atoms}
    estimates: dict[str, dict] = {}
    for item in data.get("atoms") or []:
        if not isinstance(item, Mapping):
            continue
        node_id = str(item.get("node_id") or "")
        if node_id not in known:
            continue
        estimates[node_id] = {
            key: item.get(key)
            for key in ("importance", "complexity", "learning_value", "rationale")
            if key in item
        }
    proposals = [item for item in data.get("groups") or [] if isinstance(item, Mapping)]
    return estimates, proposals, str(data.get("notes") or "")[:300]


def _chapter_id(chapter: Mapping) -> str:
    index = chapter.get("index")
    if isinstance(index, int):
        return f"chapter_{index + 1:02d}"
    slug = re.sub(r"[^a-z0-9]+", "_", str(chapter.get("title") or "").lower()).strip("_")
    return f"chapter_{slug[:20]}" if slug else "chapter"


def _join_titles(names: Iterable[str]) -> str:
    titles = [name.strip() for name in names if str(name).strip()]
    if not titles:
        return "Teaching unit"
    if len(titles) == 1:
        return titles[0][:120]
    text = ", ".join(titles[:-1]) + " and " + titles[-1]
    return text[:120]


def build_teaching_plan(chapter: Mapping, atoms: Iterable[Mapping],
                        prerequisite_edges: Iterable[Mapping],
                        learner_profile: Mapping | None = None,
                        learner_evidence: Mapping | None = None,
                        source_context: Mapping | None = None,
                        *,
                        complete_fn: CompleteFn | None = None,
                        embeddings: Mapping | None = None,
                        all_atom_ids: Iterable[str] | None = None,
                        graph_version: Any = None,
                        config: Mapping | None = None,
                        now: str | None = None) -> dict[str, Any]:
    """Return a validated teaching plan for one chapter.

    The atom set is never reduced: every atom of ``atoms`` appears in exactly one
    unit of the returned plan.
    """
    cfg = config or adaptive_config.CONFIG
    atoms = list(atoms)
    atom_ids = [str(atom["node_id"]) for atom in atoms if atom.get("node_id")]
    if not atom_ids:
        raise ValueError("This chapter has no atoms to teach.")

    estimates, proposal, notes = _analyze(chapter, atoms, source_context, learner_profile, complete_fn, cfg)
    metrics = chapter_analyzer.atom_metrics(
        atoms, prerequisite_edges, learner_profile, learner_evidence, estimates,
        all_atom_ids=all_atom_ids, config=cfg)
    units, report = grouping.group_atoms(
        atoms, metrics, prerequisite_edges, config=cfg, embeddings=embeddings,
        proposal=proposal if bool(cfg["grouping"]["allow_llm_proposal"]) else None)

    chapter_ref = _chapter_id(chapter)
    chapter_index = chapter.get("index")
    # Unit ids must be unique across the whole course state, not just inside one
    # chapter, so the chapter number is part of the id: unit_03_01, unit_03_02.
    prefix = f"{int(chapter_index) + 1:02d}" if isinstance(chapter_index, int) else chapter_ref
    atom_map = {str(atom["node_id"]): atom for atom in atoms}

    finalized: list[dict[str, Any]] = []
    for order, unit in enumerate(units, start=1):
        unit_atoms = [atom_map[node_id] for node_id in unit["atom_ids"] if node_id in atom_map]
        objectives: list[str] = []
        for atom in unit_atoms:
            objective = str(atom.get("learning_objective") or atom.get("title") or "").strip()
            if objective and objective not in objectives:
                objectives.append(objective[:400])
        title = str(unit.get("title") or "").strip() or _join_titles(
            [str(atom.get("title") or "") for atom in unit_atoms])
        finalized.append({
            "unit_id": f"unit_{prefix}_{order:02d}",
            "order": order,
            "title": title[:120],
            "atom_ids": list(unit["atom_ids"]),
            "learning_objectives": objectives,
            "teaching_depth": unit["teaching_depth"],
            "content_structure": adaptive_config.lesson_spec(unit["teaching_depth"], cfg),
            "priority_score": round(float(unit["priority_score"]), 4),
            "importance_score": round(float(unit["importance_score"]), 4),
            "complexity_score": round(float(unit["complexity_score"]), 4),
            "estimated_minutes": int(unit["estimated_minutes"]),
            "assessment_policy": "per_atom",
            "grouping_rationale": str(unit.get("grouping_rationale") or "")[:400],
            "optional_enrichment": False,
        })

    total_minutes = sum(unit["estimated_minutes"] for unit in finalized)
    budget = _time_budget(learner_profile, finalized, total_minutes, cfg)
    metrics = chapter_analyzer.chapter_metrics(atoms, metrics, total_minutes, cfg)

    strategy = report.get("strategy") or "separate"
    fallback = report.get("fallback_reason")
    plan_strategy = "adaptive" if strategy in {"similarity", "llm_groups"} else (
        "fallback" if fallback else "separate")
    plan = {
        "plan_version": int(cfg["schema_version"]),
        "graph_version": graph_version,
        "chapter_id": chapter_ref,
        "chapter_title": str(chapter.get("title") or ""),
        "chapter_index": chapter_index,
        "strategy": plan_strategy,
        "grouping_strategy": strategy,
        "status": "fallback" if fallback else "ready",
        "profile_revision": profile_revision(learner_profile),
        "learner_evidence_used": bool(learner_evidence),
        "metrics": metrics,
        "units": finalized,
        "total_estimated_minutes": total_minutes,
        "time_budget": budget,
        "notes": [note for note in [notes] if note],
        "fallback_reason": fallback,
        "created_at": now or _utc_now(),
    }
    problems = validate_plan(plan, atom_ids, graph_version, cfg)
    if problems:
        raise ValueError("The teaching plan could not be validated: " + "; ".join(problems))
    return plan


def _parse_minutes(text: Any) -> int | None:
    match = re.search(r"(\d+(?:[.,٫]\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|ساعت|دقیقه)\b", str(text or "").lower())
    if not match:
        return None
    value = float(match.group(1).replace(",", ".").replace("٫", "."))
    unit = match.group(2)
    minutes = value * 60 if unit.startswith("h") or unit == "ساعت" else value
    return int(round(minutes)) if minutes > 0 else None


def _time_budget(profile: Mapping | None, units: list[dict], total_minutes: int,
                 cfg: Mapping) -> dict[str, Any]:
    """Mark the least important units as enrichment when time is short.

    Nothing is removed: the learner still sees every objective, but optional
    enrichment is clearly distinguished from required content.
    """
    available = _parse_minutes((profile or {}).get("time_budget"))
    exceeded = bool(available and total_minutes > available)
    if exceeded:
        required = sorted(units, key=lambda unit: float(unit["priority_score"]))
        remaining = total_minutes
        # Keep at least one unit required so the chapter is never emptied.
        while required and len(required) > 1 and remaining > available:
            unit = required.pop(0)
            unit["optional_enrichment"] = True
            remaining -= int(unit["estimated_minutes"])
    return {
        "available_minutes": available,
        "estimated_minutes": total_minutes,
        "exceeded": exceeded,
        "note": ("The plan keeps every learning objective; the lowest-priority units are "
                 "marked as optional enrichment to fit the available time." if exceeded else ""),
    }


def validate_plan(plan: Mapping, chapter_atom_ids: Iterable[str],
                  graph_version: Any = None, config: Mapping | None = None) -> list[str]:
    """Return a list of problems; an empty list means the plan is usable."""
    cfg = config or adaptive_config.CONFIG
    problems: list[str] = []
    if not isinstance(plan, Mapping):
        return ["the plan is not an object"]
    if plan.get("plan_version") != int(cfg["schema_version"]):
        problems.append("plan version mismatch")
    if graph_version is not None and plan.get("graph_version") != graph_version:
        problems.append("graph version mismatch")

    chapter_ids = [str(node_id) for node_id in chapter_atom_ids]
    chapter_set = set(chapter_ids)
    units = plan.get("units")
    if not isinstance(units, list) or not units:
        return [*problems, "the plan has no teaching units"]
    if len(units) > int(cfg["storage"]["max_plan_units"]):
        problems.append("too many teaching units")

    seen_units: set[str] = set()
    covered: list[str] = []
    for index, unit in enumerate(units, start=1):
        if not isinstance(unit, Mapping):
            problems.append(f"unit {index} is not an object")
            continue
        unit_id = str(unit.get("unit_id") or "")
        if not unit_id:
            problems.append(f"unit {index} has no unit id")
        elif unit_id in seen_units:
            problems.append(f"duplicate unit id {unit_id}")
        seen_units.add(unit_id)
        atom_ids = unit.get("atom_ids")
        if not isinstance(atom_ids, list) or not atom_ids:
            problems.append(f"unit {unit_id or index} has no atoms")
            continue
        for node_id in atom_ids:
            node_id = str(node_id)
            if node_id not in chapter_set:
                problems.append(f"unit {unit_id or index} references an atom outside the chapter")
            covered.append(node_id)
        if unit.get("teaching_depth") not in adaptive_config.DEPTHS:
            problems.append(f"unit {unit_id or index} has an invalid depth")
        minutes = unit.get("estimated_minutes")
        if not isinstance(minutes, int) or isinstance(minutes, bool) or minutes <= 0:
            problems.append(f"unit {unit_id or index} has an invalid duration")
        score = unit.get("priority_score")
        if (isinstance(score, bool) or not isinstance(score, (int, float))
                or not 0 <= float(score) <= 1):
            problems.append(f"unit {unit_id or index} has an invalid priority score")

    if len(covered) != len(set(covered)):
        problems.append("an atom appears in more than one unit")
    missing = [node_id for node_id in chapter_set if node_id not in set(covered)]
    if missing:
        problems.append(f"atom coverage is incomplete ({len(missing)} missing)")
    return problems


def plan_is_reusable(plan: Mapping | None, chapter_atom_ids: Iterable[str],
                     graph_version: Any, revision: str,
                     config: Mapping | None = None) -> bool:
    """A saved plan can be reused only if it is valid for this graph and profile."""
    if not isinstance(plan, Mapping):
        return False
    if plan.get("profile_revision") != revision:
        return False
    if plan.get("status") == "stale":
        return False
    return not validate_plan(plan, chapter_atom_ids, graph_version, config)


def unit_by_id(plan: Mapping | None, unit_id: str) -> dict | None:
    for unit in (plan or {}).get("units") or []:
        if isinstance(unit, Mapping) and unit.get("unit_id") == unit_id:
            return dict(unit)
    return None


def unit_for_atom(plan: Mapping | None, node_id: str) -> dict | None:
    for unit in (plan or {}).get("units") or []:
        if isinstance(unit, Mapping) and node_id in (unit.get("atom_ids") or []):
            return dict(unit)
    return None
