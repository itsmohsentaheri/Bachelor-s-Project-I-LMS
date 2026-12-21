"""Per-course reentrant process and thread locks for file-backed state."""
from contextlib import contextmanager
import fcntl
import threading

_registry_lock = threading.Lock()
_locks = {}
_local = threading.local()


@contextmanager
def course_lock(path):
    path = path.resolve()
    with _registry_lock:
        lock = _locks.setdefault(path, threading.RLock())
    with lock:
        held = getattr(_local, "held", None)
        if held is None:
            held = _local.held = {}
        if path in held:
            held[path] += 1
            try:
                yield
            finally:
                held[path] -= 1
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_name("course.lock"), "a+b") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            held[path] = 1
            try:
                yield
            finally:
                del held[path]
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
