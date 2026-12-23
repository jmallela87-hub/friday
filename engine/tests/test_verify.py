from friday_engine.task import Observation
from friday_engine.verify import TextVerifier

OBS = Observation(text="Note saved. Title: Groceries", fingerprint="f")


def test_contains_and_absent_pass_when_literally_true():
    v = TextVerifier()
    assert v.check({"text_contains": "saved"}, OBS)
    assert v.check({"text_absent": "Unsaved"}, OBS)
    assert v.check({"text_contains": "Groceries", "text_absent": "Error"}, OBS)


def test_missing_text_fails():
    assert not TextVerifier().check({"text_contains": "Dropbox"}, OBS)


def test_empty_or_unknown_expectations_fail_closed():
    v = TextVerifier()
    assert not v.check({}, OBS)
    assert not v.check({"regex": ".*"}, OBS)
    assert not v.check({"text_contains": ""}, OBS)
    assert not v.check({"text_contains": 5}, OBS)
    assert not v.check("saved", OBS)
