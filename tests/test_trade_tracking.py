"""The tracker reads the trade quest items, masks, beans and filled bottles from the save, when
the save has their IsGet flags (tracking_metadata.TRADE_ACTORS)."""
import _src_path  # noqa: F401  (src on sys.path)
import unittest
from unittest import mock

from oot_rando.game import tracking_metadata as tm


class TradeTrackingTests(unittest.TestCase):
    def build(self, actors):
        schema = {'Data': {'Bool': [{'Hash': tm.murmur3('IsGet.' + a), 'SaveFileIndex': 0} for a in actors]}}

        def read_raw(path):
            if path == tm.GAMEDATA:
                return b''                        # the fake Byml below gives the schema
            raise FileNotFoundError(path)
        with mock.patch.object(tm, 'Byml', lambda raw: mock.Mock(root=schema)), \
                mock.patch.object(tm, 'read_raw', read_raw, create=True):
            return tm.build_tracking('seed', [], None, read_raw)['inventory']

    def test_trade_items_with_a_flag_are_read(self):
        items = {rule['item'] for rule in self.build(['Item_PoacherSaw', 'Armor_Child_Mask_Truth', 'Item_ClaimCheck', 'Item_OddPowder'])}
        self.assertEqual(items, {'Poachers Saw', 'Mask of Truth', 'Claim Check', 'Odd Potion'})

    def test_a_name_the_save_lacks_costs_nothing(self):
        self.assertEqual(self.build([]), [])

    def test_names_are_the_logics(self):
        from oot_rando.logic.world import World
        known = set(World().item_table)
        self.assertLessEqual(set(tm.TRADE_ACTORS.values()), known)


class MissingActorTests(unittest.TestCase):
    def test_an_unknown_actor_never_stops_the_seed(self):
        schema = {'Data': {'Bool': [{'Hash': tm.murmur3('IsGet.Item_CojiroCucco'), 'SaveFileIndex': 0}]}}

        def read_raw(path):
            if path == tm.GAMEDATA:
                return b''
            if 'Cojiro' in str(path):
                raise RuntimeError('no such file in the game')     # whatever the reader raises
            raise FileNotFoundError(path)
        with mock.patch.object(tm, 'Byml', lambda raw: mock.Mock(root=schema)):
            inventory = tm.build_tracking('seed', [], None, read_raw)['inventory']
        self.assertEqual([rule['item'] for rule in inventory], ['Cojiro'])


class LensTests(unittest.TestCase):
    def test_the_lens_is_read_from_armor_glasstruth(self):
        schema = {'Data': {'Bool': [{'Hash': tm.murmur3('IsGet.Armor_GlassTruth'), 'SaveFileIndex': 0}]}}

        def read_raw(path):
            if path == tm.GAMEDATA:
                return b''
            raise FileNotFoundError(path)
        with mock.patch.object(tm, 'Byml', lambda raw: mock.Mock(root=schema)):
            inventory = tm.build_tracking('seed', [], None, read_raw)['inventory']
        self.assertIn('Lens of Truth', [rule['item'] for rule in inventory])


class WornItemTests(unittest.TestCase):
    def build(self, actors):
        schema = {'Data': {'Bool': [{'Hash': tm.murmur3('IsGet.' + a), 'SaveFileIndex': 0} for a in actors]}}

        def read_raw(path):
            if path == tm.GAMEDATA:
                return b''
            raise FileNotFoundError(path)
        with mock.patch.object(tm, 'Byml', lambda raw: mock.Mock(root=schema)):
            return tm.build_tracking('seed', [], None, read_raw)['inventory']

    def test_strength_levels_and_tunics(self):
        rules = {(r['item'], r['count']) for r in self.build(
            ['Armor_Child_Gauntlet_Goron', 'Armor_Adult_Gauntlet_Silver', 'Armor_Adult_Gauntlet_Gold',
             'Armor_Adult_Goron', 'Armor_Adult_Zora', 'Item_Bottle_Fish', 'Item_Melody_ScarecrowSong'])}
        self.assertLessEqual({('Progressive Strength Upgrade', 1), ('Progressive Strength Upgrade', 2),
                              ('Progressive Strength Upgrade', 3), ('Goron Tunic', 1), ('Zora Tunic', 1),
                              ('Bottle with Fish', 1), ('Scarecrow Song', 1)}, rules)
