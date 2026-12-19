"""Shared temporary-directory fixture."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

# Tests stub the verifier in-process, which a detached submission process would
# not see (pharos.gateway.detached); its own tests turn detaching back on.
os.environ["PHAROS_SUBMIT_DETACHED"] = "0"


@pytest.fixture
def tmp():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)
