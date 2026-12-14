"""A worker's task: ``TASK.md``, the one task queued behind it, and the ledger
of every task a worker received.

``pharos assign`` queues a task in the worker home (``.next_task.md``; a later
one replaces it). The worker loop installs it as ``TASK.md`` before its next
round, so a worker finishes every round on the task it started and is never
left waiting for a reassignment between rounds; with no loop running,
``pharos assign`` installs it at once. Installing records the task under
``<project>/assignments/``: one ``index.jsonl`` line and the text as installed.
"""

from __future__ import annotations

import fcntl
import hashlib
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterator, Optional

from pharos.core._util import append_jsonl, iter_jsonl, utc_now

from . import layout as L
from .scaffold import atomic_write


def route_of(task: str) -> Optional[str]:
    """The ``route:`` key of the task's leading ``---`` frontmatter block, if any."""
    lines = task.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, _, value = line.partition(":")
        if key.strip().lower() == "route":
            return value.split("#", 1)[0].strip() or None
    return None


def latest_report(wl: L.WorkerLayout) -> Optional[Path]:
    """The worker's newest round report, if any."""
    reports = list(wl.worker_reports.glob("*.md")) if wl.worker_reports.is_dir() else []
    return max(reports, key=lambda p: p.stat().st_mtime, default=None)


def record(project_dir: Path, worker: str, text: str, report: Optional[Path]) -> Dict:
    """The engine's own record of every task a worker received: one
    ``index.jsonl`` line (seq, time installed, worker, route, sha256, file, the
    report that was the worker's latest at that moment) and the text, kept as
    ``assignments/<seq>_<worker>.md``. Locked: worker loops install concurrently."""
    adir = project_dir / "assignments"
    adir.mkdir(exist_ok=True)
    index = adir / "index.jsonl"
    with open(adir / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        seq = max((int(row.get("seq", 0)) for row in iter_jsonl(index)), default=0) + 1
        copy = adir / f"{seq:06d}_{worker}.md"
        atomic_write(copy, text)
        row = {"seq": seq, "timestamp_utc": utc_now(), "worker": worker, "route": route_of(text),
               "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "file": copy.name,
               "latest_report": str(report.relative_to(project_dir)) if report else None}
        append_jsonl(index, row)
    return row


@contextmanager
def _locked(wl: L.WorkerLayout) -> Iterator[None]:
    """The worker's queue lock: a queue and an install never interleave."""
    with open(wl.next_task.with_suffix(".lock"), "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def queue(wl: L.WorkerLayout, text: str) -> bool:
    """Queue ``text`` as the worker's next task. True when it replaced a task
    that was queued and never installed."""
    with _locked(wl):
        replaced = wl.next_task.exists()
        atomic_write(wl.next_task, text)
    return replaced


def install_next(wl: L.WorkerLayout) -> Optional[Dict]:
    """Make the queued task the worker's ``TASK.md`` and record it; ``None``
    when nothing is queued. The queued file goes only once both are done: a
    failure puts ``TASK.md`` back as it was and leaves the task queued, and a
    crash leaves it queued for the next install."""
    with _locked(wl):
        try:
            text = wl.next_task.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        before = wl.task.read_text(encoding="utf-8") if wl.task.exists() else None
        atomic_write(wl.task, text)
        try:
            row = record(wl.project_dir, wl.name, text, latest_report(wl))
        except BaseException:
            if before is None:
                wl.task.unlink(missing_ok=True)
            else:
                atomic_write(wl.task, before)
            raise
        wl.next_task.unlink()
    return row


def current(project_dir: Path) -> Dict[str, Dict]:
    """Each worker's current task: its latest line in the ledger."""
    rows: Dict[str, Dict] = {}
    for row in iter_jsonl(project_dir / "assignments" / "index.jsonl"):
        rows[row.get("worker")] = row
    return rows
