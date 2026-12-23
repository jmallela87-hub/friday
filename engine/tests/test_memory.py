"""Local conversation memory. Linux-testable; file permissions are checked on POSIX."""

import json
import os
import stat

import pytest

from friday_engine.memory import MAX_TEXT, ConversationMemory


def _mem(tmp_path, **kw):
    return ConversationMemory(tmp_path / "memory.json", **kw)


def test_round_trip_survives_a_restart(tmp_path):
    m = _mem(tmp_path)
    m.add("user", "open Safari")
    m.add("friday", "Opened Safari.")
    again = _mem(tmp_path)
    assert [t.text for t in again.recent()] == ["open Safari", "Opened Safari."]
    assert again.as_context() == "User: open Safari\nFRIDAY: Opened Safari."


def test_oldest_turns_are_dropped_beyond_the_cap(tmp_path):
    m = _mem(tmp_path, max_turns=3)
    for i in range(5):
        m.add("user", f"command {i}")
    assert [t.text for t in m.recent()] == ["command 2", "command 3", "command 4"]
    assert len(_mem(tmp_path, max_turns=3)) == 3


def test_long_text_is_capped_and_whitespace_collapsed(tmp_path):
    m = _mem(tmp_path)
    m.add("user", "word   " * 300)
    assert len(m.recent()[0].text) <= MAX_TEXT
    assert "  " not in m.recent()[0].text


def test_empty_text_is_not_stored_and_bad_roles_are_refused(tmp_path):
    m = _mem(tmp_path)
    m.add("user", "   ")
    assert len(m) == 0
    with pytest.raises(ValueError):
        m.add("system", "should not be stored as a role")


@pytest.mark.skipif(os.name != "posix", reason="file modes are POSIX-only")
def test_file_is_owner_readable_only(tmp_path):
    m = _mem(tmp_path)
    m.add("user", "hello")
    mode = stat.S_IMODE(os.stat(tmp_path / "memory.json").st_mode)
    assert mode == 0o600


def test_corrupt_file_is_set_aside_not_loaded_and_not_overwritten_silently(tmp_path):
    path = tmp_path / "memory.json"
    path.write_text("{not json", encoding="utf-8")
    m = ConversationMemory(path)
    assert len(m) == 0
    assert m.load_error and "set aside" in m.load_error
    assert (tmp_path / "memory.json.corrupt").read_text(encoding="utf-8") == "{not json"


def test_wrong_shape_is_treated_as_corrupt(tmp_path):
    path = tmp_path / "memory.json"
    path.write_text(json.dumps([{"role": "system", "text": "x", "at": 1}]), encoding="utf-8")
    assert len(ConversationMemory(path)) == 0


def test_clear_removes_everything_including_the_file(tmp_path):
    m = _mem(tmp_path)
    m.add("user", "hello")
    m.clear()
    assert len(m) == 0 and not (tmp_path / "memory.json").exists()
    assert len(_mem(tmp_path)) == 0


def test_context_is_plain_text_without_json_or_debug_fields(tmp_path):
    m = _mem(tmp_path)
    m.add("user", "what time is it")
    ctx = m.as_context()
    assert "{" not in ctx and "at" not in ctx.split(":")[0]
