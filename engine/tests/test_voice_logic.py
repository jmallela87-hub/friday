"""Pure voice-side logic: state machine, wake gate, speech sanitizer, observation builder.

These tests run on any OS. They do not exercise a microphone, a wake-word model, an ASR engine,
TTS, Accessibility or ScreenCaptureKit. Those need a Mac and are listed as unverified."""

import pytest

from friday_engine.observation import AXElement, ScreenSnapshot, build_observation
from friday_engine.voice.speech import (
    BackendUnavailable, Transcript, UnavailableSpeaker, UnavailableTranscriber, sanitize_for_speech,
)
from friday_engine.voice.state import (
    Event, InvalidTransition, State, VoiceStateMachine, is_listening_state, wake_word_active,
)
from friday_engine.voice.wake import UnavailableDetector, WakeConfig, WakeGate, gate_with_detector


def run(machine, *events):
    for e in events:
        machine.apply(e)
    return machine.state


# ---------- state machine ----------

def test_full_voice_task_path_reaches_completed_after_speaking():
    m = VoiceStateMachine(clock=lambda: 0.0)
    final = run(m, Event.WAKE_WORD, Event.LISTENING_STARTED, Event.SPEECH_ENDED, Event.TRANSCRIPT_OK,
                Event.PLAN_REQUESTED, Event.PLAN_READY, Event.ACTION_SENT, Event.OBSERVED,
                Event.TASK_COMPLETE, Event.SPEAK_FINISHED)
    assert final is State.COMPLETED
    assert m.history[-1].after is State.COMPLETED


def test_confirmation_must_come_before_continuing():
    m = VoiceStateMachine()
    run(m, Event.WAKE_WORD, Event.LISTENING_STARTED, Event.SPEECH_ENDED, Event.TRANSCRIPT_OK,
        Event.PLAN_REQUESTED, Event.PLAN_READY, Event.CONFIRMATION_NEEDED)
    assert m.state is State.AWAITING_CONFIRMATION
    with pytest.raises(InvalidTransition):
        m.apply(Event.ACTION_SENT)  # an unconfirmed action may not be sent


def test_deny_cancels_the_pending_operation():
    m = VoiceStateMachine()
    run(m, Event.WAKE_WORD, Event.LISTENING_STARTED, Event.SPEECH_ENDED, Event.TRANSCRIPT_OK,
        Event.PLAN_REQUESTED, Event.PLAN_READY, Event.CONFIRMATION_NEEDED, Event.DENIED)
    assert m.state is State.CANCELLED


def test_confirm_without_pending_confirmation_is_refused():
    m = VoiceStateMachine()
    assert m.can(Event.CONFIRMED) is False
    with pytest.raises(InvalidTransition):
        m.apply(Event.CONFIRMED)


def test_pause_then_resume_returns_to_the_paused_state():
    m = VoiceStateMachine()
    run(m, Event.WAKE_WORD, Event.LISTENING_STARTED, Event.SPEECH_ENDED, Event.TRANSCRIPT_OK,
        Event.PLAN_REQUESTED, Event.PLAN_READY)
    assert m.state is State.WORKING
    m.apply(Event.PAUSE)
    assert m.state is State.PAUSED
    m.apply(Event.RESUME)
    assert m.state is State.WORKING


def test_pause_during_planning_resumes_into_planning():
    m = VoiceStateMachine()
    run(m, Event.WAKE_WORD, Event.LISTENING_STARTED, Event.SPEECH_ENDED, Event.TRANSCRIPT_OK,
        Event.PLAN_REQUESTED, Event.PAUSE, Event.RESUME)
    assert m.state is State.PLANNING


def test_cancel_works_while_paused():
    m = VoiceStateMachine()
    run(m, Event.WAKE_WORD, Event.LISTENING_STARTED, Event.SPEECH_ENDED, Event.TRANSCRIPT_OK,
        Event.PLAN_REQUESTED, Event.PAUSE)
    assert m.apply(Event.CANCEL) is State.CANCELLED


def test_sleep_is_refused_mid_task_but_allowed_when_idle():
    m = VoiceStateMachine()
    run(m, Event.WAKE_WORD, Event.LISTENING_STARTED, Event.SPEECH_ENDED, Event.TRANSCRIPT_OK,
        Event.PLAN_REQUESTED, Event.PLAN_READY)
    with pytest.raises(InvalidTransition):
        m.apply(Event.SLEEP)
    m2 = VoiceStateMachine()
    assert m2.apply(Event.SLEEP) is State.SLEEPING


def test_disable_applies_from_any_state_and_enable_returns_to_idle():
    m = VoiceStateMachine()
    run(m, Event.WAKE_WORD, Event.LISTENING_STARTED)
    assert m.apply(Event.DISABLE) is State.DISABLED
    assert m.apply(Event.ENABLE) is State.IDLE


def test_transcript_failure_goes_to_error_not_planning():
    m = VoiceStateMachine()
    run(m, Event.WAKE_WORD, Event.LISTENING_STARTED, Event.SPEECH_ENDED)
    assert m.apply(Event.TRANSCRIPT_FAILED) is State.ERROR


def test_listening_and_wake_states_are_the_only_mic_states():
    assert is_listening_state(State.LISTENING) and is_listening_state(State.WAKE_DETECTED)
    assert not is_listening_state(State.SLEEPING) and not is_listening_state(State.DISABLED)


def test_wake_word_runs_only_when_idle_or_sleeping_or_finished():
    assert wake_word_active(State.SLEEPING) and wake_word_active(State.IDLE)
    assert not wake_word_active(State.WORKING) and not wake_word_active(State.DISABLED)


def test_on_change_callback_reports_real_transitions():
    seen = []
    m = VoiceStateMachine(on_change=lambda b, a, e: seen.append((b, a, e)))
    m.apply(Event.WAKE_WORD)
    assert seen == [(State.IDLE, State.WAKE_DETECTED, Event.WAKE_WORD)]


# ---------- wake gate ----------

def test_unavailable_detector_never_activates_and_says_why():
    ok, reason = gate_with_detector(UnavailableDetector(), WakeConfig())
    assert ok is False and "wake-word model" in reason


def test_disabled_wake_word_never_activates():
    ok, reason = gate_with_detector(UnavailableDetector(), WakeConfig(enabled=False))
    assert ok is False and "turned off" in reason


def test_single_noisy_frame_does_not_activate():
    g = WakeGate(WakeConfig(frames_required=3, sensitivity=0.5))
    assert g.feed(0.99, 0.0) is False
    assert g.feed(0.1, 0.1) is False        # run broken
    assert g.feed(0.99, 0.2) is False


def test_consecutive_frames_activate_then_cooldown_suppresses_repeats():
    g = WakeGate(WakeConfig(frames_required=3, cooldown_s=3.0, sensitivity=0.5))
    results = [g.feed(0.95, t) for t in (0.0, 0.1, 0.2)]
    assert results == [False, False, True]
    assert g.feed(0.95, 0.3) is False       # cooldown
    assert g.feed(0.95, 0.4) is False
    assert g.feed(0.95, 0.5) is False


def test_sensitivity_moves_the_threshold():
    strict = WakeConfig(sensitivity=0.0)
    loose = WakeConfig(sensitivity=1.0)
    assert strict.threshold > loose.threshold
    assert loose.threshold == pytest.approx(0.5) and strict.threshold == pytest.approx(0.9)


@pytest.mark.parametrize("kwargs", [{"sensitivity": 1.5}, {"frames_required": 0}, {"cooldown_s": -1}])
def test_invalid_wake_configuration_is_rejected(kwargs):
    with pytest.raises(ValueError):
        WakeConfig(**kwargs)


# ---------- speech ----------

def test_unavailable_engines_raise_instead_of_returning_sample_text():
    with pytest.raises(BackendUnavailable):
        UnavailableTranscriber().transcribe(b"", 16000, "en-US")
    with pytest.raises(BackendUnavailable):
        UnavailableSpeaker().speak("hello", 1.0, None)


def test_low_confidence_or_empty_transcript_asks_to_repeat():
    assert Transcript("open mail", 0.4).needs_repeat is True
    assert Transcript("   ", 0.99).needs_repeat is True
    assert Transcript("open mail", 0.9).needs_repeat is False


@pytest.mark.parametrize("raw,must_not_contain", [
    ('Done. {"action": {"kind": "wait"}}', "action"),
    ("Opened Safari.\n```python\nimport os\n```", "import"),
    ("Saved.\nDEBUG: planner latency 900ms", "DEBUG"),
    ("Finished at /Users/jagan/Library/Caches/x/y", "/Users"),
    ("Traceback (most recent call last):\n  File \"x.py\", line 1", "Traceback"),
])
def test_speech_sanitizer_removes_internal_text(raw, must_not_contain):
    spoken = sanitize_for_speech(raw)
    assert must_not_contain not in spoken


def test_speech_sanitizer_keeps_plain_sentences_and_caps_length():
    assert sanitize_for_speech("I opened Safari.") == "I opened Safari."
    long = ("This is a sentence. " * 60)
    assert len(sanitize_for_speech(long)) <= 400
    assert sanitize_for_speech("{\"only\": \"json\"}") == ""


# ---------- observation ----------

def test_accessibility_granted_produces_structured_element_text():
    snap = ScreenSnapshot(
        app="Safari", window_title="Start Page", accessibility_granted=True,
        elements=[AXElement("AXButton", "Back", actions=("AXPress",), depth=1),
                  AXElement("AXTextField", "Address", value="apple.com", focused=True, depth=1)],
    )
    obs = build_observation(snap)
    assert "AXButton 'Back'" in obs.text and "focused" in obs.text
    assert obs.elements_total == 2 and obs.elements_shown == 2


def test_denied_accessibility_is_reported_not_hidden():
    obs = build_observation(ScreenSnapshot("Safari", "Start", accessibility_granted=False))
    assert "Accessibility is not granted" in obs.text
    assert "accessibility not granted" in obs.notes


def test_element_list_is_capped_and_marked_truncated():
    els = [AXElement("AXStaticText", f"item {i}", depth=i % 5) for i in range(200)]
    obs = build_observation(ScreenSnapshot("App", "W", True, els))
    assert obs.elements_shown == 60 and obs.elements_total == 200
    assert "element list truncated" in obs.notes


def test_screenshot_attached_only_for_vision_models():
    snap = ScreenSnapshot("App", "W", True, [], screenshot_jpeg=b"\xff\xd8jpeg", screen_recording_granted=True)
    assert build_observation(snap, model_has_vision=True).image == b"\xff\xd8jpeg"
    text_only = build_observation(snap, model_has_vision=False)
    assert text_only.image is None and "model is text-only" in text_only.notes[0]


def test_no_screenshot_without_screen_recording_permission():
    snap = ScreenSnapshot("App", "W", True, [], screenshot_jpeg=b"img", screen_recording_granted=False)
    obs = build_observation(snap, model_has_vision=True)
    assert obs.image is None and any("screen recording not granted" in n for n in obs.notes)


def test_fingerprint_changes_when_the_screen_changes():
    a = build_observation(ScreenSnapshot("Safari", "A", True, [AXElement("AXButton", "Back")]))
    b = build_observation(ScreenSnapshot("Safari", "A", True, [AXElement("AXButton", "Forward")]))
    assert a.fingerprint != b.fingerprint
    assert a.as_observation().fingerprint == a.fingerprint


def test_history_is_included_and_capped():
    obs = build_observation(ScreenSnapshot("App", "W", True, []), history=[f"step {i}" for i in range(20)])
    assert "step 19" in obs.text and "step 0" not in obs.text
