"""Small cross-process lock helper."""
from contextlib import contextmanager
from pathlib import Path
import os
@contextmanager
def file_lock(path: Path):
    lock = Path(str(path) + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        os.write(fd, str(os.getpid()).encode())
        yield
    finally:
        os.close(fd)
        try: lock.unlink()
        except FileNotFoundError: pass
