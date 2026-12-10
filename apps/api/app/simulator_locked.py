"""Transitional Python rollback entrypoint; shares Go's process-lifetime lock."""

import fcntl
import os
from pathlib import Path

from .simulator import main


def run() -> None:
    root = Path(os.getenv("SIMULATOR_RUNTIME_DIR", "/recordings"))
    root.mkdir(parents=True, exist_ok=True)
    with (root / "producer.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("Another simulator owns this runtime") from error
        main()


if __name__ == "__main__":
    run()
