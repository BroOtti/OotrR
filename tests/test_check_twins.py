"""A remake check and the logic's row for the same place are listed once (tracker/check_twins)."""
import _src_path  # noqa: F401  (src on sys.path)
import tempfile
import unittest
from pathlib import Path

from oot_rando.tracker import check_twins
from oot_rando.game import map_places


def row(ident, name, zone='InsideTheDekuTree', logic='junk'):
    return {'id': ident, 'name': name, 'zone': zone, 'region': 'Deku Tree', 'logic': logic}


class TwinTests(unittest.TestCase):
    def test_names_with_the_short_area_name(self):
        rows = [row('DT#1', 'DT Basement Chest'), row('ap#Deku Tree Basement Chest', 'Deku Tree Basement Chest',
                                                       logic='vanilla'),
                row('KF#2', 'KF Storms Grotto Chest', 'KokiriForest'),
                row('ap#KF Storms Grotto Chest', 'KF Storms Grotto Chest', 'KokiriForest', 'vanilla'),
                row('DT#3', 'DT Map Chest', logic='exact')]
        with tempfile.TemporaryDirectory() as folder:
            twins = check_twins.Twins(Path(folder) / 'none.json')
            pairs = twins.find(rows)
        self.assertEqual(pairs, {'ap#Deku Tree Basement Chest': 'DT#1', 'ap#KF Storms Grotto Chest': 'KF#2'})
        merged = check_twins.merge(rows, pairs)
        self.assertEqual([r['id'] for r in merged], ['DT#1', 'KF#2', 'DT#3'])
        self.assertEqual((merged[0]['logic'], merged[0]['twin']), ('vanilla', 'ap#Deku Tree Basement Chest'))

    def test_pairs_written_by_hand(self):
        rows = [row('GY#1', 'Graveyard Shield Chest', 'Graveyard'),
                row('ap#Graveyard Shield Grave Chest', 'Graveyard Shield Grave Chest', 'Graveyard', 'vanilla')]
        with tempfile.TemporaryDirectory() as folder:
            twins = check_twins.Twins(Path(folder) / 'twins.json')
            self.assertEqual(twins.find(rows), {})
            twins.link('Graveyard Shield Grave Chest', 'Graveyard Shield Chest')
            twins.save()
            self.assertEqual(check_twins.Twins(Path(folder) / 'twins.json').find(rows),
                             {'ap#Graveyard Shield Grave Chest': 'GY#1'})

    def test_the_shipped_list_reads(self):
        self.assertIn('Graveyard Shield Grave Chest', check_twins.Twins().names)


class SkulltulaSpotTests(unittest.TestCase):
    def test_an_area_with_one_skulltula_places_its_row(self):
        spot = {'map': 'KokiriForest_Child', 'area': 'KokiriForest', 'age': 'child', 'x': 1.0, 'y': 0.0, 'z': 2.0,
                'kind': 'skulltula', 'id': 'KF#gs#1', 'folder': 'KokiriForest', 'candidates': ['KF GS Bean Patch']}
        two = [dict(spot, id='LW#gs#1', folder='LostWoods', candidates=['LW GS A', 'LW GS B']),
               dict(spot, id='LW#gs#2', folder='LostWoods', candidates=['LW GS A', 'LW GS B'])]
        rows = [{'id': 'ap#KF GS Bean Patch', 'name': 'KF GS Bean Patch'}, {'id': 'ap#LW GS A', 'name': 'LW GS A'}]
        left = map_places.attach_spots(rows, [spot] + two)
        self.assertEqual(rows[0]['places'], [{'map': 'KokiriForest_Child', 'area': 'KokiriForest', 'age': 'child',
                                              'x': 1.0, 'y': 0.0, 'z': 2.0}])
        self.assertNotIn('places', rows[1])
        self.assertEqual([s['id'] for s in left], ['LW#gs#1', 'LW#gs#2'])


class SpotFlagTests(unittest.TestCase):
    def test_a_placed_skulltula_finds_its_actor(self):
        from oot_rando.tracker import map_pins
        spots = [{'map': 'KokiriForest_Child', 'x': -60.0, 'z': 20.0, 'id': 'KokiriForest#gs#123',
                  'candidates': ['KF GS Know It All House', 'KF GS House of Twins']},
                 {'map': 'KokiriForest_Child', 'x': -40.0, 'z': -10.0, 'id': 'KokiriForest#gs#456',
                  'candidates': ['KF GS Know It All House', 'KF GS House of Twins']}]
        rows = [{'id': 'ap#KF GS Know It All House', 'name': 'KF GS Know It All House'},
                {'id': 'ap#KF GS House of Twins', 'name': 'KF GS House of Twins'}]
        with tempfile.TemporaryDirectory() as folder:
            pins = map_pins.Pins(Path(folder) / 'pins.json')
            pins.set('KokiriForest', 'KF GS Know It All House', maps=['KokiriForest_Child'], x=-59.0, z=21.5)
            pins.set('KokiriForest', 'KF GS House of Twins', maps=['KokiriForest_Child'], x=0.0, z=0.0,
                     spot='KokiriForest#gs#456')
            found = map_places.named_spots(rows, spots, pins)
        self.assertEqual(found, {'ap#KF GS Know It All House': 'KokiriForest#gs#123',
                                 'ap#KF GS House of Twins': 'KokiriForest#gs#456'})
        self.assertEqual(map_places.spot_flag('KokiriForest#gs#123'), '123')

    def test_an_adult_spot_matches_a_pin_on_the_combined_map(self):
        from oot_rando.tracker import map_pins
        spots = [{'map': 'KokiriForest_Adult', 'x': 18.0, 'z': 18.9, 'id': 'KokiriForest#gs#71',
                  'candidates': ['KF GS House of Twins']}]
        rows = [{'id': 'ap#KF GS House of Twins', 'name': 'KF GS House of Twins'}]
        with tempfile.TemporaryDirectory() as folder:
            pins = map_pins.Pins(Path(folder) / 'pins.json')
            pins.set('KokiriForest', 'KF GS House of Twins', maps=['KokiriForest_Child'], x=18.04, z=18.876)
            self.assertEqual(map_places.named_spots(rows, spots, pins), {'ap#KF GS House of Twins': 'KokiriForest#gs#71'})

    def test_the_seed_gives_an_auto_placed_skulltula_its_flag(self):
        from unittest import mock
        from oot_rando.game import tracking_metadata as tm
        schema = {'Data': {'Bool64bitKey': [{'Hash': 777, 'SaveFileIndex': 0}]}}
        checks = [{'id': 'ap#KF GS Bean Patch', 'name': 'KF GS Bean Patch', 'spot_id': 'KokiriForest#gs#777'}]

        def read_raw(path):
            if path == tm.GAMEDATA:
                return b''
            raise FileNotFoundError(path)
        with mock.patch.object(tm, 'Byml', lambda raw: mock.Mock(root=schema)):
            rows = tm.build_tracking('seed', checks, None, read_raw)['checks']
        self.assertEqual(rows['ap#KF GS Bean Patch']['collection'], {'type': 'bool64', 'hash': '777'})


class EventPlaceTests(unittest.TestCase):
    def test_an_npc_gift_stands_where_its_npc_does(self):
        def actor(name, x):
            return {'Gyaml': name, 'Translate': [x, 1.0, 2.0]}
        maps = {'Banc/LostWood/LostWood_Child_Dynamic.bcett.byml.zs': {'root': {'Actors': [
                    actor('Npc_SkullKid_Child', 10.0), actor('Npc_DekuScrub', 1.0), actor('Npc_DekuScrub', 5.0)]}},
                'Banc/LostWood/LostWood_Adult_Dynamic.bcett.byml.zs': {'root': {'Actors': [actor('Npc_DekuScrub', 1.0)]}}}
        matches = {'npc#LW Skull Kid': {'source': 'npc', 'variants': [
                       {'resource': 'EventFlow/Npc_SkullKid_Child.bfevfl.zs', 'event': 'Event71'}]},
                   'scrub#LW Scrub': {'source': 'scrub', 'variants': [{'resource': 'EventFlow/Npc_DekuScrub.bfevfl.zs'}]},
                   'npc#Market Lost Dog': {'source': 'npc', 'variants': [{'resource': 'EventFlow/SubEvent_FindRichard.bfevfl'}]},
                   'LostWood#1': {'source': 'chest', 'variants': []}}
        found = map_places.event_places(matches, maps)
        self.assertEqual(found, {'npc#LW Skull Kid': [{'map': 'LostWood_Child', 'area': 'LostWood', 'age': 'child',
                                                       'x': 10.0, 'y': 1.0, 'z': 2.0}]})
