from pathlib import Path

import pytest

from friday_engine import Action, ActionKind, PolicyConfig, SafetyPolicy, Verdict, parse_action


@pytest.fixture
def policy(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    return SafetyPolicy(PolicyConfig(allowed_roots=[root])), root


def act(raw):
    return parse_action(raw)


def test_unknown_command_is_denied(policy):
    p, _ = policy
    assert p.evaluate(act({"kind": "run_command", "command": ["curl", "x"]})).verdict is Verdict.DENY


def test_command_with_path_is_denied(policy):
    p, _ = policy
    assert p.evaluate(act({"kind": "run_command", "command": ["/bin/rm", "-rf", "x"]})).verdict is Verdict.DENY


@pytest.mark.parametrize("argv", [["git", "push"], ["git", "reset", "--hard"], ["git"]])
def test_only_read_only_git_is_allowed(policy, argv):
    p, _ = policy
    assert p.evaluate(act({"kind": "run_command", "command": argv})).verdict is Verdict.DENY


def test_read_only_git_and_ls_are_allowed(policy):
    p, _ = policy
    assert p.evaluate(act({"kind": "run_command", "command": ["git", "status"]})).verdict is Verdict.ALLOW
    assert p.evaluate(act({"kind": "run_command", "command": ["ls"]})).verdict is Verdict.ALLOW


def test_path_outside_scope_is_denied(policy, tmp_path):
    p, _ = policy
    assert p.evaluate(act({"kind": "read_file", "path": str(tmp_path / "secret.txt")})).verdict is Verdict.DENY


def test_dotdot_escape_is_denied(policy):
    p, root = policy
    escape = str(root / ".." / "outside.txt")
    assert p.evaluate(act({"kind": "read_file", "path": escape})).verdict is Verdict.DENY


def test_symlink_escape_is_denied(policy, tmp_path):
    p, root = policy
    target = tmp_path / "outside"
    target.mkdir()
    link = root / "link"
    link.symlink_to(target)
    assert p.evaluate(act({"kind": "read_file", "path": str(link / "x.txt")})).verdict is Verdict.DENY


def test_delete_inside_scope_needs_confirmation(policy):
    p, root = policy
    d = p.evaluate(act({"kind": "delete_file", "path": str(root / "a.txt")}))
    assert d.verdict is Verdict.CONFIRM


def test_read_inside_scope_is_allowed(policy):
    p, root = policy
    assert p.evaluate(act({"kind": "read_file", "path": str(root / "a.txt")})).verdict is Verdict.ALLOW


def test_app_not_on_allowlist_is_denied(policy):
    p, _ = policy
    assert p.evaluate(act({"kind": "open_app", "app": "Terminal Pro X"})).verdict is Verdict.DENY


def test_sensitive_text_needs_confirmation(policy):
    p, _ = policy
    d = p.evaluate(act({"kind": "type_text", "text": "my password is hunter2"}))
    assert d.verdict is Verdict.CONFIRM


def test_send_click_needs_confirmation(policy):
    p, _ = policy
    assert p.evaluate(act({"kind": "click_element", "target": "Send"})).verdict is Verdict.CONFIRM


def test_quit_shortcut_needs_confirmation(policy):
    p, _ = policy
    assert p.evaluate(act({"kind": "press_keys", "keys": "cmd+q"})).verdict is Verdict.CONFIRM


def test_routine_click_is_allowed(policy):
    p, _ = policy
    assert p.evaluate(act({"kind": "click_element", "target": "#4"})).verdict is Verdict.ALLOW


def test_no_roots_configured_denies_all_files(tmp_path):
    p = SafetyPolicy(PolicyConfig(allowed_roots=[]))
    assert p.evaluate(act({"kind": "read_file", "path": str(tmp_path / "a")})).verdict is Verdict.DENY


def test_policy_exception_fails_closed(policy, monkeypatch):
    p, _ = policy
    monkeypatch.setattr(p, "_evaluate", lambda a: 1 / 0)
    assert p.evaluate(act({"kind": "click_element", "target": "#1"})).verdict is Verdict.DENY
