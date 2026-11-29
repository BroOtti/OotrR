"""Check places for the tracker's map view (tracker/map_places.py), on hand-made entries."""
import _src_path  # noqa: F401  (src on sys.path)
import unittest

from oot_rando.tracker import map_places as mp

CHILD = 'Banc/KokiriForest/KokiriForest_Child_Static.bcett.byml.zs'
ADULT = 'Banc/KokiriForest/KokiriForest_Adult_Dynamic.bcett.byml.zs'
SHARED = 'Banc/DekuTree/DekuTree_Static.bcett.byml.zs'


class Places(unittest.TestCase):
    def test_map_names_and_ages(self):
        self.assertEqual(mp.map_of(CHILD), ('KokiriForest', 'KokiriForest_Child'))
        self.assertEqual(mp.map_of(ADULT), ('KokiriForest', 'KokiriForest_Adult'))
        self.assertIsNone(mp.map_of('EventFlow/Something.bfevfl.zs'))
        self.assertIsNone(mp.map_of(None))
        self.assertEqual(mp.map_age('KokiriForest_Child'), 'child')
        self.assertEqual(mp.map_age('KokiriForest_Adult'), 'adult')
        self.assertIsNone(mp.map_age('DekuTree'))

    def test_one_place_per_map_from_stored_positions(self):
        entry = {'variants': [
            {'resource': ADULT, 'index': 4, 'position': [1, 2, 3]},
            {'resource': CHILD, 'index': 7, 'position': [1.23456, 0, -5]},
            {'resource': CHILD.replace('Static', 'Dynamic'), 'index': 2, 'position': [9, 9, 9]},  # same map
        ]}
        self.assertEqual(mp.places(entry), [
            {'map': 'KokiriForest_Adult', 'area': 'KokiriForest', 'age': 'adult', 'x': 1.0, 'y': 2.0, 'z': 3.0},
            {'map': 'KokiriForest_Child', 'area': 'KokiriForest', 'age': 'child', 'x': 1.235, 'y': 0.0, 'z': -5.0}])

    def test_layout_is_read_only_without_a_position(self):
        reads = []
        def root(path):
            reads.append(path)
            return {'Actors': [{}, {'Translate': [4, 5, 6]}]}
        read = mp.cached(root)
        entry = {'variants': [{'resource': SHARED, 'index': 1}]}
        self.assertEqual(mp.places(entry, read)[0]['x'], 4.0)
        self.assertEqual(mp.places(entry, read)[0]['age'], None)
        self.assertEqual(reads, [SHARED])   # decoded once
        self.assertEqual(mp.places(entry), [])   # nothing to read with

    def test_bad_data_gives_no_place(self):
        def broken(path):
            raise ValueError('unreadable')
        bad = [{'resource': SHARED, 'index': 9}, {'resource': SHARED, 'index': -1},
               {'resource': SHARED, 'position': [1, float('nan'), 2]}, {'resource': SHARED, 'position': [True, 1, 2]},
               {'resource': 'npc', 'position': [1, 2, 3]}, {'index': 0}]
        for variant in bad:
            self.assertEqual(mp.places({'variants': [variant]}, lambda p: {'Actors': [{}]}), [], variant)
        self.assertEqual(mp.places({'variants': [{'resource': SHARED, 'index': 0}]}, broken), [])
        self.assertEqual(mp.places({}), [])

    def test_attach_marks_only_checks_with_a_place(self):
        rows = [{'id': 'KokiriForest#1'}, {'id': 'npc#Saria Gift'}, {'id': 'KokiriForest#2'}]
        matches = {'KokiriForest#1': {'variants': [{'resource': CHILD, 'position': [0, 0, 0]}]},
                   'npc#Saria Gift': {'variants': []}}
        self.assertEqual(mp.attach(rows, matches), 1)
        self.assertEqual(rows[0]['places'][0]['map'], 'KokiriForest_Child')
        self.assertNotIn('places', rows[1])
        self.assertNotIn('places', rows[2])


if __name__ == '__main__':
    unittest.main()
