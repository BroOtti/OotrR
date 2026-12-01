import _src_path  # noqa: F401  (src on sys.path)
import json
from pathlib import Path
import tempfile
import unittest

from oot_rando.randomizer import spoiler_report
from oot_rando.patching.item_replacements import prepare_shop_rewards, update_spoiler


class SpoilerReportTests(unittest.TestCase):
    def make_seed(self, root):
        root.mkdir(parents=True)
        spoiler = {'schema_version': 1, 'seed_id': 'a' * 64, 'placements': [
            {'id': 'KokiriForest#1', 'location': 'KokiriForest — chest 1', 'item': 'Progressive Hookshot',
             'actor': 'Item_Hookshot', 'before': 'TBox_Rupee_Green', 'source': 'chest', 'sphere': 2,
             'ap_locations': ['KF Midos Top Left Chest'], 'category': 'full_chests'},
            {'id': 'boss#Barinade', 'location': 'Barinade', 'item': 'Boss Key (Forest Temple)',
             'actor': 'Item_Dungeon_BossKey', 'before': 'Item_Stone_Water', 'source': 'boss', 'sphere': None,
             'category': 'full_boss'}],
            'playthrough': [{'sphere': 0, 'items': ['KF Midos Top Left Chest : Progressive Hookshot']}]}
        checks = {'checks': [{'id': 'KokiriForest#1', 'zone': 'KokiriForest', 'region': 'Kokiri Forest',
                              'name': 'KF Midos Top Left Chest'}]}
        (root / 'spoiler.json').write_text(json.dumps(spoiler), encoding='utf-8')
        (root / 'checks.json').write_text(json.dumps(checks), encoding='utf-8')
        (root / 'manifest.json').write_text(json.dumps({'settings': {'seed': 'seedname'}}), encoding='utf-8')

    def test_report_translates_items_and_groups_by_zone(self):
        with tempfile.TemporaryDirectory() as directory:
            seed = Path(directory) / 'OoT_Randomizer_x'
            self.make_seed(seed)
            report = spoiler_report.load_report(seed)
            rows = {r['id']: r for r in report['rows']}
            self.assertEqual(rows['KokiriForest#1']['item'], 'Hookshot')
            self.assertEqual(rows['KokiriForest#1']['original'], 'Green Rupee')
            self.assertEqual(rows['KokiriForest#1']['region'], 'Kokiri Forest')
            self.assertEqual(rows['boss#Barinade']['item'], 'Boss Key — Forest Temple')
            self.assertEqual(report['playthrough'][0]['items'], [('KF Midos Top Left Chest', 'Hookshot')])
            text = spoiler_report.render_text(report)
            self.assertIn('Seed: seedname', text)
            self.assertIn('[Kokiri Forest]', text)
            self.assertIn('KF Midos Top Left Chest [Chest]: Hookshot  (sphere 2)', text)

    def test_installed_copy_finds_generated_spoiler(self):
        with tempfile.TemporaryDirectory() as directory:
            generated = Path(directory) / 'seeds' / 'OoT_Randomizer_x'
            self.make_seed(generated)
            installed = Path(directory) / 'mods' / 'OoT_Randomizer_x'
            installed.mkdir(parents=True)
            with self.assertRaises(FileNotFoundError):
                spoiler_report.load_report(installed)
            report = spoiler_report.load_report(installed, [Path(directory) / 'seeds'])
            self.assertEqual(len(report['rows']), 2)

    def test_preserved_rupee_is_not_an_invalid_playthrough_sphere(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            spoiler = {'seed_id': 'a' * 64, 'placements': [], 'playthrough': []}
            update_spoiler(spoiler, None, {}, [], {
                'configured': {'Rupee (1)': 'Rupees (200)'},
                'greg_exception': ('Banc/KokiriForest/Map.bcett.byml.zs', '123')})
            (path / 'spoiler.json').write_text(json.dumps(spoiler), encoding='utf-8')
            report = spoiler_report.load_report(path)
            self.assertEqual(report['playthrough'], [])
            text = spoiler_report.render_text(report)
            self.assertIn('Map.bcett.byml.zs', text)
            self.assertIn('123', text)

    def test_cosmetic_pot_replacement_keeps_its_source_type(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            spoiler = {'placements': [{'id': 'KokiriForest#1#Drop', 'category': 'pots',
                                       'item': 'Bombs (5)', 'after': 'Obj_RandoDrop_Bomb5'}]}
            (path / 'spoiler.json').write_text(json.dumps(spoiler), encoding='utf-8')
            row = spoiler_report.load_report(path)['rows'][0]
            self.assertEqual((row['kind'], row['item']), ('Pot', 'Bombs (5)'))

    def test_custom_shop_event_and_world_rewards_reach_text_output(self):
        event_path = 'Event/EventFlow/Scrub.bfevfl.zs'
        rules = {'Rupee (1)': ['Bombs (5)', 'Arrows (30)']}
        full = {
            'placements': [
                {'id': 'shop#1', 'item': 'Rupee (1)', 'folder': 'Market',
                 'form': 'shop', 'after': 'Shop_Rando_TBox_Rupee_Green'},
                {'id': 'scrub#1', 'item': 'Rupee (1)', 'folder': 'Market',
                 'after': 'TBox_Rupee_Green'},
            ],
            'matches': {'scrub#1': {'variants': [
                {'resource': event_path, 'event': 'Event0', 'param': 'ItemName'}]}},
            'spoiler': [
                {'id': 'shop#1', 'item': 'Rupee (1)', 'ap_item': 'Rupee (1)',
                 'actor': 'Shop_Rando_TBox_Rupee_Green', 'source': 'shop', 'location': 'Shop'},
                {'id': 'scrub#1', 'item': 'Rupee (1)', 'ap_item': 'Rupee (1)',
                 'actor': 'TBox_Rupee_Green', 'source': 'scrub', 'location': 'Scrub'},
            ],
        }
        prepare_shop_rewards(full, 'custom', rules)
        world = {'placements': [{'id': 'KokiriForest#pot', 'hash': '1', 'category': 'pots',
                                 'after': 'Obj_Rupee_Green', 'resources': []}]}
        spoiler = {'placements': [dict(row) for row in full['spoiler']] + [
            dict(world['placements'][0])],
            'playthrough': [{'sphere': 0, 'items': ['Scrub : Rupee (1)']}]}
        stats = {'configured': rules,
                 'assignments': [(('event', event_path, 'Event0', 'ItemName'), 'Arrows (30)')]}
        update_spoiler(spoiler, full, world, [], stats)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / 'spoiler.json').write_text(json.dumps(spoiler), encoding='utf-8')
            report = spoiler_report.load_report(path)
            rows = {row['id']: row for row in report['rows']}
            self.assertEqual((rows['shop#1']['kind'], rows['shop#1']['item']), ('Shop', 'Bombs (5)'))
            self.assertEqual((rows['scrub#1']['kind'], rows['scrub#1']['item']),
                             ('Business scrub', 'Arrows (30)'))
            self.assertEqual((rows['KokiriForest#pot']['kind'], rows['KokiriForest#pot']['item']),
                             ('Pot', 'Bombs (5)'))
            self.assertEqual(report['playthrough'][0]['items'], [('Scrub', 'Arrows (30)')])
            self.assertIn('Scrub: Arrows (30)', spoiler_report.render_text(report))


if __name__ == '__main__':
    unittest.main()
