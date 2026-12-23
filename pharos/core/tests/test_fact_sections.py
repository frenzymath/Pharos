"""Fact field boundaries must not discard internal Markdown headings."""

import pytest

from pharos.core.factgraph import parse_frontmatter, section_of, serialize_fact, statement_of
from pharos.core.schema import Fact


@pytest.mark.parametrize("statement,proof,intuition", [
    ("S", "P", ""),
    ("S", "P", "I"),
    ("## Hypotheses\nS\n## Conclusion\nT", "P", ""),
    ("S", "## Step 1\nP\n## Step 2\nQ", ""),
    ("S", "P\n## Last step\nQ", "I\n## Motivation\nR"),
    ("S", "# Title\nP\n### Substep\nQ", ""),
    ("S", "P\n## proof of a lemma\nQ\n## statement details\nR", ""),
    ("S", "P\n```text\n## nonreserved heading\n```\nQ", ""),
    # A proof that states and proves its own lemma under the same headings.
    ("S", "P\n## Statement\nL\n## Proof\nQ", ""),
    ("S", "P\n## Statement\nL\n## Proof\nQ", "I"),
    ("S", "P\n## Intuition\nQ\n## Proof\nR", "I"),
    # A proof that contains an intuition section, with no separate intuition field.
    ("S", "P\n## Intuition\nQ", ""),
    # The last lowercase intuition heading is the actual intuition field.
    ("S", "P\n## intuition\nQ", "I"),
    # A proof that begins with its own heading.
    ("S", "## Proof\nP", "I"),
    # An embedded lemma that uses lowercase headings.
    ("S", "P\n## statement\nL\n## proof\nQ", "I")
])
def test_fields_roundtrip_with_internal_headings(statement, proof, intuition):
    raw = serialize_fact(Fact(
        fact_id="fixture", problem_id="fixture", author="fixture",
        predecessors=["parent"], statement=statement, proof=proof,
        intuition=intuition, glossary_introduces={"term": "meaning"},
    ))
    assert section_of(raw, "statement") == statement
    assert section_of(raw, "proof") == proof
    assert section_of(raw, "intuition") == intuition
    assert section_of(raw, "missing") == ""
    assert parse_frontmatter(raw)["predecessors"] == ["parent"]


def test_field_delimiters_preserve_case_and_whitespace_compatibility():
    raw = "  ## STATEMENT  \n S \n ## PROOF \n P\n## Internal\nQ\n ## INTUITION \n I "
    assert section_of(raw, "statement") == "S"
    assert section_of(raw, "proof") == "P\n## Internal\nQ"
    assert section_of(raw, "intuition") == "I"


def test_statement_snippet_includes_internal_headings():
    raw = "## statement\nFirst.\n## Hypothesis\nLast.\n## proof\nP"
    assert statement_of(raw) == "First. ## Hypothesis Last."


def test_uppercase_delimiters_keep_inner_headings_in_order():
    raw = "## STATEMENT\nS\n## PROOF\nP\n## Proof\nQ\n## INTUITION\nI"
    assert section_of(raw, "statement") == "S"
    assert section_of(raw, "proof") == "P\n## Proof\nQ"
    assert section_of(raw, "intuition") == "I"


def test_missing_fields_read_as_empty():
    assert section_of("## statement\nS", "proof") == ""
    assert section_of("## statement\nS", "intuition") == ""
    assert section_of("no fields", "statement") == ""
