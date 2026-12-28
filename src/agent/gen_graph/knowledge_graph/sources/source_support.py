"""LLM-backed learning-objective support verification.

``atom_sources.assess_objective_support`` runs a deterministic relevance filter
and then optionally asks a semantic verifier whether the accepted passages
actually teach the atom's learning objective. This module builds that verifier
on top of the shared LLM client.

The verifier is deliberately *advisory*: its verdict is validated in code
(``atom_sources._validate_semantic_verdict``) so it can only cite passages that
were actually retrieved and must quote real evidence. It can downgrade the
deterministic result but never promote a passage the deterministic gate
rejected.

The verifier is one LLM call per atom on top of the metadata call, so the
worker enables a per-upload disk cache (``make_semantic_verifier(cache_dir=...)``):
retrying the metadata stage then re-verifies for free. The cache key covers the
atom identity, the objective, the components, and the cited chunk ids, so any
upstream change invalidates the cached verdict. Chunk texts are immutable
within one upload, so chunk ids identify the passages fully.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from pydantic import BaseModel, Field

from knowledge_graph.llm.client import call_llm
from knowledge_graph.paths import atomic_write_text


SUPPORT_SYSTEM = (
    "You verify whether textbook passages actually teach a learning objective. "
    "Answer only from the supplied passages. Cite passages by their exact "
    "chunk_id and quote short verbatim evidence from the passage text. Never "
    "invent chunk ids, page numbers, or quotes. If the passages do not teach a "
    "component, mark it unsupported. Output JSON only."
)


class ComponentSupportVerdict(BaseModel):
    component_id: str | None = None
    component: str = ""
    status: str = Field(pattern="^(supported|partial|unsupported)$")
    supporting_chunk_ids: list[str] = Field(default_factory=list)
    # The model may return evidence quotes as plain strings or as
    # ``{chunk_id, quote}`` objects; both are validated in code.
    evidence: list[Any] = Field(default_factory=list)


class ObjectiveSupportVerdict(BaseModel):
    components: list[ComponentSupportVerdict] = Field(min_length=1)
    notes: str = ""


def build_support_messages(atom: Mapping[str, Any], passages: list[Mapping[str, Any]],
                           components: list[Mapping[str, Any]]) -> list[dict]:
    passage_blocks = []
    for passage in passages:
        chunk_id = str(passage.get("chunk_id") or "")
        page = passage.get("page_number")
        text = str(passage.get("text") or "")
        passage_blocks.append(f"[chunk_id={chunk_id} | page={page}]\n{text[:1200]}")
    component_lines = "\n".join(
        f"- [{component.get('component_id')}] {component.get('component')}"
        for component in components
    )
    user = (
        f"ATOM TITLE: {atom.get('title') or ''}\n"
        f"LEARNING OBJECTIVE: {atom.get('learning_objective') or ''}\n"
        f"DECOMPOSITION SUMMARY: {atom.get('summary') or ''}\n\n"
        f"OBJECTIVE COMPONENTS TO VERIFY:\n{component_lines}\n\n"
        "PASSAGES:\n" + "\n\n".join(passage_blocks) +
        "\n\nFor EVERY component listed above decide supported/partial/unsupported. "
        "Echo its component_id (and component text) in component_id/component, put "
        "cited chunk_ids in supporting_chunk_ids and short verbatim quotes from "
        "those passages in evidence (plain strings). Cite only chunk_ids from the "
        "passages above. Do not omit any component."
    )
    return [{"role": "user", "content": user}]


def _verdict_cache_key(atom: Mapping[str, Any], passages: list[Mapping[str, Any]],
                       components: list[Mapping[str, Any]]) -> str:
    """Content hash of everything the verdict depends on (see module docstring)."""
    parts = [
        str(atom.get("title") or ""),
        str(atom.get("summary") or ""),
        str(atom.get("learning_objective") or ""),
        str(atom.get("type") or ""),
        "\x1e".join(
            f"{c.get('component_id') or ''}\x1f{c.get('component') or ''}"
            for c in components
        ),
        "\x1e".join(
            f"{p.get('chunk_id') or ''}@{p.get('page_number') or ''}"
            for p in passages
        ),
    ]
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def make_semantic_verifier(generate: Callable | None = None, *, max_passages: int = 4,
                           cache_dir: Optional[Path] = None):
    """Return a verifier callable for ``assess_objective_support``.

    With ``cache_dir`` set, verdicts are persisted there keyed by the
    (atom, components, cited chunks) content hash, so re-runs and stage
    retries skip the LLM call. Without it the verifier calls the model
    every time (the CLI/test behavior).
    """
    def verify(atom, passages, components):
        if not passages:
            return {"status": "insufficient", "components": [], "notes": "no accepted passages"}
        trimmed = list(passages)[:max_passages]
        cache_path: Optional[Path] = None
        if cache_dir is not None:
            cache_path = Path(cache_dir) / f"support_{_verdict_cache_key(atom, trimmed, components)}.json"
            if cache_path.exists():
                try:
                    return json.loads(cache_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    pass  # unreadable cache entry: re-verify rather than fail
        messages = build_support_messages(atom, trimmed, components)
        verdict = call_llm(
            messages=messages,
            response_model=ObjectiveSupportVerdict,
            system=SUPPORT_SYSTEM,
            generate=generate,
        )
        payload = verdict.model_dump()
        if cache_path is not None:
            atomic_write_text(cache_path, json.dumps(payload, ensure_ascii=False))
        return payload

    return verify
