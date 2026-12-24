"""Behavior at the boundaries between hardware fades."""

import json
from math import inf

import pytest

from custom_components.lightflow.engine import Demand, Layout, Track, plan, resolve
from custom_components.lightflow.lamp import Lamp

SCENE = Demand("dusk", "scene", Track(0, ((0, 0.2), (30, 0.8), (60, 0.2))))
TRIO = Layout(
    ["a", "b", "c"],
    {
        "a": {"end": 100 / 3},
        "b": {"start": 100 / 3, "end": 200 / 3},
        "c": {"start": 200 / 3},
    },
)


def test_hidden_motion_expires_and_scene_resumes_in_phase() -> None:
    motion = Demand("hall", "motion", 0.9, until=25)
    bell = Demand("bell", "notification", 1, 4500, until=27)
    active = [SCENE, motion, bell]
    hold = plan(24, active, limit=1)
    assert (hold.end, hold.color, hold.level) == (27, 4500, 1)
    resumed = resolve(27, active)
    assert resumed == resolve(27, [SCENE])
    assert resumed.level == pytest.approx(0.74)
    assert resumed.wake == 30
    # A late callback skips elapsed cycles and uses the remaining duration.
    assert plan(147, active, limit=2).end == 149


def test_boost_inherits_wrapping_hue_and_explicit_white_can_replace_it() -> None:
    hue = Track(0, ((0, (350, 50)), (10, (10, 100)), (20, (350, 50))))
    scene = Demand("sunset", "scene", 0.4, hue)
    motion = Demand("hall", "motion", 0.9, until=5)
    target = plan(0, [scene, motion])
    assert target.end == 5
    assert target.color == (0, 75)
    assert target.level == 0.9
    reading = Demand("reading", "manual", color=3200)
    frame = resolve(7, [scene, reading])
    assert (frame.level, frame.color, frame.wake) == (0.4, 3200, inf)
    assert resolve(7, [reading]).level == 0


def test_newer_off_beats_same_priority_and_blocks_hidden_animation_wakes() -> None:
    boost = Demand("hall", "motion", 0.9)
    off = Demand("quiet", "motion", 0)
    hue = Track(0, ((0, (0, 100)), (5, (120, 100)), (10, (0, 100))))
    frame = resolve(20, [SCENE, Demand("tint", "scene", color=hue), boost, off])
    assert (frame.level, frame.owner) == (0, "quiet")
    assert not frame.animated and frame.wake == inf


def test_finite_effect_reaches_last_target_before_expiry() -> None:
    pulse = Track(1000, ((0, 0.5), (0.4, 1), (0.8, 0.5)), loop=False)
    active = [SCENE, Demand("bell", "notification", pulse, until=1000.8)]
    rise = plan(1000, active)
    fade = plan(rise.end, active)
    assert (fade.end, fade.level) == (1000.8, 0.5)
    assert resolve(fade.end, active).owner == "dusk"


def test_staggered_fades_split_in_both_directions() -> None:
    boundaries = TRIO.boundaries(["a", "b", "c"])
    assert TRIO.members(0.5) == (255, 128, 0)
    first = plan(0, [SCENE], boundaries)
    assert first.end == pytest.approx(20 / 3)
    assert TRIO.members(first.level) == (255, 0, 0)
    second = plan(first.end, [SCENE], boundaries)
    assert second.end == pytest.approx(70 / 3)
    assert TRIO.members(second.level) == (255, 255, 0)
    descending = plan(30, [SCENE], boundaries)
    assert descending.end == pytest.approx(110 / 3)
    assert descending.level == pytest.approx(second.level)


def test_independent_ramp_and_cap_leave_other_dimmers_in_sync() -> None:
    layout = Layout(["a", "b"], {"b": {"start": 20, "end": 80, "maximum": 60}})
    assert layout.members(0.2) == (51, 0)
    assert layout.members(0.5) == (128, 76)
    assert layout.members(0.9) == (230, 153)


def test_restart_keeps_blackout_and_scene_phase_but_drops_leases_and_filters(
    breathe,
) -> None:
    lamp = Lamp()
    lamp.adopt(0.5, None)
    lamp.start_loop("dusk", "breathe", 100, breathe, keep_manual=False)
    lamp.apply("request", 115, "hall", brightness_pct=90)
    lamp.apply("inhibit", 116, "movie", sources=["scene"])
    lamp.apply("request", 117, "sleep", source="blackout")
    saved = json.loads(json.dumps(lamp.dump(now=118, wall_time=5000)))

    # Nine seconds pass across the restart, and the monotonic clock starts over.
    restored = Lamp()
    restored.restore(saved, now=2, wall_time=5009, adaptive=True, loop=breathe)
    assert resolve(2, restored.active(2)).owner == "sleep"
    restored.apply("release", 2, "sleep")
    resumed = resolve(2, restored.active(2))
    assert resumed.owner == "dusk"
    assert resumed.level == pytest.approx(0.74)


def test_script_retargets_from_inside_a_composite_plateau():
    lamp = Lamp()
    lamp.adopt(0, None)
    lamp.start_animation("show", lambda: None, "test/show", keep_manual=False)
    mapping = (Layout(["desk"], {"desk": {"start": 50}}), "desk")
    lamp.animate(0, 1, None, 10, mapping, initial_level=0)
    first = plan(0, lamp.active(0))
    assert (first.end, first.level) == (5, 0)
    # At t=2 the lamp is dark but the logical composite is already at 20%.
    lamp.animate(2, 1, None, 4, mapping)
    assert plan(2, lamp.active(2)).end == pytest.approx(3.5)
    assert resolve(4.75, lamp.active(4.75)).level == pytest.approx(0.5)
