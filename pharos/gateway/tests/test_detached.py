"""fact_submit's verdict outlives its caller (pharos.gateway.detached)."""

from __future__ import annotations

import http.server
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from pharos.gateway import server

_REPO = Path(__file__).resolve().parents[3]


class _Verifier:
    """A verify service that answers ``verdict`` once ``release`` is set."""

    def __init__(self, verdict: str, status: int = 200) -> None:
        self.got = threading.Event()
        self.release = threading.Event()
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.got.set()
                outer.release.wait(60)
                if status != 200:
                    self.send_error(status)
                    return
                body = json.dumps({"verdict": verdict,
                                   "repair_hints": "fix step 2" if verdict == "wrong" else "",
                                   "verification_report": "checked", "run_id": "R1"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/verify"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.release.set()
        self.srv.shutdown()
        self.srv.server_close()


def _env(project: Path, url: str) -> dict:
    return {**os.environ, "PHAROS_SUBMIT_DETACHED": "1", "PHAROS_ROLE": "worker",
            "PHAROS_AUTHOR": "w1", "PHAROS_PROJECT_DIR": str(project),
            "PHAROS_VERIFY_URL": url, "PHAROS_PROBLEM_ID": "P",
            "PYTHONPATH": str(_REPO) + os.pathsep + os.environ.get("PYTHONPATH", "")}


def _records(project: Path) -> list:
    path = project / "global_memory" / "verification.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _wait_for(cond, timeout: float = 30.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


def _killed_caller(verdict: str, *, status: int = 200, block_fact_write: bool = False):
    """Submit from a caller process, kill its whole process group while the
    proof is being verified (as the end of an agent session does), then let the
    verdict come back. Yields the project dir after the outcome is recorded."""
    v = _Verifier(verdict, status)
    with tempfile.TemporaryDirectory() as d:
        project = Path(d)
        try:
            caller = subprocess.Popen(
                [sys.executable, "-c",
                 "from pharos.gateway import server; "
                 "print(server.fact_submit(statement='S(n)=n^2', proof='induction'))"],
                env=_env(project, v.url), cwd=str(_REPO), start_new_session=True,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            assert v.got.wait(30), "the submission never reached the verifier"
            os.killpg(caller.pid, signal.SIGKILL)
            caller.wait(10)
            if block_fact_write:
                # A regular file prevents the child from creating the facts directory.
                (project / "fact_graph").mkdir(exist_ok=True)
                (project / "fact_graph" / "facts").touch()
            v.release.set()
            assert _wait_for(lambda: _records(project)), "no verification record"
            yield project
        finally:
            v.close()


def test_correct_verdict_is_written_after_the_caller_dies():
    for project in _killed_caller("correct"):
        rec = _records(project)
        assert len(rec) == 1 and rec[0]["verdict"] == "correct" and rec[0]["author"] == "w1"
        facts = list((project / "fact_graph" / "facts").glob("*.md"))
        assert [f.stem for f in facts] == [rec[0]["fact_id"]]
        assert "S(n)=n^2" in facts[0].read_text()


def test_wrong_verdict_is_recorded_after_the_caller_dies():
    for project in _killed_caller("wrong"):
        rec = _records(project)
        assert len(rec) == 1 and rec[0]["verdict"] == "wrong"
        assert rec[0]["evidence"] == "fix step 2"
        assert not (project / "fact_graph" / "facts").exists()


def test_verifier_error_is_recorded_after_the_caller_dies():
    for project in _killed_caller("", status=503):
        record, = _records(project)
        assert record["verdict"] == "error" and "503" in record["evidence"]
        assert record["fact_id"] is None


def test_fact_write_failure_is_recorded_after_the_caller_dies():
    for project in _killed_caller("correct", block_fact_write=True):
        record, = _records(project)
        assert record["verdict"] == "correct" and record["write_error"]
        assert record["fact_id"] is None


@pytest.mark.parametrize("verdict", ["correct", "wrong"])
def test_a_live_caller_gets_the_detached_result(verdict, monkeypatch):
    # Fail if executing the child with -m imports detached before it runs.
    monkeypatch.setenv("PYTHONWARNINGS", "error::RuntimeWarning")
    v = _Verifier(verdict)
    v.release.set()
    saved = dict(os.environ)
    with tempfile.TemporaryDirectory() as d:
        project = Path(d)
        try:
            os.environ.update(_env(project, v.url))
            res = server.fact_submit(statement="T", proof="p")
        finally:
            os.environ.clear()
            os.environ.update(saved)
            v.close()
        if verdict == "correct":
            assert res["accepted"] is True and res["fact_id"]
            assert (project / "fact_graph" / "facts" / f"{res['fact_id']}.md").exists()
        else:
            assert res["accepted"] is False and res["verdict"] == "wrong"
            assert res["repair_hints"] == "fix step 2"
            assert res["verification_report"] == "checked"


def test_a_child_without_a_result_is_an_error():
    saved = dict(os.environ)
    try:
        os.environ["PHAROS_SUBMIT_DETACHED"] = "1"
        os.environ["PHAROS_PROJECT_DIR"] = ""     # the child fails before any verdict
        os.environ.pop("PHAROS_VERIFY_URL", None)
        res = server.fact_submit(statement="T", proof="p")
    finally:
        os.environ.clear()
        os.environ.update(saved)
    assert res["accepted"] is False and res["verdict"] == "error"
    assert "submission process ended without a result (exit code 1)" in res["error"]


def test_submission_process_cannot_start(monkeypatch):
    monkeypatch.setenv("PHAROS_SUBMIT_DETACHED", "1")
    with patch("subprocess.Popen", side_effect=OSError("too many open files")):
        res = server.fact_submit(statement="T", proof="p")
    assert res["accepted"] is False and res["verdict"] == "error"
    assert "could not start the submission process: too many open files" in res["error"]
