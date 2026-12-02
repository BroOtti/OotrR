"""The Map Tracker's item picker: its pages and what a picked item changes."""
import _src_path  # noqa: F401  (src on sys.path)
import unittest

from oot_rando.tracker import item_picker as ip
from oot_rando.tracker import map_model as mm

# Icons the game has (tools/icon_survey.py, 01/12): every picker icon must be one of them.
SURVEY = set('''Animal_Fish_Bass Armor_Adult_Gauntlet_Gold Armor_Adult_Gauntlet_Silver Armor_Adult_Goron
Armor_Adult_HeavyBoot Armor_Adult_HoverBoot Armor_Adult_Normal Armor_Adult_Zora Armor_Child_Gauntlet_Goron
Armor_Child_Mask_Amiibo0 Armor_Child_Mask_Amiibo1 Armor_Child_Mask_Bunny Armor_Child_Mask_Gerudo Armor_Child_Mask_Goron
Armor_Child_Mask_Keaton Armor_Child_Mask_Skull Armor_Child_Mask_Spooky Armor_Child_Mask_Truth Armor_Child_Mask_Zora
Armor_GlassTruth Item_AgonyStone Item_AlarmCucco Item_Arrow_Fire Item_Arrow_Fire_PouchIcon Item_Arrow_Ice
Item_Arrow_Ice_PouchIcon Item_Arrow_Light Item_Arrow_Light_PouchIcon Item_Arrow_Normal Item_Arrow_Normal_PouchIcon
Item_Bomb Item_BombBag_Large Item_BombBag_Medium Item_BombBag_Small Item_Bombchu Item_Boomerang Item_Bottle
Item_Bottle_BigPoe Item_Bottle_BlueFire Item_Bottle_BluePotion Item_Bottle_Bug Item_Bottle_Fairy Item_Bottle_Fish
Item_Bottle_GreenPotion Item_Bottle_HalfMilk Item_Bottle_Letter Item_Bottle_Milk Item_Bottle_Poe Item_Bottle_RedPotion
Item_BrokenSword Item_BulletBag_Large Item_BulletBag_Medium Item_BulletBag_Small Item_ClaimCheck Item_CojiroCucco
Item_DekuNut Item_DekuSeed Item_DekuStick Item_DinFire Item_Dungeon_BossKey Item_Dungeon_Compass Item_Dungeon_Map
Item_Dungeon_SmallKey Item_EyeDrop Item_EyeballFrog Item_FairyBless_DefenseDouble Item_FairyBless_MP
Item_FairyBless_MPDouble Item_FaroreWind Item_FishingRod Item_Hammer Item_Hammer_PouchIcon Item_Hookshot Item_Longshot
Item_MagicBean Item_NayruLove Item_NutBag_Large Item_NutBag_Medium Item_NutBag_Small Item_Ocarina_Fairy
Item_Ocarina_Time Item_Ocarina_Time_PouchIcon Item_OddMushroom Item_OddPowder Item_PoacherSaw Item_PocketCucco
Item_PocketEgg Item_Prescription Item_Quiver_Large Item_Quiver_Medium Item_Quiver_Small Item_Scale_Gold
Item_Scale_Silver Item_ScrubBusinessSeed Item_StickBag_Large Item_StickBag_Medium Item_StickBag_Small Item_Token_Gerudo
Item_Token_Gold Item_Wallet_Large Item_Wallet_Medium Item_Wallet_Small Item_WeirdEgg Item_ZeldaLetter Obj_Rupee_Blue
Obj_Rupee_Gold Obj_Rupee_Green Obj_Rupee_Purple Obj_Rupee_Red Weapon_Range_Bow Weapon_Range_SlingShot
Weapon_Shield_Deku Weapon_Shield_Hylian Weapon_Shield_Mirror Weapon_Sword_Biggoron Weapon_Sword_BrokenGiant
Weapon_Sword_Giant Weapon_Sword_Kokiri Weapon_Sword_Master'''.split())


class PickerTests(unittest.TestCase):
    def test_pages_fit_and_icons_exist(self):
        self.assertEqual([screen[0] for screen in ip.SCREENS], ['Collection', 'Equipment', 'Items', 'Other'])
        for title, crop, flip, (width, height), slots in ip.SCREENS:
            for x0, y0, x1, y1, frame, key, label in slots:
                self.assertTrue(0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height, (title, label))
                self.assertTrue(frame is None or 0 <= frame <= 26, (title, label))
                self.assertTrue(key.startswith(('Icon/', 'UI/', 'shape:')), key)
        self.assertLessEqual(set(ip.icon_names()), SURVEY)

    def test_page_art_without_the_game(self):
        from PIL import Image
        self.assertIsNone(ip.page_art(ip.SCREENS[0], None, {}))
        menu = Image.new('RGBA', (ip.TEXTURE_WIDTH, 733), (60, 40, 20, 255))     # a stand-in texture
        frame = Image.new('RGBA', (467, 467), (0, 0, 0, 255))
        frame.paste((255, 0, 0, 255), (40, 40, 420, 420))
        for screen in ip.SCREENS:
            art = ip.page_art(screen, menu, {n: frame for n in ip.FRAMES})
            self.assertEqual(art.size, screen[3])

    def test_notes(self):
        self.assertEqual(ip.item_of('item:Icon/Weapon_Range_Bow'), 'Icon/Weapon_Range_Bow')
        self.assertEqual(ip.label_of('item:Icon/Weapon_Range_Bow'), 'Bow')
        self.assertIsNone(ip.item_of('a bow I think'))
        self.assertIsNone(ip.item_of('item:Icon/Nothing'))
        self.assertEqual(ip.label_of('a bow I think'), 'a bow I think')

    def test_shapes_draw(self):
        for key in ('shape:medallion:#3c8f4a', 'shape:stone:#3c9a5c', 'shape:song:#9b6ad0', 'shape:heart:#d63939'):
            image = ip.drawn(key, 32)
            self.assertEqual(image.size, (32, 32))
            self.assertIsNotNone(image.getbbox())

    def test_a_picked_item_makes_a_shop_green_or_red(self):
        row = {'id': 's', 'name': 'KF Shop Item 1', 'category': 'full_shop',
               'places': [{'map': 'KokiriForest_Child', 'area': 'KokiriForest', 'x': 0, 'z': 0, 'y': 0}]}
        blocked = {'s': {'access': 'blocked'}}
        plain = mm.markers([row], blocked, 'KokiriForest_Child')
        self.assertEqual(plain[0].status, 'inspectable')
        picked = mm.markers([row], blocked, 'KokiriForest_Child', notes={'s': 'item:Icon/Weapon_Range_Bow'})
        self.assertEqual(picked[0].status, 'blocked')
        open_ = mm.markers([row], {'s': {'access': 'available'}}, 'KokiriForest_Child',
                           notes={'s': 'item:Icon/Weapon_Range_Bow'})
        self.assertEqual(open_[0].status, 'available')
        done = mm.markers([row], {'s': {'completed': True}}, 'KokiriForest_Child', notes={'s': 'item:Icon/Weapon_Range_Bow'})
        self.assertEqual(done[0].status, 'cleared')


if __name__ == '__main__':
    unittest.main()
