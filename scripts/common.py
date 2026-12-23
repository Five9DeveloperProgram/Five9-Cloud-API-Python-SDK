"""Logging setup shared by the scripts.

``setup_logging`` sends messages to two places:

* the terminal: INFO and above, without timestamps, printed around any tqdm
  progress bar so the bar is not broken up;
* a file in ``logs/``: everything from DEBUG up, with timestamps and tracebacks.

Scripts then use ``logger = logging.getLogger(__name__)`` instead of ``print``.
"""

import logging
import sys
from datetime import datetime
from pathlib import Path

from tqdm import tqdm

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"


class _ConsoleHandler(logging.StreamHandler):
    """Write through tqdm, which moves active progress bars out of the way."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            tqdm.write(self.format(record), file=self.stream)
        except Exception:
            self.handleError(record)


class _ConsoleFormatter(logging.Formatter):
    """The message alone (tracebacks go only to the log file).

    Log with ``extra={"truncate": True}`` to shorten a long line on screen.
    """

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        if record.levelno >= logging.WARNING:
            message = f"{record.levelname}: {message}"
        if getattr(record, "truncate", False) and len(message) > 160:
            message = message[:157] + "..."
        return message


def setup_logging(name: str, stamp: str | None = None) -> Path:
    """Log to the terminal and to ``logs/<name>_<stamp>.log``; return that path."""
    LOG_DIR.mkdir(exist_ok=True)
    stamp = stamp or f"{datetime.now():%Y%m%d_%H%M%S}"
    log_file = LOG_DIR / f"{name}_{stamp}.log"

    console = _ConsoleHandler(sys.stdout)
    console.setLevel(logging.INFO)
    console.setFormatter(_ConsoleFormatter())

    to_file = logging.FileHandler(log_file, encoding="utf-8")
    to_file.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-8s %(name)s - %(message)s")
    )

    logging.basicConfig(level=logging.DEBUG, handlers=[console, to_file], force=True)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logger = logging.getLogger(__name__)
    logger.info("Logging to %s", log_file)
    return log_file
