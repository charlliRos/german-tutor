"""The tests must not write into the real data/ folder: the problems log goes to a temporary one."""
import tempfile
from pathlib import Path

from app import problemlog

problemlog.LOG = Path(tempfile.mkdtemp(prefix="gtutor-tests-")) / "problems.log"
