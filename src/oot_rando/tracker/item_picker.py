"""The Map Tracker's item picker: what a player saw at a check (a shop shelf…), chosen on copies
of the game's Collection, Equipment and Items screens, plus an "Other" page for the rest.

Pure data (no Tk). The icons are the player's own game's (``UI/Tex/Icon/<name>``, read at run
time like the map pictures); nothing of the game is stored here but names. A slot is
``(x, y, width, height, key, label)`` in the picker's own units (a 1000 x 600 page), placed as the
remake's pause screens place them (screenshots of 01/12). ``key``: ``Icon/<name>`` (an item
icon), ``UI/<name>`` (pause-screen art) or ``shape:<kind>:<colour>`` (drawn: the medallions,
stones and songs have no flat icon in the game, its menu shows models).

A check's chosen item is kept with the seed's notes as ``item:<key>`` (tracker set_note).
"""

PREFIX = 'item:'

# The pages, as the game draws them: a part of the pause menu's background (``MenuBgA_00``,
# ``crop``: its left and right as fractions of the texture's width) and on it each slot's frame
# (``MenuBtnBase_<frame>``). Coordinates are pixels of that crop with the texture 3066 wide (the
# size the tracker keeps); ``flip``: a box of the crop drawn upside down (the Items screen's
# middle column, whose texture holds the arrows above the bow, the screen below). Slot:
# ``(x0, y0, x1, y1, frame, key, label)``; frame None: the background's own panel.
TEXTURE_WIDTH = 3066

COLLECTION = (
    (62, 128, 262, 348, 13, 'Icon/Item_Token_Gold', 'Gold Skulltula Token'),
    (276, 128, 462, 318, 13, 'UI/MapIconCollectHeartPiece_00', 'Piece of Heart'),
    (58, 365, 268, 522, 19, 'Icon/Item_Ocarina_Fairy', 'Fairy Ocarina'),
    (58, 532, 268, 690, 19, 'Icon/Item_Ocarina_Time', 'Ocarina of Time'),
    (283, 332, 460, 452, 21, 'Icon/Item_FairyBless_MP', 'Magic'),
    (283, 457, 460, 572, 21, 'Icon/Item_FairyBless_MPDouble', 'Double Magic'),
    (283, 577, 460, 690, 21, 'Icon/Item_FairyBless_DefenseDouble', 'Double Defense'),
    (474, 128, 604, 248, 15, 'Icon/Armor_Child_Gauntlet_Goron', "Goron's Bracelet"),
    (474, 252, 604, 384, 15, 'Icon/Item_Scale_Silver', 'Silver Scale'),
    (474, 388, 604, 518, 16, 'Icon/Item_Token_Gerudo', "Gerudo's Card"),
    (474, 522, 604, 690, 23, 'Icon/Armor_Adult_Gauntlet_Silver', 'Silver Gauntlets'),
    *((612, 142 + i * 89, 706, 226 + i * 89, 25, key, label) for i, (key, label) in enumerate((
        ('Icon/Item_Wallet_Medium', 'Wallet'), ('Icon/Item_Quiver_Medium', 'Quiver'),
        ('Icon/Item_BulletBag_Medium', 'Bullet Bag'), ('Icon/Item_BombBag_Medium', 'Bomb Bag'),
        ('Icon/Item_NutBag_Medium', 'Deku Nut Bag'), ('Icon/Item_StickBag_Medium', 'Deku Stick Bag')))),
)

EQUIPMENT = (
    (88, 250, 218, 385, 16, 'Icon/Armor_Child_Mask_Spooky', 'Mask'),
    (232, 250, 362, 385, 16, 'Icon/Armor_GlassTruth', 'Lens of Truth'),
    (88, 430, 218, 575, 24, 'Icon/Armor_Adult_HeavyBoot', 'Iron Boots'),
    (232, 430, 362, 575, 24, 'Icon/Armor_Adult_HoverBoot', 'Hover Boots'),
    (165, 592, 290, 700, 15, 'Icon/Item_AgonyStone', 'Stone of Agony'),
    (930, 155, 1035, 345, 14, 'Icon/Weapon_Sword_Kokiri', 'Kokiri Sword'),
    (1050, 155, 1155, 345, 14, 'Icon/Weapon_Sword_Master', 'Master Sword'),
    (1170, 155, 1275, 345, 14, 'Icon/Weapon_Sword_Biggoron', "Biggoron's Sword"),
    (925, 358, 1043, 520, 23, 'Icon/Weapon_Shield_Deku', 'Deku Shield'),
    (1045, 358, 1163, 520, 23, 'Icon/Weapon_Shield_Hylian', 'Hylian Shield'),
    (1165, 358, 1280, 520, 23, 'Icon/Weapon_Shield_Mirror', 'Mirror Shield'),
    (925, 532, 1040, 668, 26, 'Icon/Armor_Adult_Normal', 'Kokiri Tunic'),
    (1042, 532, 1160, 668, 26, 'Icon/Armor_Adult_Goron', 'Goron Tunic'),
    (1162, 532, 1282, 668, 26, 'Icon/Armor_Adult_Zora', 'Zora Tunic'),
)
# The oval where the game shows Link: the name of the item under the pointer.
EQUIPMENT_OVAL = (380, 60, 905, 733)

ITEMS = (
    (80, 120, 190, 290, 5, 'Icon/Item_DekuStick', 'Deku Stick'),
    (185, 120, 300, 240, 4, 'Icon/Weapon_Range_SlingShot', 'Slingshot'),
    (78, 295, 190, 375, 11, 'Icon/Item_MagicBean', 'Magic Bean'),
    (190, 245, 305, 375, 6, 'Icon/Item_Boomerang', 'Boomerang'),
    (78, 405, 190, 515, 13, 'Icon/Item_Bomb', 'Bomb'),
    (195, 405, 305, 515, 13, 'Icon/Item_Bombchu', 'Bombchu'),
    (80, 525, 190, 610, 17, 'Icon/Item_DekuNut', 'Deku Nut'),
    (190, 525, 290, 610, 17, 'Icon/Item_DekuSeed', 'Deku Seeds'),
    (350, 100, 515, 275, 2, 'Icon/Weapon_Range_Bow', 'Bow'),
    (350, 285, 515, 345, 3, 'Icon/Item_Arrow_Fire', 'Fire Arrow'),
    (350, 350, 515, 410, 3, 'Icon/Item_Arrow_Ice', 'Ice Arrow'),
    (350, 415, 515, 470, 3, 'Icon/Item_Arrow_Light', 'Light Arrow'),
    (530, 100, 705, 330, 0, 'Icon/Item_Hammer', 'Megaton Hammer'),
    (545, 335, 690, 465, 1, 'Icon/Item_Hookshot', 'Hookshot'),
    (295, 495, 395, 615, 15, 'Icon/Item_DinFire', "Din's Fire"),
    (400, 495, 500, 615, 15, 'Icon/Item_FaroreWind', "Farore's Wind"),
    (505, 495, 605, 615, 15, 'Icon/Item_NayruLove', "Nayru's Love"),
    (610, 505, 705, 605, 8, 'Icon/Item_ClaimCheck', 'Trade item'),
    *((85 + i * 105, 620, 180 + i * 105, 712, 26, key, label) for i, (key, label) in enumerate((
        ('Icon/Item_Bottle', 'Bottle'), ('Icon/Item_Bottle_RedPotion', 'Red Potion'),
        ('Icon/Item_Bottle_GreenPotion', 'Green Potion'), ('Icon/Item_Bottle_BluePotion', 'Blue Potion'),
        ('Icon/Item_Bottle_Fairy', 'Fairy')))),
)

_DRAWN = (
    ('shape:medallion:#3c8f4a', 'Forest Medallion'), ('shape:medallion:#b8553a', 'Fire Medallion'),
    ('shape:medallion:#3a74b8', 'Water Medallion'), ('shape:medallion:#b8923a', 'Spirit Medallion'),
    ('shape:medallion:#744ca0', 'Shadow Medallion'), ('shape:medallion:#d8c84e', 'Light Medallion'),
    ('shape:stone:#3c9a5c', 'Kokiri Emerald'), ('shape:stone:#b8463c', 'Goron Ruby'),
    ('shape:stone:#3c6fb8', "Zora's Sapphire"),
    ('shape:song:#9b6ad0', "Zelda's Lullaby"), ('shape:song:#c8843a', "Epona's Song"),
    ('shape:song:#3ca85a', "Saria's Song"), ('shape:song:#e0c040', "Sun's Song"),
    ('shape:song:#4aa0d8', 'Song of Time'), ('shape:song:#6a7a8a', 'Song of Storms'),
    ('shape:song:#2f9a4a', 'Minuet of Forest'), ('shape:song:#c8402a', 'Bolero of Fire'),
    ('shape:song:#2a6ac8', 'Serenade of Water'), ('shape:song:#d8a030', 'Requiem of Spirit'),
    ('shape:song:#7a3aa8', 'Nocturne of Shadow'), ('shape:song:#e8d860', 'Prelude of Light'),
    ('shape:heart:#d63939', 'Heart Container'),
)

# Icons of the game not on the three screens (names from tools/icon_survey.py, 01/12).
_OTHER_ICONS = (
    ('Item_Dungeon_SmallKey', 'Small Key'), ('Item_Dungeon_BossKey', 'Boss Key'),
    ('Item_Dungeon_Map', 'Dungeon Map'), ('Item_Dungeon_Compass', 'Compass'),
    ('Obj_Rupee_Green', 'Green Rupee'), ('Obj_Rupee_Blue', 'Blue Rupee'), ('Obj_Rupee_Red', 'Red Rupee'),
    ('Obj_Rupee_Purple', 'Purple Rupee'), ('Obj_Rupee_Gold', 'Gold Rupee'),
    ('Item_Arrow_Normal', 'Arrows'), ('Item_Longshot', 'Longshot'), ('Item_Scale_Gold', 'Golden Scale'),
    ('Armor_Adult_Gauntlet_Gold', 'Golden Gauntlets'), ('Weapon_Sword_Giant', "Giant's Knife"),
    ('Weapon_Sword_BrokenGiant', "Broken Giant's Knife"),
    ('Item_Wallet_Large', "Giant's Wallet"), ('Item_Quiver_Large', 'Big Quiver'),
    ('Item_BulletBag_Large', 'Biggest Bullet Bag'), ('Item_BombBag_Large', 'Biggest Bomb Bag'),
    ('Item_NutBag_Large', 'Biggest Deku Nut Bag'), ('Item_StickBag_Large', 'Biggest Deku Stick Bag'),
    ('Item_Bottle_Milk', 'Milk'), ('Item_Bottle_HalfMilk', 'Half Milk'), ('Item_Bottle_Poe', 'Poe'),
    ('Item_Bottle_BigPoe', 'Big Poe'), ('Item_Bottle_Bug', 'Bugs'), ('Item_Bottle_Fish', 'Fish'),
    ('Item_Bottle_BlueFire', 'Blue Fire'), ('Item_Bottle_Letter', "Ruto's Letter"),
    ('Item_ZeldaLetter', "Zelda's Letter"), ('Item_WeirdEgg', 'Weird Egg'), ('Item_PocketEgg', 'Pocket Egg'),
    ('Item_PocketCucco', 'Pocket Cucco'), ('Item_AlarmCucco', 'Cucco'), ('Item_CojiroCucco', 'Cojiro'),
    ('Item_OddMushroom', 'Odd Mushroom'), ('Item_OddPowder', 'Odd Potion'), ('Item_PoacherSaw', "Poacher's Saw"),
    ('Item_BrokenSword', "Broken Goron's Sword"), ('Item_Prescription', 'Prescription'),
    ('Item_EyeballFrog', 'Eyeball Frog'), ('Item_EyeDrop', 'Eye Drops'), ('Item_ClaimCheck', 'Claim Check'),
    ('Armor_Child_Mask_Keaton', 'Keaton Mask'), ('Armor_Child_Mask_Skull', 'Skull Mask'),
    ('Armor_Child_Mask_Spooky', 'Spooky Mask'), ('Armor_Child_Mask_Bunny', 'Bunny Hood'),
    ('Armor_Child_Mask_Goron', 'Goron Mask'), ('Armor_Child_Mask_Zora', 'Zora Mask'),
    ('Armor_Child_Mask_Gerudo', 'Gerudo Mask'), ('Armor_Child_Mask_Truth', 'Mask of Truth'),
    ('Item_ScrubBusinessSeed', 'Deku Scrub seed'), ('Item_FishingRod', 'Fishing Rod'),
)


def _other():
    keys = [(key, label) for key, label in _DRAWN] + [('Icon/' + name, label) for name, label in _OTHER_ICONS]
    columns, side, gap = 10, 64, 6
    return tuple((24 + (i % columns) * (side + gap), 24 + (i // columns) * (side + gap),
                  24 + (i % columns) * (side + gap) + side, 24 + (i // columns) * (side + gap) + side, 13, key, label)
                 for i, (key, label) in enumerate(keys))


OTHER = _other()
# (title, crop of the menu background or None, flipped box or None, page size, slots)
SCREENS = (('Collection', (0.0, 0.25), None, (766, 733), COLLECTION),
           ('Equipment', (0.28, 0.72), None, (1349, 733), EQUIPMENT),
           ('Items', (0.75, 1.0), (340, 95, 520, 475), (767, 733), ITEMS),
           ('Other', None, None, (766, 733), OTHER))
FRAMES = sorted({slot[4] for *_, slots in SCREENS for slot in slots if slot[4] is not None})
LABELS = {key: label for *_, slots in SCREENS for *_, key, label in slots}


def icon_names():
    """The game icons the picker shows (``Icon/…`` keys), for the map pictures' background pass."""
    return sorted({key[5:] for key in LABELS if key.startswith('Icon/')})


def ui_names():
    return sorted({key[3:] for key in LABELS if key.startswith('UI/')})


def item_of(note):
    """The picker key in a check's note (``item:<key>``), or None for a text note / no note."""
    if isinstance(note, str) and note.startswith(PREFIX) and note[len(PREFIX):] in LABELS:
        return note[len(PREFIX):]
    return None


def label_of(note):
    """What to write for a note: the item's name for a picked item, else the text."""
    key = item_of(note)
    return LABELS[key] if key else note


def page_art(screen, menu, frames, brightness=2.2):
    """The picture behind a page (PIL RGBA at the page's size): its part of the menu background
    (``menu``: MenuBgA_00), lit as the game shows it, with every slot's frame (``frames``: frame
    number -> its MenuBtnBase mask image). None when ``menu`` is None (not read yet)."""
    from PIL import Image, ImageEnhance
    title, crop, flip, size, slots = screen
    if crop is None:                              # the Other page: the plain leather of the menu
        if menu is None:
            return None
        scale = menu.width / TEXTURE_WIDTH
        band = menu.crop((round(0.30 * menu.width), 0, round(0.36 * menu.width), round(menu.height * 0.06)))
        page = band.resize(size, Image.BILINEAR)
    else:
        if menu is None:
            return None
        scale = menu.width / TEXTURE_WIDTH
        part = menu.crop((round(crop[0] * menu.width), 0, round(crop[1] * menu.width), menu.height))
        page = part.resize(size, Image.LANCZOS) if part.size != tuple(size) else part
    base = Image.new('RGBA', page.size, (0, 0, 0, 255))
    base.alpha_composite(page.convert('RGBA'))
    page = ImageEnhance.Brightness(base).enhance(brightness)
    if flip:
        page.paste(page.crop(flip).transpose(Image.FLIP_TOP_BOTTOM), flip[:2])
    for x0, y0, x1, y1, frame, *_ in slots:
        mask = frames.get(frame)
        if mask is None:
            continue
        shape = mask.getchannel('R') if mask.getchannel('G').getextrema() == (0, 0) else mask.getchannel('A')
        box = shape.getbbox()
        shape = shape.crop(box).resize((x1 - x0, y1 - y0), Image.LANCZOS)
        tile = Image.new('RGBA', shape.size, (40, 30, 20, 255))
        tile.putalpha(shape.point(lambda v: int(v * 0.9)))
        page.alpha_composite(tile, (x0, y0))
    return page


def drawn(key, size):
    """A ``shape:`` key drawn smooth (4x, scaled down): an RGBA PIL image ``size`` square."""
    from PIL import Image, ImageDraw
    _, kind, colour = key.split(':', 2)
    k, s = 4, size * 4
    image = Image.new('RGBA', (s, s))
    draw = ImageDraw.Draw(image)
    dark = '#1f2a24'
    if kind == 'medallion':
        draw.ellipse((s * .12, s * .12, s * .88, s * .88), fill='#d9b45a', outline=dark, width=2 * k)
        draw.ellipse((s * .26, s * .26, s * .74, s * .74), fill=colour, outline=dark, width=k)
    elif kind == 'stone':
        draw.polygon(((s / 2, s * .08), (s * .86, s * .45), (s / 2, s * .92), (s * .14, s * .45)),
                     fill=colour, outline=dark, width=2 * k)
        draw.polygon(((s / 2, s * .22), (s * .7, s * .45), (s / 2, s * .6), (s * .3, s * .45)), fill='#ffffff60')
    elif kind == 'song':
        draw.ellipse((s * .18, s * .58, s * .52, s * .86), fill=colour, outline=dark, width=k)
        draw.rectangle((s * .46, s * .14, s * .54, s * .72), fill=colour, outline=dark, width=k)
        draw.polygon(((s * .5, s * .14), (s * .84, s * .26), (s * .84, s * .4), (s * .5, s * .3)),
                     fill=colour, outline=dark, width=k)
    elif kind == 'heart':
        draw.ellipse((s * .1, s * .16, s * .52, s * .58), fill=colour)
        draw.ellipse((s * .48, s * .16, s * .9, s * .58), fill=colour)
        draw.polygon(((s * .12, s * .44), (s * .88, s * .44), (s / 2, s * .9)), fill=colour)
    return image.resize((size, size), Image.LANCZOS)
