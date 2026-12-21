import json
import multiprocessing
import os
import signal
import time

from process.stages.course_lock import course_lock
from process.stages import stage_02_03_course as course


def increment(path, start, result):
    start.wait(5)
    with course_lock(path):
        state = json.loads(path.read_text())
        time.sleep(0.15)
        state["count"] += 1
        course._write_state(path, state)
    result.put("done")


def hold(path, entered, release):
    with course_lock(path):
        entered.set()
        release.wait(5)


def interrupted_write(path, entered):
    original = course.json.dump
    def slow_dump(*args, **kwargs):
        original(*args, **kwargs)
        entered.set()
        time.sleep(30)
    course.json.dump = slow_dump
    with course_lock(path):
        course._write_state(path, {"count": 99})


def test_separate_processes_serialize_course_updates(tmp_path):
    ctx = multiprocessing.get_context("fork")
    path = tmp_path / "course.json"
    path.write_text('{"count": 0}')
    start, results = ctx.Event(), ctx.Queue()
    workers = [ctx.Process(target=increment, args=(path, start, results)) for _ in range(2)]
    for worker in workers:
        worker.start()
    start.set()
    for worker in workers:
        worker.join(5)
        assert worker.exitcode == 0
    assert [results.get(timeout=1) for _ in workers] == ["done", "done"]
    assert json.loads(path.read_text())["count"] == 2


def test_different_courses_do_not_block_each_other(tmp_path):
    ctx = multiprocessing.get_context("fork")
    first, second = tmp_path / "one/course.json", tmp_path / "two/course.json"
    entered, release, other_entered = ctx.Event(), ctx.Event(), ctx.Event()
    worker = ctx.Process(target=hold, args=(first, entered, release))
    other = ctx.Process(target=hold, args=(second, other_entered, release))
    worker.start()
    try:
        assert entered.wait(3)
        other.start()
        assert other_entered.wait(3)
    finally:
        release.set()
        worker.join(5)
        if other.pid:
            other.join(5)
    assert worker.exitcode == other.exitcode == 0


def test_termination_during_write_preserves_file_and_releases_lock(tmp_path):
    ctx = multiprocessing.get_context("fork")
    path = tmp_path / "course.json"
    path.write_text('{"count": 1}')
    entered = ctx.Event()
    worker = ctx.Process(target=interrupted_write, args=(path, entered))
    worker.start()
    try:
        assert entered.wait(3)
        os.kill(worker.pid, signal.SIGKILL)
        worker.join(5)
        assert json.loads(path.read_text()) == {"count": 1}
        with course_lock(path):
            course._write_state(path, {"count": 2})
        assert json.loads(path.read_text()) == {"count": 2}
    finally:
        if worker.is_alive():
            worker.kill()
            worker.join(5)
