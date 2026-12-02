import _src_path  # noqa: F401  (src on sys.path)
import unittest

from oot_rando.tracker import map_images as mi


def pane(x, y, w, h, parent):
    return {'x': x, 'y': y, 'ax': x, 'ay': y, 'width': w, 'height': h, 'scale': (1, 1), 'parent': parent}


class WorldBanners(unittest.TestCase):
    def test_banner_centre_in_texture_pixels(self):
        world = {'RootPane': pane(0, 0, 0, 0, None), 'N_Location_00': pane(0, 0, 60, 80, 'RootPane'),
                 'N_Field_00': pane(0, 0, 60, 80, 'N_Location_00'),
                 'P_WorldMap_00': pane(0, 0, 7680, 5600, 'RootPane'),
                 'Pa_Market_00': pane(-538, 442, 1032, 280, 'N_Field_00'),
                 'Pa_Other_00': pane(5, 5, 10, 10, 'RootPane')}          # not a location: left out
        button = {'N_Window_00': pane(0, -10, 60, 80, None), 'P_BgFill_00': pane(0, -10, 1088, 192, None)}
        banners = mi.banners_from(world, button, {'Market': 'Hyrule Castle Town'})
        self.assertEqual(len(banners), 1)
        b = banners[0]
        self.assertEqual((b['area'], b['name'], b['dungeon']), ('Market', 'Hyrule Castle Town', False))
        self.assertAlmostEqual(b['x'], 2304 + -538 * 0.6, places=1)
        self.assertAlmostEqual(b['z'], 1680 - 432 * 0.6, places=1)
        self.assertAlmostEqual(b['width'], 1088 * 0.6, places=1)
        self.assertEqual(b['adult_area'], 'Market')

    def test_message_text(self):
        self.assertEqual(mi.message_text(b'Kokiri Forest\x00'), 'Kokiri Forest')


if __name__ == '__main__':
    unittest.main()
