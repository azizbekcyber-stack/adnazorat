"""Atomic file writes (docs/17, X8).

write_text: a temporary file with a unique name next to the target, then os.replace, so a reader never sees half a
file and two writers never share a temporary file. set_aside: a broken JSON file is renamed, not overwritten, so
its content can still be recovered.
"""
from __future__ import annotations

import datetime as dt
import os
import threading
import uuid
from pathlib import Path


def write_text(path: str | Path, text: str, encoding: str = "utf-8") -> None:
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(text, encoding=encoding)
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def set_aside(path: str | Path) -> Path | None:
    """<name>.buzilgan-<time><suffix> next to it; None if the file is not there."""
    path = Path(path)
    if not path.exists():
        return None
    stamp = dt.datetime.now().strftime("%Y%m%d%H%M%S")
    target = path.with_name(f"{path.stem}.buzilgan-{stamp}-{uuid.uuid4().hex[:4]}{path.suffix}")
    path.replace(target)
    return target
