"""Non-fading members only follow steady requests and manual transitions."""

import json

import pytest

from custom_components.lightflow.engine import resolve
from custom_components.lightflow.lamp import Lamp


def test_scene_holds_dashboard_setting_below_motion_and_across_reload():
    lamp = Lamp()
    lamp.adopt(0, None)
    lamp.manual(0, level=0.3, color=(30, 80))
    lamp.start_animation("scene", lambda: None, "breathe", 1, keep_manual=False)
    lamp.apply("request", 2, "motion", brightness_pct=90, ttl=5)
    lamp.start_animation("evening", lambda: None, "breathe", 3, keep_manual=False)
    assert resolve(3, lamp.steady(lamp.active(3))).level == 0.9

    frame = resolve(7, lamp.steady(lamp.active(7)))
    assert (frame.level, frame.color) == (0.3, (30, 80))
    lamp.manual(8, level=0)
    saved = json.loads(json.dumps(lamp.dump()))
    lamp = Lamp()
    lamp.restore(saved, adaptive=True)
    lamp.start_animation(
        "evening", lambda: None, "breathe", saved["scene"]["start"], keep_manual=True
    )
    assert resolve(0, lamp.steady(lamp.active(0))).level == 0
    lamp.manual(1)
    frame = resolve(1, lamp.steady(lamp.active(1)))
    assert (frame.level, frame.color) == (0.3, (30, 80))
    lamp.apply("release", 2, "evening")
    assert resolve(2, lamp.steady(lamp.active(2))).level == 0


def test_manual_fade_during_pulse_starts_at_steady_level():
    lamp = Lamp()
    lamp.adopt(0.2, None)
    lamp.apply("play", 0, "doorbell", preset="warm_double_pulse")
    lamp.manual(0.4, level=1, transition=10)  # Pulse is already at full brightness.
    assert resolve(0.4, lamp.steady(lamp.active(0.4))).level == 0.2
    # A new scene should not bring the crossing forward to the manual target.
    lamp.start_animation("scene", lambda: None, "breathe", 2, keep_manual=False)
    assert resolve(5.4, lamp.steady(lamp.active(5.4))).level == pytest.approx(0.6)
