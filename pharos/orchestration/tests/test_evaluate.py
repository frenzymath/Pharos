"""Offline test for ``pharos evaluate``: a python stub stands in for codex."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pharos.execution import layout as L
from pharos.execution.scaffold import do_new
from pharos.orchestration import evaluate
from pharos.tests.util import env

_STUB = """#!/usr/bin/env python3
import json, os, re, sys
from pathlib import Path

prompt = sys.stdin.read()
with open(os.environ["STUB_ARGV_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": sys.argv, "prompt": prompt}) + "\\n")
print("CODEX_HOME=" + os.environ.get("CODEX_HOME", ""))
out = re.search(r"write (\\S+\\.md)", prompt).group(1)
sections = json.loads(os.environ["STUB_SECTIONS"])
Path(out).write_text("# Evaluation\\n" + "".join(h + "\\n" for h in sections))
sys.exit(int(os.environ.get("STUB_EXIT", "0")))
"""


def _evaluate(tmp: Path, sections, exit_code: int = 0) -> int:
    tmp.mkdir(exist_ok=True)
    contract = tmp / "worker.md"
    contract.write_text("# stub\n")
    (tmp / "skills").mkdir()
    stub = tmp / "codex_stub.py"
    stub.write_text(_STUB, encoding="utf-8")
    stub.chmod(0o755)
    with env(PHAROS_AGENTS_ROOT=str(tmp / "agents"), PHAROS_WORKER_CONTRACT=str(contract),
             PHAROS_WORKER_SKILLS=str(tmp / "skills"), PHAROS_VERIFY_URL=None,
             VERIFY_PORT=None, PHAROS_CODEX_BIN=str(stub), STUB_ARGV_LOG=str(tmp / "argv.log"),
             STUB_SECTIONS=json.dumps(list(sections)), STUB_EXIT=str(exit_code)):
        do_new("P", roles="xhigh:1")
        return evaluate.run("P", since="2026-10-29T08:00Z")


SECTIONS = ("## Routes", "## Project", "## Doubts", evaluate.LAST_SECTION)


def test_the_last_section_is_the_contracts():
    template = L.contract("evaluator").read_text(encoding="utf-8").split("```")[1]
    assert template.rstrip().splitlines()[-1] == evaluate.LAST_SECTION


def test_evaluate_fresh_session_publishes_a_complete_draft(tmp: Path):
    assert _evaluate(tmp, SECTIONS) == 0

    pdir = tmp / "agents" / "P"
    home = pdir / "evaluator"
    assert (home / "AGENTS.md").resolve().name == "evaluator.md"
    assert (home / ".agents" / "skills" / "assessing-genuine-mathematical-progress" / "SKILL.md").is_file()
    run = json.loads((tmp / "argv.log").read_text().splitlines()[0])
    assert "resume" not in run["argv"]
    assert "2026-10-29T08:00Z to " in run["prompt"]
    name = re.search(r"write drafts/(\S+\.md)", run["prompt"]).group(1)
    assert (pdir / "evaluations" / name).read_text().splitlines()[1:] == list(SECTIONS)
    assert not (home / "drafts" / name).exists()
    log = next((home / "logs").glob("*.log")).read_text()
    assert "CODEX_HOME=" + str(home / ".codex-home") in log


def test_evaluate_keeps_an_unfinished_or_failed_draft_out_of_evaluations(tmp: Path):
    # the last section is written only in the second phase
    assert _evaluate(tmp / "a", SECTIONS[:-1]) == 1
    assert _evaluate(tmp / "b", SECTIONS, exit_code=3) == 3
    for d in ("a", "b"):
        pdir = tmp / d / "agents" / "P"
        assert not list((pdir / "evaluations").glob("*.md"))
        assert len(list((pdir / "evaluator" / "drafts").glob("*.md"))) == 1
        assert list((pdir / "evaluator" / "logs").glob("*.log"))


def test_evaluate_runs_on_the_project_model(tmp: Path):
    with env(PHAROS_CODEX_MODEL="shell-model", PHAROS_WORKER_MODEL="project-model"):
        assert _evaluate(tmp, SECTIONS) == 0
    argv = json.loads((tmp / "argv.log").read_text().splitlines()[0])["argv"]
    assert argv[argv.index("--model") + 1] == "project-model"
