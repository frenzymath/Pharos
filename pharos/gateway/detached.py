"""Run a submission in a session of its own, so its verdict outlives the caller.

A worker's round can end while one of its proofs is being verified: the agent
session ends and takes its tool processes with it (the gateway, or the tool
command). The verdict then reached nobody, and a correct proof was never written.
So ``fact_submit`` hands its work (the verification, then the fact and the
global-memory record) to a child process in a new session
(``python -m pharos.gateway.detached``) and waits for that child's answer. If the
caller dies first, the child still finishes and records the outcome, where the
worker's next round finds it.

``PHAROS_SUBMIT_DETACHED=0`` does the work in the calling process instead; the
test suite does so, to stub the verifier in-process.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any, Dict

# The tools whose work runs detached, and the gateway function doing it.
TOOLS = {"fact_submit": "_fact_submit"}


def enabled() -> bool:
    return os.environ.get("PHAROS_SUBMIT_DETACHED", "1") != "0"


def submit(tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """``tool``'s work on ``args``, done by a detached child (or here, when
    detaching is off); the child's result, or an error result."""
    from . import server
    if not enabled():
        return getattr(server, TOOLS[tool])(**args)
    try:
        child = subprocess.Popen([sys.executable, "-m", "pharos.gateway.detached"],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 start_new_session=True, text=True, encoding="utf-8")
        out, _ = child.communicate(json.dumps({"tool": tool, "args": args}))
    except OSError as exc:
        return {"accepted": False, "verdict": "error",
                "error": f"could not start the submission process: {exc}"}
    try:
        result = json.loads(out)
    except ValueError:
        result = None
    if not isinstance(result, dict):
        return {"accepted": False, "verdict": "error",
                "error": f"the submission process ended without a result "
                         f"(exit code {child.returncode})"}
    return result


def main() -> int:
    request = json.loads(sys.stdin.read())
    from . import server
    result = getattr(server, TOOLS[request["tool"]])(**request["args"])
    try:
        sys.stdout.write(json.dumps(result, ensure_ascii=False))
        sys.stdout.flush()
    except OSError:
        # The caller is gone; the outcome is recorded all the same. Point stdout
        # at /dev/null so the interpreter's final flush stays quiet.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return 0


if __name__ == "__main__":
    sys.exit(main())
