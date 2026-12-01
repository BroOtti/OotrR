import _src_path  # noqa: F401  (src on sys.path)
import unittest

from oot_rando.logic import rando_options
from oot_rando.patching import story_fixes as s
from oot_rando.patching.soul_adapter import murmur3


class BridgeOptionTest(unittest.TestCase):
    def test_values_supported(self):
        option = rando_options.BY_NAME['bridge']
        for value in ('vanilla', 'medallions', 'dungeons'):
            self.assertTrue(option.supported(value), value)
        self.assertFalse(option.supported('open'))
        self.assertEqual(option.default, 'vanilla')

    def test_vanilla_program_is_unchanged(self):
        medals = [[0, murmur3(n)] for n in s.BRIDGE_MEDALS] + [[3]]
        self.assertEqual(s._scene_programs()[s.BRIDGE_READY],
                         [[10, murmur3(s.BRIDGE_VANILLA)], *medals, [0, murmur3(s.BRIDGE_PLAYED)], [5], [3], [4]])

    def evaluate(self, program, held):
        stack = []
        for op, *arg in program:
            if op == 0:
                stack.append(arg[0] in held)
            elif op == 3:
                b, a = stack.pop(), stack.pop()
                stack.append(a and b)
            elif op == 5:
                stack.append(not stack.pop())
            else:
                raise AssertionError(op)
        return stack.pop()

    def test_strict_programs(self):
        medals = {murmur3(n) for n in s.BRIDGE_ALL_MEDALS}
        stones = {murmur3(s.STONE_FLAG_PREFIX + n) for n in s.STONE_SETS['all']}
        medallions = s._bridge_program('medallions')
        self.assertTrue(self.evaluate(medallions, medals))
        self.assertFalse(self.evaluate(medallions, medals - {murmur3('IsGet.Item_Medal_Light')}))
        self.assertFalse(self.evaluate(medallions, medals | {murmur3(s.BRIDGE_PLAYED)}))
        both = s._bridge_program('dungeons')
        self.assertTrue(self.evaluate(both, medals | stones))
        self.assertFalse(self.evaluate(both, medals))
        self.assertFalse(self.evaluate(both, stones))
        with self.assertRaises(ValueError):
            s._bridge_program('open')

    def test_logic_gates_the_castle(self):
        from collections import Counter
        from oot_rando.logic.rules import MEDALLIONS, STONES, Logic
        from oot_rando.logic.world import World
        world = World()
        base = ('Ocarina', 'Song of Time', 'Light Arrows', 'Hover Boots', 'Longshot', 'Progressive Hookshot', 'Bow',
                'Progressive Strength Upgrade', 'Zeldas Lullaby', 'Eponas Song', 'Suns Song', 'Sarias Song',
                'Song of Storms', 'Progressive Scale', 'Iron Boots', 'Megaton Hammer', 'Bomb Bag')

        def reaches(bridge, rewards):
            logic = Logic(world, {'bridge': bridge, 'open_forest': 'open', 'starting_age': 'adult',
                                  'open_door_of_time': True})
            state, _, _ = logic.sweep({}, logic.new_state(Counter(dict.fromkeys(base + tuple(rewards), 1))))
            return 'Ganons Castle Lobby' in state.reached['adult']
        self.assertTrue(reaches('vanilla', ('Shadow Medallion', 'Spirit Medallion')))
        self.assertFalse(reaches('vanilla', ('Shadow Medallion',)))
        self.assertTrue(reaches('medallions', MEDALLIONS))
        self.assertFalse(reaches('medallions', MEDALLIONS[:5]))
        self.assertFalse(reaches('dungeons', MEDALLIONS))
        self.assertTrue(reaches('dungeons', MEDALLIONS + STONES))


if __name__ == '__main__':
    unittest.main()
