"""Technical details of problems the kid doesn't need to read (a voice that can't start, a stopped microphone):
the screen gets a plain sentence, the details go to data/problems.log for the parent."""
from __future__ import annotations

import os
from datetime import datetime

from .config import ROOT

LOG = ROOT / "data" / "problems.log"
MAX_BYTES = 200_000
WHERE = "details: data/problems.log"


def note(exc: BaseException | str) -> str:
    """Write the technical details to the log; return the short pointer to show instead."""
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > MAX_BYTES:
            os.replace(LOG, LOG.with_suffix(".log.1"))
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')}  {type(exc).__name__ if not isinstance(exc, str) else 'note'}: {exc}\n")
    except OSError:
        return "details couldn't be saved"
    return WHERE
