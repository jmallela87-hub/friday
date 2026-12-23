import pytest

from friday_engine import Control, parse_control


@pytest.mark.parametrize("text,expected", [
    ("pause", Control.PAUSE),
    ("Hey Friday, pause.", Control.PAUSE),
    ("resume", Control.RESUME),
    ("continue", Control.RESUME),
    ("Stop", Control.CANCEL),
    ("cancel", Control.CANCEL),
    ("never mind", Control.CANCEL),
])
def test_control_words(text, expected):
    assert parse_control(text) is expected


@pytest.mark.parametrize("text", [
    "stop the music and open mail",   # longer than a control word
    "don't stop",                     # negation is not a control word
    "pause the timer for ten minutes",
    "",
    "x" * 61,
])
def test_non_control_speech_is_ignored(text):
    assert parse_control(text) is None


@pytest.mark.parametrize("text,expected", [
    ("sleep", Control.SLEEP),
    ("Hey Friday, go to sleep", Control.SLEEP),
    ("disable friday", Control.DISABLE),
    ("Hey Friday, turn off", Control.DISABLE),
    ("repeat that", Control.REPEAT),
    ("confirm", Control.CONFIRM),
    ("yes", Control.CONFIRM),
    ("deny", Control.DENY),
    ("no", Control.DENY),
])
def test_voice_command_vocabulary(text, expected):
    assert parse_control(text) is expected


@pytest.mark.parametrize("text", [
    "no way, open the browser",   # longer than a control word
    "yes please delete everything",
    "disable the wifi",           # not the FRIDAY command
])
def test_extended_vocabulary_does_not_match_sentences(text):
    assert parse_control(text) is None
