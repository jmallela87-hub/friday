import pytest

from friday_engine import ActionError, ActionKind, parse_action


def test_valid_click_parses():
    a = parse_action({"kind": "click_element", "target": "#12"})
    assert a.kind is ActionKind.CLICK_ELEMENT


@pytest.mark.parametrize("raw", [
    "click #12",                                   # not an object
    {"target": "#12"},                             # no kind
    {"kind": "run_shell", "command": "rm -rf /"},  # unknown kind
    {"kind": "click_element"},                     # missing field
    {"kind": "click_element", "target": 12},       # wrong type
    {"kind": "click_element", "target": "#1", "extra": 1},  # unexpected field
    {"kind": "scroll", "direction": "left", "amount": 2},
    {"kind": "scroll", "direction": "down", "amount": True},  # bool is not int
    {"kind": "wait", "seconds": 60},
    {"kind": "run_command", "command": []},
    {"kind": "run_command", "command": ["ls", 3]},
    {"kind": "type_text", "text": "x" * 4001},
])
def test_malformed_actions_are_rejected(raw):
    with pytest.raises(ActionError):
        parse_action(raw)
