from unittest.mock import MagicMock

import pytest

from create_dlthub_workspace import prompts, strings
from create_dlthub_workspace.config import AGENTS, RECOMMENDED
from create_dlthub_workspace.prompts import RECOMMENDED_SUFFIX, _echo_selection, choose_agent, confirm


@pytest.fixture
def select(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock(return_value=0)
    monkeypatch.setattr(prompts.beaupy, "select", mock)
    return mock


def test_echo_selection_prints_the_value_with_a_tick(render) -> None:
    _, output = render(lambda: _echo_selection("claude"))
    assert "claude" in output
    assert "●" in output


def test_choose_agent_returns_the_selected_agent(select: MagicMock, render) -> None:
    agent, output = render(choose_agent)

    assert agent == AGENTS[0]
    options = select.call_args.args[0]
    assert RECOMMENDED_SUFFIX in next(option for option in options if RECOMMENDED.agent in option)
    assert select.call_args.kwargs["cursor_index"] == list(AGENTS).index(RECOMMENDED.agent)
    assert strings.PROMPT_AGENT_LEAD_SETUP in " ".join(output.split())


@pytest.mark.parametrize(
    "recommended, selected, expected_options, expected",
    [
        pytest.param(True, f"Yes{RECOMMENDED_SUFFIX}", [f"Yes{RECOMMENDED_SUFFIX}", "No"], True, id="recommended-yes"),
        pytest.param(None, "No", ["Yes", "No"], False, id="no"),
        pytest.param(None, "Yes", ["Yes", "No"], True, id="unbadged-yes"),
    ],
)
def test_confirm(
    select: MagicMock, recommended: bool | None, selected: str, expected_options: list[str], expected: bool
) -> None:
    select.return_value = selected
    assert confirm("Install?", recommended=recommended) is expected
    assert select.call_args.args[0] == expected_options
