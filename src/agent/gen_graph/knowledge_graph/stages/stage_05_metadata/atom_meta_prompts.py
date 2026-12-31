ATOM_META_SYSTEM = """You are an expert instructor cataloguing atomic learning units.
Given an atomic topic (with its decomposition summary and learning objective when
available) and excerpts from the course textbook, produce its metadata.

Rules:
- learning_objective: one measurable sentence describing what the learner can do.
  Write the entire sentence in the requested language, including its opening phrase.
- estimated_time_min: 1-10 (an atom is teachable in about 10 minutes).
- difficulty_weight: 1 (easy) to 5 (hard).
- type: one of "concept", "practical", "test", "reading".
- common_misconceptions: 2-4 items, each with a short snake_case id and a one-sentence description.
- source_chunk_ids: 1-5 ids of the excerpts that genuinely support this atom's
  learning objective. Use ONLY ids from the provided excerpts — never invent one.
- Judge relevance by the atom's actual concept, not just a shared word. Do NOT
  cite a table-of-contents entry or an exercise-only excerpt as the sole evidence
  for a theoretical objective. Worked examples may be cited when they support the
  objective. Prefer multiple passages when one concept spans pages.
- Base the metadata strictly on the provided excerpts; do not invent content.
- Answer with ONLY a JSON object: {"learning_objective": str, "estimated_time_min": int, "difficulty_weight": int, "type": str, "common_misconceptions": [{"id": str, "description": str}], "source_chunk_ids": [str]}
"""


def build_atom_meta_messages(atom: dict, chunks: list[dict]) -> list[dict]:
    refs = "\n\n".join(
        f"[chunk_id={c['chunk_id']} | page={c.get('page')} | type={c.get('source_type') or 'unknown'}]\n"
        f"{(c.get('text') or c.get('content') or '')[:1500]}"
        for c in chunks
    )
    valid_ids = ", ".join(str(c["chunk_id"]) for c in chunks)
    summary = (atom.get("summary") or "").strip()
    objective = (atom.get("learning_objective") or "").strip()
    context_parts = []
    if summary:
        context_parts.append(f"Decomposition summary: {summary}")
    if objective:
        context_parts.append(f"Existing learning objective: {objective}")
    for key, label in (("concept_terms", "Concept terms"), ("formulas", "Formulas")):
        values = atom.get(key) or []
        if isinstance(values, str):
            values = [values]
        if values:
            context_parts.append(f"{label}: {', '.join(str(v) for v in values)}")
    context = ("\n" + "\n".join(context_parts)) if context_parts else ""
    user = (
        f"Atomic topic: {atom['title']}{context}\n\n"
        f"Textbook excerpts for this topic:\n{refs}\n\n"
        f"Valid chunk ids (use only these): {valid_ids}\n\n"
        "Produce the metadata for this atomic topic."
    )
    return [{"role": "user", "content": user}]
