"""Per-course reentrant process and thread locks for file-backed state."""
from contextlib import contextmanager
import os
import threading

if os.name == "nt":
    import errno
    import msvcrt
    import time
else:
    import fcntl

_registry_lock = threading.Lock()
_locks = {}
_local = threading.local()


def _lock_file(stream):
    if os.name != "nt":
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        return
    while True:
        try:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            return
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.EDEADLOCK):
                raise
            time.sleep(0.05)


def _unlock_file(stream):
    if os.name == "nt":
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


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
            _lock_file(stream)
            held[path] = 1
            try:
                yield
            finally:
                del held[path]
                _unlock_file(stream)
