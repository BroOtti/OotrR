"""Placement difficulty (``fill_hardness``): units without the game, a full plan with OOT_NUP."""
import _src_path  # noqa: F401
from collections import Counter
import copy
import os
import unittest

from oot_rando.archipelago import bridge
from oot_rando.logic import rando_options
from oot_rando.randomizer import full_randomizer
from oot_rando.randomizer.full_randomizer import FILL_HARDNESS, DetRandom, gating_profile, vname

NUP = os.environ.get('OOT_NUP')


def toy_sweep(placed, counts=None):
    """Toy world: a, b free; c needs hook; d needs hook and boots; e needs boots."""
    have = Counter(counts or {})
    rules = {'a': (), 'b': (), 'c': ('hook',), 'd': ('hook', 'boots'), 'e': ('boots',)}
    got = {vname(g) for g, need in rules.items() if all(have[i] for i in need)}
    return None, got, []


class Units(unittest.TestCase):
    def test_option_defaults_to_the_standard_fill_and_keeps_seed_identity(self):
        option = rando_options.BY_NAME['fill_hardness']
        self.assertEqual(option.default, 'easy')
        self.assertEqual([value for value, _, _ in option.values], ['easy', 'medium', 'hard'])
        self.assertEqual(set(FILL_HARDNESS), {'medium', 'hard'})
        values = rando_options.defaults()
        self.assertNotIn('fill_hardness', rando_options.recorded(values))
        self.assertIn('fill_hardness', rando_options.recorded(dict(values, fill_hardness='hard')))
        self.assertEqual(rando_options.stored_value({}, 'fill_hardness'), 'easy')
        for level in ('medium', 'hard'):
            rando_options.validate(dict(values, fill_hardness=level), supported_only=True)

    def test_not_an_archipelago_option(self):
        self.assertIn('fill_hardness', bridge.AP_SKIPPED)

    def test_weighted_choice_is_deterministic_and_proportional(self):
        first, second = DetRandom('w'), DetRandom('w')
        picks = [first.weighted('abc', [1, 1, 8]) for _ in range(400)]
        self.assertEqual(picks, [second.weighted('abc', [1, 1, 8]) for _ in range(400)])
        counts = Counter(picks)
        self.assertGreater(counts['c'], 5 * max(counts['a'], counts['b']))
        self.assertEqual({DetRandom('z').weighted('x', [3]) for _ in range(3)}, {'x'})

    def test_gating_profile(self):
        progression = ['hook', 'boots', 'boots']
        impact, requires = gating_profile(progression, list('abcde'), toy_sweep)
        self.assertEqual(impact, {'boots': 2, 'hook': 2})   # boots: d, e. hook: c, d
        self.assertEqual({g: requires[g] for g in 'abcde'}, {'a': 0, 'b': 0, 'c': 1, 'd': 2, 'e': 1})


@unittest.skipUnless(NUP, 'OOT_NUP not set')
class WithGame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from game_fixture import scan_world
        cls.scan = scan_world()

    def plan(self, key, **options):
        from oot_rando.logic.world import World
        _, groups, enemies, extra = copy.deepcopy(self.scan)
        values = dict(rando_options.preset('everything'), **options)
        return full_randomizer.plan(World(), values, groups, enemies, key, extra=extra)

    def test_easy_is_the_standard_fill(self):
        standard = self.plan('hardness-a')
        easy = self.plan('hardness-a', fill_hardness='easy')
        self.assertEqual(standard['placements'], easy['placements'])

    def test_every_level_gives_a_beatable_seed_with_every_location_reachable(self):
        for level in ('easy', 'medium', 'hard'):
            for key in ('hardness-a', 'hardness-b'):
                with self.subTest(level=level, key=key):
                    result = self.plan(key, fill_hardness=level)   # raises unless beatable and fully reachable
                    self.assertTrue(result['placements'])

    def test_same_seed_same_plan(self):
        self.assertEqual(self.plan('hardness-c', fill_hardness='hard')['placements'],
                         self.plan('hardness-c', fill_hardness='hard')['placements'])


if __name__ == '__main__':
    unittest.main()
