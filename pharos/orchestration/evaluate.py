"""Evaluate project progress in a fresh session under ``<project>/evaluator/``.

The prompt names the window (default: the last four hours) and a draft in
``evaluator/drafts/``. Only a clean exit with the contract's last section
written moves the draft to ``<project>/evaluations/``. Run in the foreground
and log output to ``evaluator/logs/``.
"""

from __future__ import annotations

import os
import subprocess
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from pharos import codex
from pharos.execution import layout as L
from pharos.execution.scaffold import ensure_evaluator_home, project_model

WINDOW = timedelta(hours=4)
# the evaluator contract's last section, written only after the others
LAST_SECTION = "## Agreement with the main agent"


def run(project: str, since: Optional[str] = None) -> int:
    until = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    if since:
        try:
            start = datetime.fromisoformat(since.replace("Z", "+00:00"))
        except ValueError:
            raise SystemExit(f"--since {since!r}: expected an ISO time such as 2026-10-29T08:00Z")
        # a time without an offset is UTC; one with an offset is converted
        start = (start if start.tzinfo else start.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    else:
        start = until - WINDOW
    home = ensure_evaluator_home(project)
    out = L.evaluations_dir(project) / f"{until:%Y%m%dT%H%MZ}.md"
    draft = home / "drafts" / out.name
    draft.parent.mkdir(exist_ok=True)
    prompt = (f"Read AGENTS.md and evaluate the window {start:%Y-%m-%dT%H:%MZ} to "
              f"{until:%Y-%m-%dT%H:%MZ} now; write drafts/{draft.name}.")
    log_path = home / "logs" / f"{time.strftime('%Y%m%dT%H%M%S')}.log"

    codex_bin = codex.resolve_bin()
    cmd = codex.exec_cmd(
        codex_bin, project_model(project), codex.effort(),
        "-C", str(home),
        "--skip-git-repo-check",
        "--dangerously-bypass-approvals-and-sandbox",
        "-",
    )
    with open(log_path, "w", encoding="utf-8") as logf:
        completed = subprocess.run(
            codex.low_priority(cmd), input=prompt, text=True, stdout=logf,
            stderr=subprocess.STDOUT, cwd=str(home),
            env=codex.subprocess_env(codex_bin, codex_home=home / ".codex-home"),
        )

    print(f"[pharos evaluate] log: {log_path}")
    done = draft.is_file() and LAST_SECTION in (
        line.rstrip() for line in draft.read_text(encoding="utf-8").splitlines())
    if completed.returncode == 0 and done:
        out.parent.mkdir(exist_ok=True)
        os.replace(draft, out)                # same filesystem: appears whole or not at all
        print(f"[pharos evaluate] wrote: {out}")
        return 0
    why = (f"codex exited {completed.returncode}" if completed.returncode
           else "no draft" if not draft.is_file() else f"no {LAST_SECTION!r}")
    print(f"[pharos evaluate] not published ({why}); draft: {draft}")
    return completed.returncode or 1
