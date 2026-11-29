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

    def test_nothing_read_stays_unknown(self):
        counts, known = self.run_counts({'int': {}, 'bool': {}})
        self.assertEqual(known, set())
        self.assertFalse(+counts)
