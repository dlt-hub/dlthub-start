from unittest.mock import MagicMock

import pytest

from create_dlthub_workspace import prompts, strings
from create_dlthub_workspace.prompts import RECOMMENDED_SUFFIX, _echo_selection, choose_agent, confirm
from create_dlthub_workspace.samples import SAMPLE_SHOP, SNOWFLAKE_JAFFLE_SHOP, Sample


@pytest.fixture
def select(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock(return_value=0)
    monkeypatch.setattr(prompts.beaupy, "select", mock)
    return mock


def test_echo_selection_prints_the_value_with_a_tick(render) -> None:
    _, output = render(lambda: _echo_selection("claude"))
    assert "claude" in output
    assert "●" in output


@pytest.mark.parametrize(
    "sample, recommended, headline",
    [
        pytest.param(
            SAMPLE_SHOP,
            "claude",
            "Claude/Codex/Cursor/Cortex-native dlt pipeline building with dltHub platform",
            id="default",
        ),
        pytest.param(
            SNOWFLAKE_JAFFLE_SHOP,
            "cortex",
            "Cortex/Claude-native dlt pipeline building with dltHub on Snowflake",
            id="snowflake",
        ),
    ],
)
def test_choose_agent_offers_the_agents_of_the_sample(
    select: MagicMock, render, sample: Sample, recommended: str, headline: str
) -> None:
    agent, output = render(lambda: choose_agent(sample))

    assert agent == sample.agents[0]
    options = select.call_args.args[0]
    assert len(options) == len(sample.agents)
    assert [RECOMMENDED_SUFFIX in option for option in options] == [name == recommended for name in sample.agents]
    assert select.call_args.kwargs["cursor_index"] == sample.agents.index(recommended)
    output = " ".join(output.split())
    assert headline in output
    assert strings.PROMPT_AGENT_LEAD_SETUP in output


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
