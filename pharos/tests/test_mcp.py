import pytest

from pharos._mcp import ToolError, tool_errors_as_text


def test_tool_errors_carry_their_text():
    def gm_add(kind: str) -> str:
        raise ValueError(f"kind {kind!r} requires explicit evidence")

    with pytest.raises(ToolError, match="ValueError: kind 'conclusion' requires explicit evidence"):
        tool_errors_as_text(gm_add)(kind="conclusion")


def test_tool_error_passes_through_and_results_are_unchanged():
    def fails() -> None:
        raise ToolError("as raised")

    with pytest.raises(ToolError, match="^as raised$"):
        tool_errors_as_text(fails)()
    assert tool_errors_as_text(lambda x: x + 1)(1) == 2
