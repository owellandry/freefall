import pytest

from freefall.app import GO, LIVE, PREVIEW, desktop_args, launch
from freefall.cli import build_parser, cmd_run
from freefall.config import ConfigError


def test_app_entry():
    assert build_parser().parse_args(["app"]).func is launch


@pytest.mark.parametrize("mode", [LIVE, PREVIEW])
def test_desktop_preserves_consent(mode):
    args = desktop_args(mode, "openrouter:vendor/model", "--yes-live")
    assert args.func is cmd_run
    assert args.live == (mode == LIVE)
    assert not args.yes_live and not args.accept_whole_screen and not args.no_tap
    assert args.decider == "local" and args.text == "--yes-live"


@pytest.mark.parametrize("mode", [GO, LIVE, PREVIEW])
def test_go_cannot_start_drive(mode):
    with pytest.raises(ConfigError):
        desktop_args(mode, "opencode-go:deepseek-v4.1-flash", "task")
