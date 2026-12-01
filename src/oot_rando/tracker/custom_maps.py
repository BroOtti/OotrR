"""Map pictures the game does not have, kept outside the repo and the releases.

Two kinds, both shown like the game's own maps (pins, links, groups and status on top):

* a **map pack**: pictures a player imports (``Import map pack…``), kept in the tracker's local
  data (``state_dir()/map_pack``): ``pack.json`` plus the image files. The pack says for each
  map which picture it shows and how the picture lines up with the game's coordinates
  (``calibration``: the world x/z of the picture's centre and the metres its height spans, as
  for the game's maps). Packs are made with the pin editor (picture, line-up, Export map pack).
* **placeholders**: our own sketches of areas with no map at all, drawn at run time from
  outlines in game coordinates (``placeholder_maps.json``, shipped with the tracker): used when
  no pack picture is set for the map.
"""
import json
import math
import random
import shutil
import zipfile
from pathlib import Path

PACK_FILE = 'pack.json'
PACK_VERSION = 1
IMAGE_TYPES = ('.png', '.jpg', '.jpeg', '.webp')
MAX_IMAGE_BYTES = 40 * 1024 * 1024
PLACEHOLDERS = Path(__file__).with_name('placeholder_maps.json')


class PackError(ValueError):
    """A map pack that cannot be used (the message says why, for the player)."""


def _safe_name(name):
    """A plain file name (no folders, no '..'), or None."""
    name = Path(str(name)).name
    if not name or name in ('.', '..') or Path(name).suffix.lower() not in IMAGE_TYPES:
        return None
    return name


def _valid_floors(value, exists=lambda name: True):
    """[{'name', 'image', 'min_y', 'max_y'}] of a dungeon picture's floors (each its own picture,
    all in one frame: the map's calibration), bottom first; [] if none is usable."""
    floors = []
    for level in value or ():
        try:
            name, image = str(level['name']), _safe_name(level.get('image'))
            low, high = float(level.get('min_y', -1e9)), float(level.get('max_y', 1e9))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if image and exists(image):
            floors.append({'name': name, 'image': image, 'min_y': low, 'max_y': high})
    return floors


def level_of(levels, y):
    """The floor (name) whose heights hold ``y``, else the first."""
    if y is not None:
        for level in levels:
            if level.get('min_y', -1e9) <= y < level.get('max_y', 1e9):
                return level['name']
    return levels[0]['name'] if levels else None


def _valid_calibration(value):
    try:
        x, z, height = float(value['x']), float(value['z']), float(value['height'])
    except (KeyError, TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x, z, height)) or height <= 0:
        return None
    return {'x': x, 'z': z, 'height': height}


class CustomMaps:
    """The map pack in ``folder`` (created when a picture is first set)."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.maps = {}
        self.images = {}
        self.version = 0
        self.load()

    # ---- the pack on disk --------------------------------------------------------------
    def load(self):
        self.maps, self.images = {}, {}
        try:
            data = json.loads((self.folder / PACK_FILE).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = {}
        for name, entry in (data.get('maps') or {}).items():
            image, calibration = _safe_name((entry or {}).get('image')), _valid_calibration((entry or {}).get('calibration'))
            if image and calibration and (self.folder / image).is_file():
                self.maps[str(name)] = {'image': image, 'calibration': calibration}
                floors = _valid_floors(entry.get('floors'), lambda f: (self.folder / f).is_file())
                if floors:
                    self.maps[str(name)]['floors'] = floors
                if entry.get('overlay'):
                    self.maps[str(name)]['overlay'] = True
        self.name = str(data.get('name') or '')
        self.version += 1

    def save(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        data = {'version': PACK_VERSION, 'name': self.name, 'maps': dict(sorted(self.maps.items()))}
        temporary = self.folder / (PACK_FILE + '.tmp')
        temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        temporary.replace(self.folder / PACK_FILE)
        self.version += 1

    # ---- reading ---------------------------------------------------------------------
    def has(self, map_name):
        return map_name in self.maps

    def calibration(self, map_name):
        entry = self.maps.get(map_name)
        return dict(entry['calibration']) if entry else None

    def overlay(self, map_name):
        """True when the pack's picture goes over the game's map (paths drawn on its trees…)."""
        return bool((self.maps.get(map_name) or {}).get('overlay'))

    def levels(self, map_name):
        """The floors of a map's pictures ([{'name', 'min_y', 'max_y', 'image'}], bottom first), or []."""
        return [dict(f) for f in (self.maps.get(map_name) or {}).get('floors') or ()]

    def image(self, map_name, floor=None):
        """The PIL image of a map's picture (of one floor), RGBA, or None."""
        entry = self.maps.get(map_name)
        if not entry:
            return None
        image = entry['image']
        for level in entry.get('floors') or ():
            if level['name'] == floor:
                image = level['image']
        key = (map_name, image)
        if key not in self.images:
            try:
                from PIL import Image
                with Image.open(self.folder / image) as opened:
                    self.images[key] = opened.convert('RGBA')
            except Exception:                    # noqa: BLE001 - a broken picture: no picture
                self.images[key] = None
        return self.images[key]

    # ---- editing (pin editor) -----------------------------------------------------------
    def set_picture(self, map_name, source, calibration):
        """Use the image file ``source`` for ``map_name`` (copied into the pack)."""
        source = Path(source)
        if source.suffix.lower() not in IMAGE_TYPES:
            raise PackError('Pick a PNG, JPG or WebP picture.')
        from PIL import Image
        with Image.open(source) as opened:
            opened.verify()
        stem = ''.join(c if c.isalnum() or c in '-_' else '_' for c in map_name) or 'map'
        name = stem + source.suffix.lower()
        self.folder.mkdir(parents=True, exist_ok=True)
        old = self.maps.get(map_name, {}).get('image')
        shutil.copyfile(source, self.folder / name)
        if old and old != name and not any(e['image'] == old for n, e in self.maps.items() if n != map_name):
            (self.folder / old).unlink(missing_ok=True)
        self.maps[map_name] = {'image': name, 'calibration': _valid_calibration(calibration)}
        self.images = {k: v for k, v in self.images.items() if k[0] != map_name}
        self.save()

    def set_calibration(self, map_name, calibration):
        calibration = _valid_calibration(calibration)
        if map_name in self.maps and calibration:
            self.maps[map_name]['calibration'] = calibration
            self.save()

    def files(self, entry=None):
        """Every picture file of one entry (or of the pack)."""
        entries = [entry] if entry else list(self.maps.values())
        return {f for e in entries for f in [e['image']] + [level['image'] for level in e.get('floors') or ()]}

    def remove(self, map_name):
        entry = self.maps.pop(map_name, None)
        if entry:
            for name in self.files(entry) - self.files():
                (self.folder / name).unlink(missing_ok=True)
            self.images = {k: v for k, v in self.images.items() if k[0] != map_name}
            self.save()

    def clear(self):
        """Remove the whole pack (every picture)."""
        for name in self.files():
            (self.folder / name).unlink(missing_ok=True)
        self.maps, self.images, self.name = {}, {}, ''
        (self.folder / PACK_FILE).unlink(missing_ok=True)
        self.version += 1

    # ---- sharing ------------------------------------------------------------------------
    def export_pack(self, target, name=''):
        """Write the pack as a zip (``pack.json`` and the pictures) to ``target``."""
        if not self.maps:
            raise PackError('This pack has no pictures yet: set a picture for a map first.')
        data = {'version': PACK_VERSION, 'name': name or self.name, 'maps': dict(sorted(self.maps.items()))}
        with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(PACK_FILE, json.dumps(data, indent=1, ensure_ascii=False) + '\n')
            for image in sorted(self.files()):
                archive.write(self.folder / image, image)

    def import_pack(self, source):
        """Add the maps of the zip ``source`` (its pictures replace ours for the same maps).
        Returns the number of maps imported. Nothing but pictures and ``pack.json`` is read."""
        try:
            archive = zipfile.ZipFile(source)
        except (OSError, zipfile.BadZipFile) as error:
            raise PackError(f'Not a map pack (a .zip): {error}') from error
        with archive:
            names = {Path(i.filename).name: i for i in archive.infolist() if not i.is_dir()}
            if PACK_FILE not in names:
                raise PackError('Not a map pack: it has no pack.json.')
            try:
                data = json.loads(archive.read(names[PACK_FILE]).decode('utf-8'))
            except (ValueError, UnicodeDecodeError) as error:
                raise PackError(f'The pack.json of this pack cannot be read: {error}') from error
            wanted = {}

            def usable(image):
                return image in names and names[image].file_size <= MAX_IMAGE_BYTES
            for map_name, entry in (data.get('maps') or {}).items():
                image, calibration = _safe_name((entry or {}).get('image')), _valid_calibration((entry or {}).get('calibration'))
                if image and calibration and usable(image):
                    wanted[str(map_name)] = (image, calibration, _valid_floors((entry or {}).get('floors'), usable))
            if not wanted:
                raise PackError('This pack has no usable maps.')
            self.folder.mkdir(parents=True, exist_ok=True)
            from PIL import Image
            for image in {f for image, _, floors in wanted.values() for f in [image] + [l['image'] for l in floors]}:
                target = self.folder / image
                with archive.open(names[image]) as source_file, open(target, 'wb') as out:
                    shutil.copyfileobj(source_file, out)
                try:
                    with Image.open(target) as opened:
                        opened.verify()
                except Exception as error:      # noqa: BLE001
                    target.unlink(missing_ok=True)
                    wanted = {m: (v[0], v[1], [l for l in v[2] if l['image'] != image])
                              for m, v in wanted.items() if v[0] != image}
            overlays = {str(m) for m, e in (data.get('maps') or {}).items() if (e or {}).get('overlay')}
            for map_name, (image, calibration, floors) in wanted.items():
                self.maps[map_name] = {'image': image, 'calibration': calibration}
                if floors:
                    self.maps[map_name]['floors'] = floors
                if map_name in overlays:
                    self.maps[map_name]['overlay'] = True
            if data.get('name'):
                self.name = str(data['name'])
            self.images = {}
            self.save()
            return len(wanted)


# ---- lining a picture up -----------------------------------------------------------------
def laid_over(base, base_calibration, top, top_calibration):
    """``base`` (PIL RGBA) with ``top`` drawn over it where the two calibrations put it."""
    from PIL import Image
    result = base.convert('RGBA').copy()
    metres = base_calibration['height'] / base.height
    top_metres = top_calibration['height'] / top.height
    scale = top_metres / metres
    size = (max(1, round(top.width * scale)), max(1, round(top.height * scale)))
    left = top_calibration['x'] - top.width * top_metres / 2
    upper = top_calibration['z'] - top.height * top_metres / 2
    base_left = base_calibration['x'] - base.width * metres / 2
    base_top = base_calibration['z'] - base.height * metres / 2
    at = (round((left - base_left) / metres), round((upper - base_top) / metres))
    layer = Image.new('RGBA', result.size, (0, 0, 0, 0))
    layer.paste(top.convert('RGBA').resize(size, Image.LANCZOS), at)
    result.alpha_composite(layer)
    return result


def picture_point(calibration, size, x, z):
    """The picture pixel (px, pz) shown at world (x, z) under ``calibration``."""
    metres = calibration['height'] / size[1]
    left = calibration['x'] - size[0] * metres / 2
    top = calibration['z'] - size[1] * metres / 2
    return (x - left) / metres, (z - top) / metres


def lined_up(size, pairs):
    """The calibration that puts picture pixels on world points: ``pairs`` =
    [((px, pz), (x, z)), …], two or more (scale and offset; maps are never turned)."""
    (p1, w1), (p2, w2) = pairs[0], pairs[-1]
    pixels = math.dist(p1, p2)
    if pixels < 1e-6:
        raise PackError('The two points are the same spot on the picture: pick two points far apart.')
    metres = math.dist(w1, w2) / pixels
    if metres <= 0:
        raise PackError('The two checks are at the same place: pick two checks far apart.')
    left = sum(w[0] - p[0] * metres for p, w in pairs) / len(pairs)
    top = sum(w[1] - p[1] * metres for p, w in pairs) / len(pairs)
    return {'x': left + size[0] * metres / 2, 'z': top + size[1] * metres / 2, 'height': size[1] * metres}


def framing(points, size, margin=1.4):
    """A first calibration for a new picture: centred on ``points`` (the map's checks), wide
    enough to hold them (then lined up by hand)."""
    if not points:
        return {'x': 0.0, 'z': 0.0, 'height': 100.0}
    xs, zs = [p[0] for p in points], [p[1] for p in points]
    span = max(max(xs) - min(xs), (max(zs) - min(zs)) * size[0] / size[1], 20.0) * margin
    return {'x': (min(xs) + max(xs)) / 2, 'z': (min(zs) + max(zs)) / 2, 'height': span * size[1] / size[0]}


# ---- placeholders: our own sketches, drawn from outlines in game coordinates --------------------
INK, SAND, PAPER, DUNE, GHOST = (74, 50, 30), (238, 224, 180), (226, 210, 168), (205, 176, 96), (196, 176, 134)


def load_placeholders(path=PLACEHOLDERS):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8')).get('maps') or {}
    except (OSError, ValueError):
        return {}


def placeholder_levels(spec):
    """The floors of a sketched dungeon ([{'name', 'min_y', 'max_y'}], bottom first), or []."""
    return [{'name': str(f['name']), 'min_y': float(f.get('min_y', -1e9)), 'max_y': float(f.get('max_y', 1e9))}
            for f in spec.get('floors') or () if f.get('name')]


PATH_FILL, PATH_EDGE, PATH_INK = (222, 188, 122), (176, 132, 70), (92, 52, 26)


def _overlay_paths(size, shapes, scale, rng):
    """RGBA: the walkable paths as the game's maps draw them on trees or sand: a grainy tan
    floor, darker toward its edges, a dark brown ink rim and a soft shadow outside it."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    mask = Image.new('L', size, 0)
    for shape in shapes:
        ImageDraw.Draw(mask).polygon(shape, fill=255)
    shadow = mask.filter(ImageFilter.GaussianBlur(max(3, scale * 1.5))).point(lambda v: int(v * 0.55))
    image = Image.new('RGBA', size, (40, 26, 12, 0))
    image.putalpha(shadow)
    # the floor: tan with a fine grain, shaded toward the rim
    floor = Image.new('RGB', size, PATH_FILL)
    grain = Image.effect_noise(size, 18).point(lambda v: v - 128 + 128)
    floor = ImageChops.add(floor, Image.merge('RGB', (grain, grain, grain)), scale=1.0, offset=-128)
    inner = mask.filter(ImageFilter.GaussianBlur(max(2, scale * 1.2)))
    rim = ImageChops.subtract(mask, inner).point(lambda v: min(255, v * 3))
    floor = Image.composite(Image.new('RGB', size, PATH_EDGE), floor, rim)
    image.paste(floor, (0, 0), mask)
    draw = ImageDraw.Draw(image)
    width = max(2, int(scale * 0.7))
    for shape in shapes:
        draw.line(shape + [shape[0]], fill=PATH_INK + (255,), width=width, joint='curve')
    return image


def placeholder(spec, pixels_per_metre=8.0, seed=7, floor=None):
    """(PIL image, calibration) of a sketched map: ``spec`` = {'areas': [[[x, z], …], …],
    'paths': [[[x, z], …]], 'labels': [{'x', 'z', 'text'}], 'margin': metres}, or for a dungeon
    {'floors': [{'name', 'min_y', 'max_y', 'areas', …}], 'margin'}: one floor drawn (``floor``,
    else the first), every floor in the same frame."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    levels = spec.get('floors') or ()
    frame = [p for level in (levels or [spec]) for a in level.get('areas') or () for p in a]
    ghosts = []                                    # a dungeon's other floors, faint (as in game maps)
    if levels:
        level = next((l for l in levels if l.get('name') == floor), levels[0])
        ghosts = [a for other in levels if other is not level for a in other.get('areas') or () if len(a) >= 3]
        spec = dict(level, margin=spec.get('margin', 15.0), pixels_per_metre=spec.get('pixels_per_metre'))
    pixels_per_metre = float(spec.get('pixels_per_metre') or pixels_per_metre)
    areas = [a for a in spec.get('areas') or () if len(a) >= 3]
    every = frame + [p for path in spec.get('paths') or () for p in path]
    if not every:
        return None, None
    margin = float(spec.get('margin', 15.0))
    x0, x1 = min(p[0] for p in every) - margin, max(p[0] for p in every) + margin
    z0, z1 = min(p[1] for p in every) - margin, max(p[1] for p in every) + margin
    scale = pixels_per_metre
    width, height = max(int((x1 - x0) * scale), 16), max(int((z1 - z0) * scale), 16)
    rng = random.Random(seed)

    def px(point):
        return ((point[0] - x0) * scale, (point[1] - z0) * scale)

    def wobble(points, step=12.0, amp=1.6):
        out = []
        for a, b in zip(points, points[1:] + points[:1]):
            n = max(1, int(math.dist(a, b) / step))
            for k in range(n):
                t = k / n
                out.append((a[0] + (b[0] - a[0]) * t + rng.uniform(-amp, amp),
                            a[1] + (b[1] - a[1]) * t + rng.uniform(-amp, amp)))
        return out

    overlay = bool(spec.get('overlay'))           # drawn over the game's own map: no paper
    image = Image.new('RGBA' if overlay else 'RGB', (width, height), (0, 0, 0, 0) if overlay else PAPER)
    if ghosts:
        shade = Image.new('L', image.size, 0)
        for area in ghosts:
            ImageDraw.Draw(shade).polygon([px(p) for p in area], fill=255)
        shade = shade.filter(ImageFilter.GaussianBlur(max(2, scale)))
        image = Image.composite(Image.new('RGB', image.size, GHOST), image, shade.point(lambda v: int(v * 0.6)))
    shapes = [wobble([px(p) for p in area]) for area in areas]
    glow = Image.new('L', image.size, 0)
    for shape in shapes:
        ImageDraw.Draw(glow).polygon(shape, fill=255)
    glow = glow.filter(ImageFilter.GaussianBlur(max(4, scale * 3)))
    if overlay:                                    # paths drawn on the game's own map, like the pause screen's
        image = _overlay_paths(image.size, shapes, scale, rng)
        draw = ImageDraw.Draw(image)
    else:
        image = Image.composite(Image.new('RGB', image.size, DUNE), image, glow.point(lambda v: int(v * 0.5)))
        draw = ImageDraw.Draw(image)
        for shape in shapes:
            draw.polygon(shape, fill=SAND)
        for shape in shapes:
            draw.line(shape + [shape[0]], fill=INK, width=max(2, int(scale * 0.5)), joint='curve')
    for path in spec.get('paths') or ():
        points = [px(p) for p in path]
        for a, b in zip(points, points[1:]):
            n = max(1, int(math.dist(a, b) / (scale * 1.2)))
            for k in range(0, n, 2):
                t0, t1 = k / n, min((k + 1) / n, 1.0)
                draw.line([(a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0),
                           (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)],
                          fill=(140, 100, 60), width=max(1, int(scale * 0.3)))
    try:
        font = ImageFont.truetype('DejaVuSerif-Bold.ttf', max(10, int(scale * 2.2)))
    except OSError:
        try:
            font = ImageFont.truetype('georgiab.ttf', max(10, int(scale * 2.2)))
        except OSError:
            font = ImageFont.load_default()
    for label in spec.get('labels') or ():
        draw.text(px((label['x'], label['z'])), str(label.get('text', '')), fill=(60, 40, 24), font=font,
                  anchor='mm')
    calibration = {'x': (x0 + x1) / 2, 'z': (z0 + z1) / 2, 'height': z1 - z0}
    return image.convert('RGBA'), calibration
