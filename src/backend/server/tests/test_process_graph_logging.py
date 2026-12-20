"""Tests for the per-upload text log used by the graph processor."""
from __future__ import annotations

import re
import sys
import time

import pytest

from src.backend.server import process_graph


def test_log_writes_utc_timestamp_and_elapsed_time(tmp_path, monkeypatch):
    log_path = tmp_path / "graph-generation.txt"
    monkeypatch.setattr(process_graph, "_LOG_PATH", log_path)
    monkeypatch.setattr(process_graph, "_RUN_STARTED", time.monotonic() - 2.0)

    process_graph._write_log("DB query completed")

    line = log_path.read_text(encoding="utf-8").strip()
    assert re.match(
        r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00 UTC "
        r"\[\+00:00:0[2-9]\.\d{3}\] DB query completed$",
        line,
    )


def test_timed_call_records_actual_operation_and_duration(tmp_path, monkeypatch):
    log_path = tmp_path / "graph-generation.txt"
    monkeypatch.setattr(process_graph, "_LOG_PATH", log_path)
    monkeypatch.setattr(process_graph, "_RUN_STARTED", time.monotonic())

    result = process_graph._timed_call("fake DB query", lambda: "rows")

    assert result == "rows"
    content = log_path.read_text(encoding="utf-8")
    assert "START fake DB query" in content
    assert re.search(r"DONE fake DB query in \d+\.\d{3}s", content)


def test_timed_call_logs_failures_and_reraises(tmp_path, monkeypatch):
    log_path = tmp_path / "graph-generation.txt"
    monkeypatch.setattr(process_graph, "_LOG_PATH", log_path)
    monkeypatch.setattr(process_graph, "_RUN_STARTED", time.monotonic())

    def fail():
        raise RuntimeError("database unavailable")

    try:
        process_graph._timed_call("Neo4j query", fail)
    except RuntimeError as exc:
        assert str(exc) == "database unavailable"
    else:
        raise AssertionError("operation exception was not propagated")

    content = log_path.read_text(encoding="utf-8")
    assert "START Neo4j query" in content
    assert "FAILED Neo4j query after " in content
    assert "database unavailable" in content


def test_worker_creates_named_log_and_records_preflight_failure(tmp_path, monkeypatch, capsys):
    source = tmp_path / "upload.pdf"
    source.write_bytes(b"placeholder; preflight exits before PDF access")
    output = tmp_path / "graph.csv"
    monkeypatch.setenv("SOURCE", "invalid-test-provider")
    monkeypatch.setattr(
        sys,
        "argv",
        ["process_graph.py", str(source), str(output), "--kind", "textbook",
         "--name", "Logging test", "--source-name", "actual-source.pdf"],
    )

    with pytest.raises(SystemExit) as exit_info:
        process_graph.main()

    assert exit_info.value.code == 2
    assert "GRAPH_ERROR:" in capsys.readouterr().err
    log = (tmp_path / "graph-generation.txt").read_text(encoding="utf-8")
    assert "Source file: actual-source.pdf" in log
    assert "START STAGE Checking storage" in log
    assert "PROGRESS [6%] Checking storage:" in log
    assert "RUN STOPPED during Checking storage with exit code 2." in log


@pytest.mark.parametrize("status_code", [401, 403])
def test_worker_reports_provider_authentication_failure(tmp_path, monkeypatch, capsys, status_code):
    class ProviderError(Exception):
        pass

    def fail(*args):
        error = ProviderError("sensitive provider response")
        error.status_code = status_code
        raise error

    monkeypatch.setenv("SOURCE", "gapgpt")
    monkeypatch.setattr(process_graph, "build_graph", fail)
    monkeypatch.setattr(
        sys, "argv", ["process_graph.py", str(tmp_path / "source.pdf"),
                      str(tmp_path / "graph.csv"), "--kind", "textbook", "--name", "Test"],
    )

    with pytest.raises(ProviderError):
        process_graph.main()

    error = capsys.readouterr().err
    assert f"gapgpt language-model provider rejected the request (HTTP {status_code})" in error
    assert "sensitive provider response" not in error
