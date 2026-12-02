"""Keys and tokens counted from the save are exact amounts for the logic, so a check that needs
one more shows blocked instead of "logic unknown"."""
import _src_path  # noqa: F401  (src on sys.path)
from collections import Counter
import unittest

from oot_rando.catalog.hashing import murmur3
from oot_rando.tracker.auto_tracker import TrackerSession

FOUND, HELD, BOSS, TOKENS = (murmur3(n) for n in (
    'DungeonInfo.ForestTemple.SmallKeyTotalNum', 'DungeonInfo.ForestTemple.SmallKeyNum',
    'DungeonInfo.ForestTemple.IsGetBossKey', 'PouchData.Item_Token_Gold.StockNum'))
METADATA = {
    'keys': [{'folder': 'ForestTemple', 'dungeon': 'Forest Temple',
              'small': {'total': 5, 'found': str(FOUND), 'held': str(HELD), 'ring': None, 'all': False},
              'boss': {'hash': str(BOSS), 'all': False}},
             {'folder': 'InsideGanonCastle', 'dungeon': "Ganon's Castle",
              'small': {'total': 2, 'found': '1', 'held': '2', 'ring': None, 'all': False}, 'boss': None}],
    'counters': [{'item': 'Gold Skulltula Token', 'hash': str(TOKENS)}]}
REFERENCED = {'Small Key (Forest Temple)', 'Boss Key (Forest Temple)', 'Small Key (Ganons Castle)',
              'Gold Skulltula Token'}


class SavedCountTests(unittest.TestCase):
    def run_counts(self, snapshot):
        counts, known = Counter(), set()
        TrackerSession.saved_counts(snapshot, METADATA, REFERENCED, counts, known)
        return counts, known

    def test_counts_from_the_save_are_known(self):
        counts, known = self.run_counts({'int': {FOUND: 2, HELD: 1, TOKENS: 12, 1: 0, 2: 0},
                                         'bool': {BOSS: False}})
        self.assertEqual(counts['Small Key (Forest Temple)'], 2)
        self.assertEqual(counts['Gold Skulltula Token'], 12)
        self.assertEqual(counts['Boss Key (Forest Temple)'], 0)
        self.assertEqual(known, REFERENCED)          # Ganon's Castle: apostrophe dropped

    def test_no_token_number_yet_is_zero(self):
        # 30/11: before the first token the save has no StockNum; the rewards showed "logic unknown".
        counts, known = self.run_counts({'int': {FOUND: 0, 1: 0, 2: 0}, 'bool': {}})
        self.assertIn('Gold Skulltula Token', known)
        self.assertEqual(counts['Gold Skulltula Token'], 0)

    def test_nothing_read_stays_unknown(self):
        counts, known = self.run_counts({'int': {}, 'bool': {}})
        self.assertEqual(known, set())
        self.assertFalse(+counts)


class SoulFlagTests(unittest.TestCase):
    def test_a_soul_missing_from_a_read_save_is_not_found_yet(self):
        metadata = {'inventory': [{'item': 'Soul (Keese)', 'hash': '7', 'count': 1},
                                  {'item': 'Hookshot', 'hash': '8', 'count': 1}]}
        counts, known = TrackerSession.observed_inventory({'bool': {1: True}, 'int': {}}, metadata)
        self.assertIn('Soul (Keese)', known)
        self.assertEqual(counts['Soul (Keese)'], 0)
        self.assertNotIn('Hookshot', known)            # other items: still unknown when unread
        counts, known = TrackerSession.observed_inventory({'bool': {}, 'int': {}}, metadata)
        self.assertNotIn('Soul (Keese)', known)        # nothing read: nothing assumed


class StandInTests(unittest.TestCase):
    REFERENCED = {'Buy Deku Nut (5)', 'Buy Deku Nut (10)', 'Buy Deku Stick (1)', 'Buy Deku Shield'}

    def test_items_held_count_as_bought(self):
        counts, known = Counter({'Deku Nuts (5)': 1, 'Deku Shield': 1}), {'Deku Nuts (5)', 'Deku Shield', 'Deku Stick (1)'}
        TrackerSession.stand_ins(counts, known, self.REFERENCED)
        self.assertEqual(counts['Buy Deku Nut (5)'], 1)
        self.assertEqual(counts['Buy Deku Shield'], 1)
        self.assertEqual(counts['Buy Deku Stick (1)'], 0)
        self.assertTrue(self.REFERENCED <= known)      # none of the sticks: known, so blocked (red)

    def test_nothing_read_stays_unknown(self):
        counts, known = Counter(), set()
        TrackerSession.stand_ins(counts, known, self.REFERENCED)
        self.assertEqual(known, set())


class PlayedAgeTests(unittest.TestCase):
    def test_age_from_the_gear_held(self):
        from oot_rando.tracker.auto_tracker import played_age
        weapon, shield = murmur3('PlayerStatus.EquipWeapon'), murmur3('PlayerStatus.EquipShield')
        other = murmur3('PlayerStatus.AnotherEraEquipWeapon')
        self.assertEqual(played_age({'strings': {weapon: 'Weapon_Sword_Master'}}), 'adult')
        self.assertEqual(played_age({'strings': {weapon: 'Weapon_Sword_Kokiri'}}), 'child')
        self.assertEqual(played_age({'strings': {weapon: '', shield: 'Weapon_Shield_Mirror'}}), 'adult')
        self.assertEqual(played_age({'strings': {weapon: '', other: 'Weapon_Sword_Master'}}), 'child')
        self.assertIsNone(played_age({'strings': {}}))
        childhood = murmur3('Sequence_IsChildhood')
        self.assertEqual(childhood, 0xCEA220D3)                       # as the live reader knows it
        self.assertEqual(played_age({'bool': {childhood: False}, 'strings': {weapon: 'Weapon_Sword_Kokiri'}}), 'adult')
        self.assertEqual(played_age({'bool': {childhood: True}}), 'child')

    def test_map_from_the_save(self):
        from oot_rando.tracker.auto_tracker import played_map
        key = murmur3('Sequence_CurrentBanc')
        self.assertEqual(played_map({'strings': {key: 'KokiriForest_Child'}}), 'KokiriForest_Child')
        self.assertEqual(played_map({'strings': {key: 'Banc/LostWood/LostWood_Adult_Static.bcett.byml.zs'}}),
                         'LostWood_Adult')
        self.assertIsNone(played_map({'strings': {}}))
