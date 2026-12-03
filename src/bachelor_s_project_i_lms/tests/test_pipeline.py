"""Tests for the pipeline control script (stage parsing + checkpoint handling)."""
import json

import pytest

from bachelor_s_project_i_lms.graph import pipeline


def test_parse_stages_all_and_subset():
    assert pipeline._parse_stages("all") == pipeline.STAGES
    assert pipeline._parse_stages(None) == pipeline.STAGES
    # canonical order regardless of input order
    assert pipeline._parse_stages("freeze,review") == ("review", "freeze")


def test_parse_stages_rejects_unknown():
    with pytest.raises(SystemExit, match="unknown stage"):
        pipeline._parse_stages("decompose,nope")


def test_clear_checkpoints_keeps_llm_cache(tmp_path):
    (tmp_path / "tree.json").write_text("{}", encoding="utf-8")
    (tmp_path / "atoms.json").write_text("[]", encoding="utf-8")
    cache = tmp_path / "llm_cache"
    cache.mkdir()
    (cache / "cached.json").write_text("{}", encoding="utf-8")

    removed = pipeline._clear_checkpoints(tmp_path)

    assert sorted(removed) == ["atoms.json", "tree.json"]
    assert not (tmp_path / "tree.json").exists()
    assert (cache / "cached.json").exists()


def test_run_pipeline_with_no_stages_returns_summary(tmp_path):
    summary = pipeline.run_pipeline(dataset="ai-engineering", workdir=tmp_path, stages=())
    assert summary["dataset"] == "ai-engineering"
    assert summary["stages"] == []
    assert json.dumps(summary)  # serialisable
