import unittest

from model import Demand, Loop, members, plan, resolve


class LightingTests(unittest.TestCase):
    def setUp(self):
        self.scene = Demand("scene", 20, Loop(0, ((0, .2), (30, .8), (60, .2))))
        self.motion = Demand("motion", 40, .9, until=25)
        self.bell = Demand("bell", 80, 1, 4500, until=27)

    def test_expired_motion_cannot_return(self):
        stack = [self.scene, self.motion, self.bell]
        self.assertEqual(resolve(24, stack, .5).wake, 25)
        self.assertEqual(resolve(25, stack, .5).owner, "bell")
        resumed = resolve(27, stack, .5)
        self.assertEqual(resumed, resolve(27, [self.scene], .5))
        self.assertAlmostEqual(resumed.level, .74)
        self.assertEqual(resumed.wake, 30)

    def test_inhibition_does_not_pause_ttl(self):
        stack = [self.scene, self.motion]
        self.assertEqual(resolve(19, stack, 1, {"motion"}).owner, "scene")
        self.assertEqual(resolve(20, stack, 1).owner, "motion")
        self.assertEqual(resolve(26, stack, 1).owner, "scene")

    def test_wrap_and_late_callback(self):
        self.assertEqual(self.scene.level.sample(120), (.2, 150))
        self.assertAlmostEqual(self.scene.level.sample(135)[0], .5)

    def test_level_and_white_are_independent(self):
        tint = Demand("tint", 40, kelvin=3200)
        self.assertEqual(resolve(20, [self.motion, tint], 0).kelvin, 3200)
        self.assertEqual(resolve(20, [self.motion], 0).kelvin, 2630)
        self.assertEqual(resolve(20, [self.motion], 1).kelvin, 4700)
        self.assertEqual(resolve(20, [tint], 1).level, 0)

    def test_explicit_off_and_ties(self):
        off = Demand("off", 40, 0)
        self.assertEqual(resolve(20, [self.motion, off], 1).level, 0)

    def test_stagger(self):
        self.assertEqual(members(.5, 3), (255, 128, 0))
        for step in range(101):
            bulbs = members(step / 100, 3)
            self.assertAlmostEqual(sum(bulbs), 765 * step / 100, delta=.501)

    def test_native_fade_splits_at_bulb_boundaries(self):
        first = plan(0, [self.scene], .5, 3)
        self.assertAlmostEqual(first.end, 20 / 3)
        self.assertEqual(first.brightness, (255, 0, 0))
        second = plan(first.end, [self.scene], .5, 3)
        self.assertAlmostEqual(second.end, 70 / 3)
        self.assertEqual(second.brightness, (255, 255, 0))
        self.assertAlmostEqual(plan(30, [self.scene], .5, 3).end, 110 / 3)

    def test_hold_until_expiry_then_resume(self):
        fade = plan(25, [self.scene, self.bell], 0, 3)
        self.assertEqual((fade.end, fade.kelvin, fade.brightness), (27, 4500, (255,) * 3))
        self.assertEqual(plan(27, [self.scene], 0, 3, limit=2).end, 29)
