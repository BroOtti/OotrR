import _src_path  # noqa: F401  (src on sys.path)
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image

from oot_rando.tracker import custom_maps as cm


class LiningUp(unittest.TestCase):
    def test_two_pairs_give_scale_and_offset(self):
        size = (200, 100)
        truth = {'x': 10.0, 'z': -5.0, 'height': 50.0}              # 0.5 m per pixel
        a, b = (20, 30), (180, 90)
        pairs = []
        for px, pz in (a, b):
            left, top = truth['x'] - 100 * 0.5, truth['z'] - 50 * 0.5
            pairs.append(((px, pz), (left + px * 0.5, top + pz * 0.5)))
        got = cm.lined_up(size, pairs)
        for key in truth:
            self.assertAlmostEqual(got[key], truth[key], places=6)
        self.assertEqual(tuple(round(v, 6) for v in cm.picture_point(got, size, *pairs[0][1])), a)

    def test_same_point_twice_is_refused(self):
        with self.assertRaises(cm.PackError):
            cm.lined_up((10, 10), [((1, 1), (0, 0)), ((1, 1), (5, 5))])


class Packs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.picture = self.root / 'shot.png'
        Image.new('RGB', (40, 20), (200, 180, 120)).save(self.picture)

    def tearDown(self):
        self.tmp.cleanup()

    def test_set_export_import(self):
        maps = cm.CustomMaps(self.root / 'pack_a')
        maps.set_picture('GerudoTrainingGround', self.picture, {'x': 1, 'z': 2, 'height': 30})
        self.assertTrue(maps.has('GerudoTrainingGround'))
        self.assertEqual(maps.image('GerudoTrainingGround').size, (40, 20))
        target = self.root / 'pack.zip'
        maps.export_pack(target, name='Test')
        other = cm.CustomMaps(self.root / 'pack_b')
        self.assertEqual(other.import_pack(target), 1)
        self.assertEqual(other.calibration('GerudoTrainingGround'), {'x': 1.0, 'z': 2.0, 'height': 30.0})
        again = cm.CustomMaps(self.root / 'pack_b')                  # kept on disk
        self.assertTrue(again.has('GerudoTrainingGround'))
        again.clear()
        self.assertFalse(cm.CustomMaps(self.root / 'pack_b').has('GerudoTrainingGround'))

    def test_import_ignores_paths_and_other_files(self):
        target = self.root / 'bad.zip'
        with zipfile.ZipFile(target, 'w') as archive:
            archive.writestr('pack.json', json.dumps({'maps': {
                'A': {'image': '../../evil.png', 'calibration': {'x': 0, 'z': 0, 'height': 10}},
                'B': {'image': 'run.exe', 'calibration': {'x': 0, 'z': 0, 'height': 10}}}}))
            archive.write(self.picture, 'evil.png')
            archive.writestr('run.exe', b'MZ')
        maps = cm.CustomMaps(self.root / 'pack_c')
        self.assertEqual(maps.import_pack(target), 1)                 # A: only the file name is used
        self.assertTrue((self.root / 'pack_c' / 'evil.png').is_file())
        self.assertFalse((self.root / 'evil.png').exists())
        self.assertFalse((self.root / 'pack_c' / 'run.exe').exists())

    def test_not_a_pack(self):
        bad = self.root / 'x.zip'
        bad.write_bytes(b'nope')
        with self.assertRaises(cm.PackError):
            cm.CustomMaps(self.root / 'pack_d').import_pack(bad)


class Placeholders(unittest.TestCase):
    def test_sketch_and_its_calibration(self):
        image, calibration = cm.placeholder({'areas': [[[0, 0], [40, 0], [40, 20], [0, 20]]], 'margin': 10,
                                             'labels': [{'x': 20, 'z': 10, 'text': 'Room'}]})
        self.assertEqual(calibration, {'x': 20.0, 'z': 10.0, 'height': 40.0})
        self.assertEqual(image.size, (480, 320))

    def test_shipped_placeholders_load(self):
        self.assertIsInstance(cm.load_placeholders(), dict)


if __name__ == '__main__':
    unittest.main()


class Floors(unittest.TestCase):
    def test_level_of_by_height(self):
        levels = [{'name': '1F', 'min_y': -1e9, 'max_y': 104.6}, {'name': '2F', 'min_y': 104.6, 'max_y': 1e9}]
        self.assertEqual(cm.level_of(levels, 104.2), '1F')
        self.assertEqual(cm.level_of(levels, 105.0), '2F')

    def test_sketched_floors_share_one_frame(self):
        spec = {'margin': 5, 'floors': [{'name': '1F', 'areas': [[[0, 0], [40, 0], [40, 20]]]},
                                        {'name': '2F', 'areas': [[[10, 5], [20, 5], [20, 10]]]}]}
        one, two = cm.placeholder(spec, floor='1F'), cm.placeholder(spec, floor='2F')
        self.assertEqual(one[1], two[1])
        self.assertEqual(one[0].size, two[0].size)
        self.assertEqual([l['name'] for l in cm.placeholder_levels(spec)], ['1F', '2F'])

    def test_shipped_sketches(self):
        shipped = cm.load_placeholders()
        self.assertEqual([l['name'] for l in cm.placeholder_levels(shipped['GerudoTrainingGround'])], ['1F', '2F'])
        self.assertEqual(len(cm.placeholder_levels(shipped['InsideGanonCastle'])), 7)


class Overlays(unittest.TestCase):
    def test_laid_over_lands_where_its_calibration_says(self):
        base = Image.new('RGBA', (100, 100), (0, 0, 255, 255))           # 1 m per pixel, centre 0,0
        top = Image.new('RGBA', (10, 10), (255, 0, 0, 255))              # 2 m per pixel, centre 20,-10
        got = cm.laid_over(base, {'x': 0, 'z': 0, 'height': 100}, top, {'x': 20, 'z': -10, 'height': 20})
        self.assertEqual(got.getpixel((70, 40))[:3], (255, 0, 0))
        self.assertEqual(got.getpixel((5, 5))[:3], (0, 0, 255))
