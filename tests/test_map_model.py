"""The map view's decisions (tracker/map_model.py) and the notes kept with manual ticks."""
import _src_path  # noqa: F401  (src on sys.path)
import json
import tempfile
import unittest
from pathlib import Path

from oot_rando.tracker import map_model as mm
from oot_rando.tracker.manual_tracker import ManualTracker


def row(ident, x, z, category='full_chests', logic='exact', map_name='KokiriForest_Child', region='Kokiri Forest',
        name=None, y=0.0):
    return {'id': ident, 'name': name or ident, 'category': category, 'logic': logic, 'region': region,
            'places': [{'map': map_name, 'area': map_name.split('_')[0], 'age': None, 'x': x, 'y': y, 'z': z}]}


class Statuses(unittest.TestCase):
    def test_one_check(self):
        chest, shop = {'category': 'full_chests'}, {'category': 'full_shop'}
        self.assertEqual(mm.check_status(chest, {'completed': True, 'access': 'blocked'}), 'cleared')
        self.assertEqual(mm.check_status(chest, {'access': 'available'}), 'available')
        self.assertEqual(mm.check_status(chest, {'access': 'blocked'}), 'blocked')
        self.assertEqual(mm.check_status(shop, {'access': 'blocked'}), 'inspectable')
        self.assertEqual(mm.check_status(shop, {'access': 'available'}), 'available')
        self.assertEqual(mm.check_status(chest, {'access': 'partial'}), 'unknown')
        self.assertEqual(mm.check_status(chest, {}), 'unknown')

    def test_several_checks_at_one_spot(self):
        self.assertEqual(mm.marker_status(['available', 'available']), 'available')
        self.assertEqual(mm.marker_status(['available', 'blocked']), 'partial')
        self.assertEqual(mm.marker_status(['available', 'cleared']), 'available')      # done ones drop out
        self.assertEqual(mm.marker_status(['cleared', 'cleared']), 'cleared')
        self.assertEqual(mm.marker_status(['blocked', 'inspectable']), 'inspectable')
        self.assertEqual(mm.marker_status(['blocked', 'unknown']), 'unknown')
        self.assertEqual(mm.marker_status(['blocked', 'cleared']), 'blocked')

    def test_every_status_has_a_colour_a_shape_and_a_label(self):
        for status in mm.STATUSES:
            self.assertIn(status, mm.COLOURS)
            self.assertIn(status, mm.LABELS)
            self.assertIn(status, mm.SHAPES)
        self.assertEqual(len(set(mm.SHAPES.values())), len(mm.STATUSES))   # colour-blind safe


class Markers(unittest.TestCase):
    def setUp(self):
        self.rows = [
            row('shop1', 10.0, 10.0, 'full_shop', name='Shop item 1'),
            row('shop2', 10.5, 10.2, 'full_shop', name='Shop item 2'),   # same shelf: one marker
            row('chest', 40.0, -5.0),
            row('junk', 20.0, 20.0, logic='junk'),                         # filler only
            row('other_map', 0.0, 0.0, map_name='LostWoods_Child', region='Lost Woods'),
            {'id': 'npc#Saria', 'name': 'Saria', 'category': 'full_npc', 'logic': 'exact'},   # no place
        ]

    def test_grouping_filler_and_notes(self):
        states = {'shop1': {'access': 'available'}, 'shop2': {'access': 'blocked'}, 'chest': {'access': 'blocked'}}
        found = mm.markers(self.rows, states, 'KokiriForest_Child', notes={'shop2': 'Hookshot'})
        self.assertEqual(len(found), 2)                                    # shelf + chest; junk hidden
        shelf = next(m for m in found if len(m.checks) == 2)
        self.assertEqual(shelf.status, 'partial')
        self.assertEqual(shelf.colour, mm.COLOURS['partial'])
        self.assertIn('Shop item 2: Inspectable  [Hookshot]', shelf.lines())
        self.assertEqual(shelf.title(), '2 checks')
        with_filler = mm.markers(self.rows, states, 'KokiriForest_Child', show_filler=True)
        self.assertEqual(len(with_filler), 3)
        self.assertEqual(next(m for m in with_filler if m.checks[0].id == 'junk').status, 'unknown')
        self.assertEqual(mm.counts(found), {'available': 1, 'inspectable': 1, 'blocked': 1, 'partial': 1})

    def test_map_list(self):
        maps = mm.map_list(self.rows)
        self.assertEqual([m[0] for m in maps], ['KokiriForest_Child', 'LostWoods_Child'])
        self.assertEqual(maps[0], ('KokiriForest_Child', 'Kokiri Forest (child)', 3))
        self.assertEqual(mm.map_list(self.rows, show_filler=True)[0][2], 4)
        self.assertEqual(mm.map_label('Kakariko_Adult_Alternative', 'Kakariko Village'), 'Kakariko Village (adult, alt.)')
        self.assertEqual(mm.map_label('InsideTheDekuTree'), 'Inside The Deku Tree')
        self.assertEqual(mm.map_label('InsideTheDekuTree', 'Deku Tree'), 'Deku Tree')


class Views(unittest.TestCase):
    def test_round_trip_and_zoom_keeps_the_point_under_the_pointer(self):
        found = mm.markers([row('a', -50, -20), row('b', 50, 30)], {}, 'KokiriForest_Child')
        view = mm.View.around(found, 800, 600)
        for x, z in ((-50, -20), (50, 30), (0, 0)):
            px, py = view.to_screen(x, z)
            self.assertTrue(0 <= px <= 800 and 0 <= py <= 600)
            wx, wz = view.to_world(px, py)
            self.assertAlmostEqual(wx, x)
            self.assertAlmostEqual(wz, z)
        before = view.to_world(300, 200)
        view.zoom_at(300, 200, 2.0)
        after = view.to_world(300, 200)
        self.assertAlmostEqual(before[0], after[0])
        self.assertAlmostEqual(before[1], after[1])
        view.zoom_at(0, 0, 1000)
        self.assertEqual(view.zoom, 12.0)                               # clamped

    def test_hit_and_order(self):
        found = mm.markers([row('a', 0, 0), row('b', 30, 0)], {'a': {'access': 'available'}}, 'KokiriForest_Child')
        view = mm.View.around(found, 400, 300)
        px, py = view.to_screen(0, 0)
        self.assertEqual(mm.hit(found, view, px + 3, py - 3, 14).checks[0].id, 'a')
        self.assertIsNone(mm.hit(found, view, px + 60, py + 60, 14))
        self.assertEqual(mm.draw_order(found)[-1].status, 'available')   # actionable on top


class Notes(unittest.TestCase):
    def test_notes_are_saved_with_the_ticks(self):
        with tempfile.TemporaryDirectory() as folder:
            tracker = ManualTracker(folder, 'seed', 'slot', ['a', 'b'])
            tracker.set_note('a', '  Hookshot  ')
            tracker.set_completed('b', True)
            again = ManualTracker(folder, 'seed', 'slot', ['a', 'b'])
            self.assertEqual(again.notes, {'a': 'Hookshot'})
            self.assertEqual(again.completed, {'b'})
            again.set_note('a', '')
            self.assertEqual(ManualTracker(folder, 'seed', 'slot', ['a', 'b']).notes, {})
            data = json.loads(next(Path(folder).glob('*.json')).read_text())
            self.assertNotIn('notes', data)                                # old files stay as they were
            with self.assertRaises(ValueError):
                again.set_note('zzz', 'x')


if __name__ == '__main__':
    unittest.main()


class Images(unittest.TestCase):
    """Area map calibration from the game's own capture data (tracker/map_images.py)."""

    def test_table_from_menu_and_capture(self):
        from oot_rando.tracker import map_images as mi
        menu = {'MapMenuParamArray': [
            {'BancName': ['KokiriForest_Child', 'KokiriForest_Adult'], 'TextureName': ['KokiriForest_Child_00', 'KokiriForest_Adult_00', '']},
            {'BancName': ['KakarikoVillage_Child', 'KakarikoVillage_Adult'], 'ChangeBancInfo': [{'BancName': 'KakarikoVillage_Adult_Alternative'}],
             'TextureName': ['KakarikoVillage_Child_00', 'KakarikoVillage_Adult_00', '']},
            {'BancName': ['InsideTheDekuTree', 'InsideTheDekuTree'], 'TextureName': ['InsideTheDekuTree', 'InsideTheDekuTree', '']}]}
        capture = {'MapCaptureParamArray': [
            {'CameraPos': {'X': -5.0, 'Y': 120.0, 'Z': -12.0}, 'Height': 300.0},
            {'CameraPos': {'X': -50.0, 'Y': 200.0, 'Z': 42.0}, 'Height': 246.0},
            {'CameraPos': {'X': -36.0, 'Y': 200.0, 'Z': 18.0}, 'Height': 125.0, 'IsDungeon': True}]}
        table = mi.table_from(menu, capture)
        self.assertEqual(table['KokiriForest_Child'], {'x': -5.0, 'z': -12.0, 'height': 216.0, 'texture': 'Field/KokiriForest_Child_00'})
        self.assertEqual(table['KakarikoVillage_Adult_Alternative']['texture'], 'Field/KakarikoVillage_Adult_00')
        self.assertNotIn('InsideTheDekuTree', table)                       # no floor textures known
        floors = mi.dungeon_floors([
            '1/romfs/UI/CustomTex/Map/Dungeon/InsideTheDekuTree_1F_State00_Main.bntx.zs',
            '1/romfs/UI/CustomTex/Map/Dungeon/InsideTheDekuTree_B1_State01_Main.bntx.zs',
            '1/romfs/UI/CustomTex/Map/Dungeon/InsideTheDekuTree_B1_State00_Main.bntx.zs',
            '1/romfs/UI/CustomTex/Map/Dungeon/InsideTheDekuTree_1F_Back.bntx.zs',
            '1/romfs/UI/CustomTex/Map/Dungeon/InsideTheDekuTree_All.bntx.zs',
            '0/romfs/UI/CustomTex/Map/Dungeon/InsideTheDekuTree_2F_Main.bntx.zs'])
        self.assertEqual(floors['InsideTheDekuTree'], [
            {'name': 'B1', 'texture': 'Dungeon/InsideTheDekuTree_B1_State00_Main'},
            {'name': '1F', 'texture': 'Dungeon/InsideTheDekuTree_1F_State00_Main'},
            {'name': '2F', 'texture': 'Dungeon/InsideTheDekuTree_2F_Main'}])
        deku = mi.table_from(menu, capture, floors)['InsideTheDekuTree']
        self.assertAlmostEqual(deku['height'], 125.0 * 1440 / 2000)      # a dungeon's Height spans the width
        self.assertEqual([f['name'] for f in deku['floors']], ['B1', '1F', '2F'])

    def test_pixels_and_crops(self):
        from oot_rando.tracker import map_images as mi
        cal = {'x': -5.0, 'z': -12.0, 'height': 300.0, 'texture': 't'}
        rect = mi.world_rect(cal, (1000, 720))                             # cached at half size
        self.assertAlmostEqual(rect[3] - rect[1], 300.0)
        self.assertAlmostEqual((rect[0] + rect[2]) / 2, -5.0)
        box, world = mi.crop_box(cal, (1000, 720), (-5.0, -12.0, 1000.0, 1000.0))   # lower-right quarter
        self.assertEqual(box[:2], (500, 360))
        self.assertEqual(box[2:], (1000, 720))
        self.assertAlmostEqual(world[0], -5.0)
        self.assertEqual(mi.crop_box(cal, (1000, 720), (5000, 5000, 6000, 6000)), (None, None))   # off the map

    def test_no_game_file_means_no_image(self):
        from oot_rando.tracker import map_images as mi
        with tempfile.TemporaryDirectory() as folder:
            images = mi.MapImages(folder, None)
            self.assertIsNone(images.image('KokiriForest_Child'))
            self.assertIn('Settings', images.status)


class Floors(unittest.TestCase):
    """Which floor of a dungeon each check is drawn on (map_model.assign_floors)."""

    def check(self, ident, x, z, y):
        return mm.Check(ident, ident, 'chest', 'exact', 'D', x, z, y)

    def test_shapes_then_height(self):
        lower = lambda x, z: x < 10                     # the lower floor: the west part
        upper = lambda x, z: x > -10                    # the upper floor: the east part
        checks = [self.check('e', -20, 0, 0.0),         # only on the lower floor's shape
                  self.check('a', 20, 0, 30.0),         # only on the upper floor's shape
                  self.check('b', 0, 0, 10.0),          # on both: low, so the lower floor
                  self.check('c', 0, 0, 29.0),          # on both: high, so the upper floor
                  self.check('d', 50, 0, 1.0)]          # on the upper shape only, but ~30 m too low
        floors = mm.assign_floors(checks, [('B1', lower), ('1F', upper)])
        where = {c.id: floors[(c.x, c.z, c.y)] for c in checks}
        self.assertEqual(where['e'], 'B1')
        self.assertEqual(where['a'], '1F')
        self.assertEqual(where['c'], '1F')
        self.assertEqual(where['b'], 'B1')
        self.assertEqual(where['d'], 'B1')              # the height wins over a shape this far off

    def test_no_shapes_split_by_height(self):
        checks = [self.check(str(i), 0, 0, float(y)) for i, y in enumerate((0, 1, 2, 20, 21, 22))]
        floors = mm.assign_floors(checks, [('1F', None), ('2F', None)])
        self.assertEqual([floors[(c.x, c.z, c.y)] for c in checks], ['1F'] * 3 + ['2F'] * 3)

    def test_markers_of_one_floor_and_hand_ticks(self):
        rows = [{'id': 'a', 'name': 'A', 'category': 'chest', 'logic': 'exact',
                 'places': [{'map': 'D', 'x': 0, 'z': 0, 'y': 0}]},
                {'id': 'b', 'name': 'B', 'category': 'npc', 'logic': 'exact',
                 'places': [{'map': 'D', 'x': 30, 'z': 0, 'y': 20}]}]
        states = {'a': {'access': 'available'}, 'b': {'access': 'available', 'untracked': True}}
        floor_of = lambda c: '1F' if c.y < 10 else '2F'
        low = mm.markers(rows, states, 'D', floor='1F', floor_of=floor_of)
        high = mm.markers(rows, states, 'D', floor='2F', floor_of=floor_of)
        self.assertEqual([m.checks[0].id for m in low], ['a'])
        self.assertEqual([m.checks[0].id for m in high], ['b'])
        self.assertFalse(low[0].by_hand)
        self.assertTrue(high[0].by_hand)                 # no save flag: only a click clears it
        states['b']['completed'] = True
        self.assertFalse(mm.markers(rows, states, 'D', floor='2F', floor_of=floor_of)[0].by_hand)


class PinCorrections(unittest.TestCase):
    """Hand corrections of pins (tracker/map_pins.py)."""

    def rows(self):
        return [{'id': 'a', 'name': 'Chest A', 'category': 'chest', 'logic': 'exact',
                 'places': [{'map': 'KF_Child', 'area': 'KF', 'x': 1.0, 'z': 2.0, 'y': 3.0},
                            {'map': 'KF_Adult', 'area': 'KF', 'x': 1.0, 'z': 2.0, 'y': 3.0}]},
                {'id': 'b', 'name': 'Chest B', 'category': 'chest', 'logic': 'exact',
                 'places': [{'map': 'KF_Child', 'area': 'KF', 'x': 1.5, 'z': 2.0, 'y': 3.0}]}]

    def test_move_floor_hide_save_and_reload(self):
        from oot_rando.tracker import map_pins
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'pins.json'
            pins = map_pins.Pins(path)
            rows = self.rows()
            self.assertIs(pins.apply(rows), rows)                       # nothing to change
            pins.set('KF', 'Chest A', x=10.12345, z=-4.0)
            pins.set('KF', 'Chest B', floor='1F')
            moved = pins.apply(rows)
            self.assertEqual([(p['x'], p['z']) for p in moved[0]['places']], [(10.123, -4.0)] * 2)  # both ages
            self.assertEqual(moved[0]['places'][0]['y'], 3.0)
            self.assertEqual(moved[1]['places'][0]['floor'], '1F')
            self.assertEqual(rows[0]['places'][0]['x'], 1.0)            # the tracker's rows are untouched
            pins.save()
            again = map_pins.Pins(path)
            self.assertEqual(again.get('KF', 'Chest A'), {'x': 10.123, 'z': -4.0})
            again.set('KF', 'Chest A', hidden=True)
            self.assertEqual(again.apply(rows)[0]['places'], [])
            again.reset('KF', 'Chest A')
            again.set('KF', 'Chest B', floor=None)
            self.assertEqual(again.pins, {})

    def test_editor_shows_every_check_alone(self):
        rows, states = self.rows(), {}
        self.assertEqual(len(mm.markers(rows, states, 'KF_Child')), 1)            # 0.5 m apart: one square
        self.assertEqual(len(mm.markers(rows, states, 'KF_Child', radius=-1)), 2)

    def test_shipped_file_is_valid(self):
        from oot_rando.tracker import map_pins
        data = json.loads(map_pins.DEFAULT_PATH.read_text(encoding='utf-8'))
        self.assertEqual(data['version'], 1)
        self.assertIsInstance(data['pins'], dict)


class Paper(unittest.TestCase):
    def test_map_sits_centred_on_its_paper_and_keeps_its_scale(self):
        from PIL import Image
        from oot_rando.tracker import map_images as mi
        image = Image.new('RGBA', (100, 72), (255, 0, 0, 255))
        paper = Image.new('RGBA', (262, 144), (200, 180, 120, 255))
        result = mi.on_paper(image, paper)
        self.assertEqual(result.size, (131, 72))
        self.assertEqual(result.getpixel((65, 36))[:3], (255, 0, 0))
        self.assertEqual(result.getpixel((2, 36))[:3], (200, 180, 120))
        calibration = {'x': 0.0, 'z': 0.0, 'height': 72.0}
        self.assertEqual(mi.world_rect(calibration, result.size)[1::2], mi.world_rect(calibration, image.size)[1::2])

    def test_paper_per_area(self):
        from oot_rando.tracker import map_images as mi
        images = mi.MapImages('/nonexistent', None)
        images.table = {'KokiriForest_Child': {}, 'GerudoValley_Adult': {}, 'InsideGanonCastle': {},
                        'ForestTemple': {'floors': [{'name': '1F', 'texture': 't'}]}}
        self.assertEqual([images.paper(m) for m in images.table],
                         ['Paper/LocalMapPaper_00', 'Paper/LocalMapPaper_Gerudo_00',
                          'Paper/LocalMapPaper_Ganon_00', 'Paper/LocalMapPaper_01'])


class PlacedByHand(unittest.TestCase):
    def test_a_check_without_place_gets_one_and_loses_it_on_reset(self):
        from oot_rando.tracker import map_pins
        rows = [{'id': 'g', 'name': 'KF Gift from Saria', 'category': 'npc', 'logic': 'exact', 'places': []}]
        with tempfile.TemporaryDirectory() as folder:
            pins = map_pins.Pins(Path(folder) / 'pins.json')
            pins.set('KokiriForest', 'KF Gift from Saria', maps=['KokiriForest_Child'], x=-20.5, z=4.0, floor=None)
            placed = pins.apply(rows)
            self.assertEqual(placed[0]['places'], [{'map': 'KokiriForest_Child', 'area': 'KokiriForest',
                                                    'x': -20.5, 'z': 4.0, 'y': 0.0, 'added': True}])
            self.assertEqual(len(mm.markers(placed, {}, 'KokiriForest_Child')), 1)
            pins.set('KokiriForest', 'KF Gift from Saria', x=-21.0, z=5.0)      # dragged later
            self.assertEqual(pins.apply(rows)[0]['places'][0]['x'], -21.0)
            pins.reset('KokiriForest', 'KF Gift from Saria')
            self.assertEqual(pins.apply(rows)[0]['places'], [])


class Links(unittest.TestCase):
    def test_links_are_saved_moved_and_removed(self):
        from oot_rando.tracker import map_pins
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'pins.json'
            pins = map_pins.Pins(path)
            index = pins.add_link('KokiriForest_Child', 'InsideTheDekuTree', 102.04, 30.5)
            pins.move_link('KokiriForest_Child', index, 100.0, 31.0)
            pins.save()
            again = map_pins.Pins(path)
            self.assertEqual(again.links_on('KokiriForest_Child'), [{'to': 'InsideTheDekuTree', 'x': 100.0, 'z': 31.0}])
            again.remove_link('KokiriForest_Child', 0)
            self.assertEqual(again.links, {})


class LinkStatus(unittest.TestCase):
    def test_a_link_shows_how_much_of_its_map_is_open(self):
        def row(i):
            return {'id': i, 'name': i, 'places': [{'map': 'Deku', 'x': 0, 'z': 0}]}
        rows = [row('a'), row('b')]
        s = lambda **k: {i: ({'access': v} if v != 'done' else {'completed': True}) for i, v in k.items()}
        self.assertEqual(mm.map_status(rows, s(a='available', b='available'), 'Deku'), 'available')
        self.assertEqual(mm.map_status(rows, s(a='available', b='blocked'), 'Deku'), 'partial')
        self.assertEqual(mm.map_status(rows, s(a='blocked', b='unknown'), 'Deku'), 'blocked')
        self.assertEqual(mm.map_status(rows, s(a='done', b='available'), 'Deku'), 'available')
        self.assertEqual(mm.map_status(rows, s(a='done', b='done'), 'Deku'), 'cleared')
        self.assertIsNone(mm.map_status(rows, {}, 'Elsewhere'))


class OneAge(unittest.TestCase):
    def test_adult_maps_fold_into_the_child_map(self):
        rows = [{'id': 'a', 'places': [{'map': 'KokiriForest_Child', 'x': 0, 'z': 0}]},
                {'id': 'b', 'places': [{'map': 'KokiriForest_Adult', 'x': 1, 'z': 1}]},
                {'id': 'c', 'places': [{'map': 'KakarikoVillage_Child', 'x': 0, 'z': 0}]},
                {'id': 'd', 'places': [{'map': 'KakarikoVillage_Adult_Alternative', 'x': 0, 'z': 0}]},
                {'id': 'e', 'places': [{'map': 'GerudoFortress_Adult', 'x': 0, 'z': 0}]}]
        merged, into = mm.one_age(rows)
        self.assertEqual([r['places'][0]['map'] for r in merged],
                         ['KokiriForest_Child', 'KokiriForest_Child', 'KakarikoVillage_Child',
                          'KakarikoVillage_Child', 'GerudoFortress_Adult'])
        self.assertEqual(rows[1]['places'][0]['map'], 'KokiriForest_Adult')      # rows left alone
        self.assertEqual([label for _, label, _ in mm.map_list(merged, ages=False)][0], 'Kokiri Forest')

    def test_links_move_and_arrows_turn(self):
        from oot_rando.tracker import map_pins
        with tempfile.TemporaryDirectory() as folder:
            pins = map_pins.Pins(Path(folder) / 'pins.json')
            pins.add_link('KokiriForest_Adult', 'LostWoods_Adult', 1.0, 2.0)
            self.assertTrue(pins.rename_maps({'KokiriForest_Adult': 'KokiriForest_Child',
                                              'LostWoods_Adult': 'LostWoods_Child'}))
            pins.point_link('KokiriForest_Child', 0, 90)
            pins.save()
            again = map_pins.Pins(Path(folder) / 'pins.json')
            self.assertEqual(again.links_on('KokiriForest_Child'),
                             [{'to': 'LostWoods_Child', 'x': 1.0, 'z': 2.0, 'angle': 90}])
            again.point_link('KokiriForest_Child', 0, 360)
            self.assertNotIn('angle', again.links_on('KokiriForest_Child')[0])


class OneAgeNoDoubles(unittest.TestCase):
    def test_a_check_on_both_maps_counts_once(self):
        rows = [{'id': 'a', 'places': [{'map': 'KokiriForest_Adult', 'x': 9, 'z': 9},
                                       {'map': 'KokiriForest_Child', 'x': 1, 'z': 1}]},
                {'id': 'b', 'places': [{'map': 'KokiriForest_Adult', 'x': 5, 'z': 5}]}]
        merged, _ = mm.one_age(rows)
        self.assertEqual(merged[0]['places'], [{'map': 'KokiriForest_Child', 'x': 1, 'z': 1}])
        self.assertEqual(mm.map_list(merged, ages=False)[0][2], 2)
        self.assertEqual([len(m.checks) for m in mm.markers(merged, {}, 'KokiriForest_Child')], [1, 1])


class AgeSwitch(unittest.TestCase):
    def test_one_map_per_area_for_the_age_chosen(self):
        maps = [('KokiriForest_Child', 'Kokiri Forest', 40), ('KokiriForest_Adult', 'Kokiri Forest', 38),
                ('InsideTheDekuTree', 'Deku Tree', 20), ('GerudoFortress_Adult', 'Gerudo Fortress', 9),
                ('KakarikoVillage_Child', 'Kakariko Village', 30),
                ('KakarikoVillage_Adult_Alternative', 'Kakariko Village (alt.)', 4)]
        self.assertEqual(mm.pick_age(maps, False), [
            ('KokiriForest_Child', 'Kokiri Forest', 40), ('InsideTheDekuTree', 'Deku Tree', 20),
            ('GerudoFortress_Adult', 'Gerudo Fortress (adult)', 9),
            ('KakarikoVillage_Child', 'Kakariko Village', 30),
            ('KakarikoVillage_Adult_Alternative', 'Kakariko Village (alt.) (adult)', 4)])
        self.assertEqual([n for n, _, _ in mm.pick_age(maps, True)], [
            'KokiriForest_Adult', 'InsideTheDekuTree', 'GerudoFortress_Adult', 'KakarikoVillage_Child',
            'KakarikoVillage_Adult_Alternative'])
