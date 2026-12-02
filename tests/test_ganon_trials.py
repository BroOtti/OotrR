"""Ganon's Castle trials (``ganon_trials``, ``trials``, ``medallion_locked_trials``).

NUP-dependent tests need OOT_NUP.
"""
import _src_path  # noqa: F401  (src on sys.path)
import os
import unittest
from collections import Counter

from oot_rando.logic import rando_options
from oot_rando.patching import ganon_trials as g
from oot_rando.randomizer.full_randomizer import required_trials

NUP = os.environ.get('OOT_NUP')
BASE = ('Ocarina', 'Song of Time', 'Hover Boots', 'Longshot', 'Progressive Hookshot', 'Bow',
        'Progressive Strength Upgrade', 'Zeldas Lullaby', 'Eponas Song', 'Suns Song', 'Sarias Song',
        'Song of Storms', 'Progressive Scale', 'Iron Boots', 'Megaton Hammer', 'Bomb Bag',
        'Shadow Medallion', 'Spirit Medallion')


def options(**values):
    return rando_options.validate(dict(rando_options.defaults(), **values), supported_only=True)


class OptionsTest(unittest.TestCase):
    def test_values_supported_and_unrecorded(self):
        for value in ('set', 'skip', 'random'):
            options(ganon_trials=value)
        for count in range(7):
            options(trials=count)
        options(medallion_locked_trials=True)
        recorded = rando_options.recorded(rando_options.defaults())
        self.assertNotIn('ganon_trials', recorded)
        self.assertNotIn('medallion_locked_trials', recorded)
        self.assertIn('ganon_trials', rando_options.recorded(dict(rando_options.defaults(), ganon_trials='skip')))

    def test_ap_settings_unchanged_by_default(self):
        self.assertNotIn('medallion_locked_trials', rando_options.ap_settings(options(), True))
        self.assertTrue(rando_options.ap_settings(options(medallion_locked_trials=True), True)
                        ['medallion_locked_trials'])


class DrawTest(unittest.TestCase):
    def test_modes(self):
        self.assertEqual(required_trials(options(ganon_trials='skip'), 'k'), ())
        self.assertEqual(required_trials(options(), 'k'), g.TRIALS)
        self.assertEqual(required_trials(options(trials=0), 'k'), ())
        three = required_trials(options(trials=3), 'k')
        self.assertEqual(len(three), 3)
        self.assertEqual(three, tuple(t for t in g.TRIALS if t in three))
        self.assertEqual(three, required_trials(options(trials=3), 'k'))  # same key, same draw
        draws = {required_trials(options(trials=3), str(key)) for key in range(30)}
        self.assertGreater(len(draws), 3)

    def test_random_count(self):
        counts = {len(required_trials(options(ganon_trials='random'), str(key))) for key in range(80)}
        self.assertTrue(counts <= set(range(7)))
        self.assertGreater(len(counts), 3)
        # 'random' ignores the set number.
        self.assertEqual(required_trials(options(ganon_trials='random', trials=2), 'k'),
                         required_trials(options(ganon_trials='random', trials=5), 'k'))


class StartValuesTest(unittest.TestCase):
    def test_vanilla_writes_nothing(self):
        self.assertEqual(g.start_values(g.TRIALS), {})

    def test_skipped_trials_start_done(self):
        values = g.start_values(('Forest', 'Light'))
        self.assertEqual(values[g.BARRIER_COUNT], 2)
        self.assertEqual({k for k in values if k.startswith(g.BARRIER_FLAG)},
                         {g.BARRIER_FLAG + t for t in ('Fire', 'Water', 'Shadow', 'Spirit')})
        self.assertNotIn(g.ALL_CLEAR, values)
        self.assertNotIn(g.ALL_CLEAR_CUTSCENE, values)

    def test_skip_opens_the_tower(self):
        values = g.start_values(())
        self.assertEqual(values[g.BARRIER_COUNT], 0)
        self.assertIs(values[g.ALL_CLEAR], True)
        self.assertIs(values[g.ALL_CLEAR_CUTSCENE], True)  # the tower elevator waits for it
        self.assertEqual(sum(1 for k in values if k.startswith(g.BARRIER_FLAG)), 6)
        with self.assertRaises(ValueError):
            g.start_values(('Ice',))


class LogicTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from oot_rando.logic.world import World
        cls.world = World()

    def reached(self, settings, items):
        from oot_rando.logic.rules import Logic
        logic = Logic(self.world, dict({'open_forest': 'open', 'starting_age': 'adult', 'open_door_of_time': True},
                                       **settings))
        state, _, _ = logic.sweep({}, logic.new_state(Counter(dict.fromkeys(BASE + tuple(items), 1))))
        return state.reached['adult']

    def test_required_trials(self):
        # No Light Arrows: no trial can be completed.
        self.assertIn('Ganons Castle Tower', self.reached({'required_trials': []}, ()))
        self.assertNotIn('Ganons Castle Tower', self.reached({'required_trials': ['Water']}, ()))
        self.assertNotIn('Ganons Castle Tower', self.reached({}, ()))
        with self.assertRaises(ValueError):
            self.reached({'required_trials': ['Ice']}, ())

    def test_medallion_locks(self):
        self.assertIn('Ganons Castle Forest Trial', self.reached({}, ()))
        locked = {'medallion_locked_trials': True}
        self.assertNotIn('Ganons Castle Forest Trial', self.reached(locked, ()))
        self.assertIn('Ganons Castle Shadow Trial', self.reached(locked, ()))
        self.assertIn('Ganons Castle Forest Trial', self.reached(locked, ('Forest Medallion',)))
        self.assertNotIn('Ganons Castle Light Trial', self.reached(locked, ('Golden Gauntlets',)))


@unittest.skipUnless(NUP, 'OOT_NUP not set')
class GameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from oot_rando.formats.inspect_nup import Nup
        from oot_rando.formats.inspect_resources import dictionaries, decompress
        cls.nup = Nup(NUP)
        cls.d = dictionaries(cls.nup)
        cls.read = lambda self, path: decompress(self.nup.read(self.nup.latest('romfs/' + path)), self.d)

    @classmethod
    def tearDownClass(cls):
        cls.nup.stream.close()

    def records(self):
        from oot_rando.formats.inspect_resources import Byml
        from oot_rando.patching.chest_flags import EVENT_SETTINGS
        rows = {row['__RowId']: row for row in Byml(self.read(EVENT_SETTINGS)).root}
        return g.door_records(Byml(self.read(g.MAP)).root, rows), rows

    def test_start_values_are_saved_flags(self):
        from oot_rando.patching.key_adapter import check_start_values
        from oot_rando.patching.soul_adapter import GAMEDATA
        gamedata = self.read(GAMEDATA)
        check_start_values(gamedata, g.start_values(()))
        check_start_values(gamedata, {g.MEDAL_FLAG + t: True for t in g.TRIALS})

    def test_cutscene_flag_drives_the_elevator(self):
        # The tower elevator's area and the barrier's pots wait for the cutscene flag.
        for module in ('e183', '75af'):
            raw = self.nup.read(self.nup.latest(
                f'romfs/Logic/InsideGanonCastle_Level_Room_01_Prefab_{module}.logic.module.ainb'))
            self.assertIn(g.ALL_CLEAR_CUTSCENE.encode(), raw)
        self.assertIn(b'Obj_InsideGanonCastle_ElevatedFloor_A_01', self.nup.read(self.nup.latest(
            'romfs/Logic/InsideGanonCastle_Level_Room_01_Prefab_e183.logic.module.ainb')))

    def test_doors_and_entries(self):
        from oot_rando.formats.byml_writer import patch_strings
        from oot_rando.formats.evfl_tools import parse_flow
        from oot_rando.formats.inspect_resources import Byml
        from oot_rando.patching import chest_flags
        records, rows = self.records()
        self.assertEqual([r['trial'] for r in records], list(g.TRIALS))
        self.assertEqual({r['flow'] for r in records}, {'Event/EventFlow/Common_Dungeon_OpenShutterMove.bfevfl.zs'})
        # The lobby doors: in room 1, around the tower barrier (not the trials' last doors).
        from oot_rando.formats.inspect_resources import Byml as B
        actors = B(self.read(g.MAP)).root['Actors']
        barrier = next(a for a in actors if a.get('Gyaml') == 'Obj_GanonCastle_Barrier_A_01')['Translate']
        for record in records:
            door = actors[record['index']]
            self.assertIsNone(record['before'])
            distance = ((door['Translate'][0] - barrier[0]) ** 2 + (door['Translate'][2] - barrier[2]) ** 2) ** .5
            self.assertAlmostEqual(distance, 33, delta=2, msg=record['trial'])
        patched = Byml(patch_strings(self.read(g.MAP), g.map_edits(records))).root
        for record in records:
            self.assertEqual(patched['Actors'][record['index']]['Dynamic']['NomralEvent'], record['event'])
        for path, flow_records in g.by_flow(records).items():
            chart = parse_flow(g.add_entries(self.read(path), flow_records)).flowchart
            entries = {e.name: e for e in chart.entry_points}
            for record in flow_records:
                check = entries[record['event']].main_event.v
                self.assertEqual(dict(check.data.params.data), {'GameDataName': record['flag'], 'Index': -1})
                self.assertEqual(set(check.data.cases), {0})
                self.assertEqual(check.data.cases[0].v.data.entry_point_name, record['entry'])
        added = {row['__RowId']: row for row in Byml(chest_flags.add_rows(self.read(chest_flags.EVENT_SETTINGS),
                                                                         records)).root}
        for record in records:
            self.assertEqual(added[record['event']]['EntryPointName'], record['event'])
            self.assertEqual(added[record['event']]['FlowchartFileName'], rows[record['base']]['FlowchartFileName'])


if __name__ == '__main__':
    unittest.main()
