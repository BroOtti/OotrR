"""Area maps under the tracker's pins: the pause-screen maps of the player's own game.

The game renders each area map from straight above (``Game/MapCaptureInfo``): a camera centred on
(X, Z) whose image is ``Height`` metres *wide*. Every texture is 2000 x 1440, so one pixel is
``Height / 2000`` metres and a check at (x, z) sits at
``(width / 2 + (x - X) / mpp, height / 2 + (z - Z) / mpp)``: no hand calibration. Which texture
goes with which map layout (``KokiriForest_Child`` -> ``KokiriForest_Child_00``) is in
``Game/MapMenuInfo``; its entries come in the same order as the capture entries.

Dungeons (``IsDungeon``) have one texture per floor, ``Dungeon/<name>_<floor>_[StateNN_]Main``
(B2 … 1F … 4F), all from the same camera. Which floor a check is on is decided from the floor shapes themselves (map_model.assign_floors).

Nothing from the game ships with OotrR: the maps are read from the player's .nup the first time an
area is opened, and kept as PNG files in the app's own folder (like the item icons).
"""
import json
import re
import sys
import threading
from pathlib import Path

MENU = 'Game/MapMenuInfo/MapMenuInfo.game__ui__MapMenuInfo.bgyml'
CAPTURE = 'Game/MapCaptureInfo/MapCaptureInfo.game__MapCaptureInfo.bgyml'
TEXTURE = 'UI/CustomTex/Map/{}.bntx.zs'      # {} = 'Field/<name>' or 'Dungeon/<name>'
TEXTURE_WIDTH, TEXTURE_HEIGHT = 2000, 1440     # every map texture
# The pause screen's paper behind the map (2619 x 1440, the map centred on it), from the UI archive.
PAPER_ARCHIVE = 'Common'
# Other pause-screen art from the same archive: the floor column, its cursor, the exit arrow.
UI_TEXTURES = ('LocalMapFloorBg', 'LocalMapFloorBg_Mask', 'FloorTabBtnCursorLine_00', 'FloorTabBtnCursorGlow_00',
               'MapIconArrow_00', 'MapIconArrowSh_00')
PAPER_GANON = ('GanonCastle', 'InsideGanonCastle', 'CrumblingGanonCastle')
PAPER_GERUDO = ('GerudoValley', 'GerudoFortress', 'HountedWasteland', 'DesertColossus', 'SpiritTemple',
                'GerudoTrainingGround')
FLOOR = re.compile(r'^(?:\d+/)?romfs/UI/CustomTex/Map/Dungeon/(.+?)_(B\d+|\d+F)_(?:State(\d+)_)?Main\.bntx\.zs$')
KEEP_WIDTH = 1000              # cached at half size: plenty for the tracker, half the memory
TABLE_VERSION = 3          # 3: Height spans the width on every map (was the height outside dungeons)


def floor_level(name):
    """'B2' -> -2, '1F' -> 1: floors sort from the bottom up."""
    return -int(name[1:]) if name.startswith('B') else int(name[:-1])


def dungeon_floors(members):
    """{dungeon texture name: [{'name': '1F', 'texture': 'Dungeon/<name>_1F_State00_Main'}, …]}
    (bottom floor first) from the member paths of the game package. A floor drawn in several
    states (rooms that change) shows its first one."""
    found = {}
    for member in members:
        match = FLOOR.match(member)
        if not match:
            continue
        dungeon, floor, state = match.group(1), match.group(2), int(match.group(3) or 0)
        texture = 'Dungeon/' + member.split('/Dungeon/', 1)[1][:-len('.bntx.zs')]
        known = found.setdefault(dungeon, {}).get(floor)
        if known is None or state < known[0]:
            found[dungeon][floor] = (state, texture)
    return {dungeon: [{'name': floor, 'texture': floors[floor][1]}
                      for floor in sorted(floors, key=floor_level)]
            for dungeon, floors in found.items()}


def table_from(menu, capture, floors=None):
    """{map layout: {texture, x, z, height}} from the two decoded files, ``height`` being the
    metres covered by the image's height. Dungeons (when ``floors`` lists their textures, see
    dungeon_floors) get ``floors`` instead of one texture."""
    menus = menu.get('MapMenuParamArray') or []
    captures = capture.get('MapCaptureParamArray') or []
    found = {}
    for entry, shot in zip(menus, captures):
        camera, height = shot.get('CameraPos') or {}, shot.get('Height')
        if not isinstance(height, (int, float)) or height <= 0 or 'X' not in camera or 'Z' not in camera:
            continue
        bancs, textures = entry.get('BancName') or [], entry.get('TextureName') or []
        # ``height`` here = metres covered by the image's height; the game's Height spans its width
        # (checked on Kokiri Forest, Kakariko and Hyrule Field landmarks, and every dungeon).
        place = {'x': float(camera['X']), 'z': float(camera['Z']),
                 'height': float(height) * TEXTURE_HEIGHT / TEXTURE_WIDTH}
        if shot.get('IsDungeon'):
            name = next((t for t in textures if t), '')
            levels = (floors or {}).get(name)
            if not levels:
                continue
            for banc in dict.fromkeys(b for b in bancs[:2] if b):
                found[banc] = dict(place, dungeon=True, floors=[dict(f) for f in levels])
            continue
        for age, banc in enumerate(bancs[:2]):
            texture = textures[age] if age < len(textures) else ''
            if banc and texture:
                found[banc] = dict(place, texture='Field/' + texture)
        adult = textures[1] if len(textures) > 1 else ''
        for change in entry.get('ChangeBancInfo') or []:         # e.g. KakarikoVillage_Adult_Alternative
            if change.get('BancName') and adult:
                found[change['BancName']] = dict(place, texture='Field/' + adult)
    return found


def world_rect(calibration, size):
    """(min x, min z, max x, max z) in metres covered by an image of ``size`` (w, h) pixels."""
    width, height = size
    metres = calibration['height'] / height
    half_w, half_h = width * metres / 2, height * metres / 2
    return (calibration['x'] - half_w, calibration['z'] - half_h,
            calibration['x'] + half_w, calibration['z'] + half_h)


def crop_box(calibration, size, world):
    """Pixel box of the image covering the world rectangle ``world`` (clamped to the image), and
    the world rectangle that box really covers: what to cut and where it goes on screen."""
    left, top, right, bottom = world_rect(calibration, size)
    metres = (right - left) / size[0]
    x0 = max(0, int((world[0] - left) / metres))
    y0 = max(0, int((world[1] - top) / metres))
    x1 = min(size[0], int((world[2] - left) / metres) + 1)
    y1 = min(size[1], int((world[3] - top) / metres) + 1)
    if x1 <= x0 or y1 <= y0:
        return None, None
    return (x0, y0, x1, y1), (left + x0 * metres, top + y0 * metres, left + x1 * metres, top + y1 * metres)


def paper_from(nup, name):
    """One paper texture (PIL image) decoded from the UI archive of the player's game."""
    import zstandard
    from oot_rando.tracker import ui_textures
    if not _ARCHIVE:                 # keep only the papers' raw data, not the whole archive
        data = zstandard.ZstdDecompressor().decompress(
            nup.read(nup.latest('romfs/' + ui_textures.ARCHIVES.format(PAPER_ARCHIVE))), max_output_size=1 << 30)
        for found, width, height, fmt, layout, raw in ui_textures.textures(data):
            if found.startswith('LocalMapPaper') or found in UI_TEXTURES:
                _ARCHIVE[found] = (width, height, fmt, layout, bytes(raw))
        del data
    if name not in _ARCHIVE:
        raise ValueError(f'{name} is not in the UI archive')
    return ui_textures.decode(*_ARCHIVE[name]).convert('RGBA')


def mask(image):
    """The shape of a piece of UI art: single-channel (BC4) textures hold it in red, others in alpha."""
    image = image.convert('RGBA')
    return image.getchannel('R') if image.getchannel('G').getextrema() == (0, 0) else image.getchannel('A')


def tinted(image, colour, size=None, opacity=1.0):
    """A single-colour image in the shape of ``image`` (the game tints its UI masks the same way)."""
    from PIL import Image
    shape = mask(image)
    if size:
        shape = shape.resize(size, Image.LANCZOS)
    if opacity < 1:
        shape = shape.point(lambda v: int(v * opacity))
    result = Image.new('RGBA', shape.size, colour)
    result.putalpha(shape)
    return result


def floor_panel(background, shape, size):
    """The pause screen's torn-paper floor column: shading from ``background``, outline from
    ``shape`` (both single-channel), in dark leather browns, at ``size``."""
    from PIL import Image
    light = mask(background).resize(size, Image.LANCZOS)
    r = light.point(lambda v: 25 + v * 0.42)
    g = light.point(lambda v: 16 + v * 0.30)
    b = light.point(lambda v: 8 + v * 0.18)
    result = Image.merge('RGB', (r, g, b)).convert('RGBA')
    result.putalpha(mask(shape).resize(size, Image.LANCZOS))
    return result


def on_paper(image, paper):
    """The map drawn in the middle of its paper, both at the map's scale: the paper is wider, so
    world_rect() of the result simply covers more ground around the same centre."""
    scale = image.height / paper.height
    if abs(scale - 1) > 0.001:
        paper = paper.resize((round(paper.width * scale), image.height))
    result = paper.copy()
    result.alpha_composite(image.convert('RGBA'), ((paper.width - image.width) // 2, 0))
    return result


_PAPER = {}
_PREFETCHED, _PREFETCH_LOCK = set(), threading.Lock()
_ARCHIVE = {}                    # UI archive textures, decoded once per process (all papers at once)


def paper_colour(image):
    """The colour of the map's own parchment, a shade darker: the background around the map, so
    its glowing edge fades into paper instead of black. Taken from the lightest opaque pixels
    (the paper, not the trees or the water)."""
    key = id(image)
    if key not in _PAPER:
        small = image.convert('RGBA').resize((100, 72))
        pixels = sorted((p for p in small.getdata() if p[3] > 240), key=lambda p: p[0] + p[1] + p[2])
        light = pixels[len(pixels) * 3 // 4:]
        if not light:
            _PAPER[key] = '#2b2b2b'
        else:
            r, g, b = (sorted(p[i] for p in light)[len(light) // 2] * 0.72 for i in range(3))
            _PAPER[key] = '#%02x%02x%02x' % (int(r), int(g), int(b))
    return _PAPER[key]


def contains_test(calibration, image, slack=3):
    """contains(x, z): is the point drawn (opaque) on ``image``, give or take ``slack`` pixels."""
    alpha = image.getchannel('A')
    width, height = image.size
    left, top, right, _ = world_rect(calibration, image.size)
    metres = (right - left) / width
    data = alpha.load()

    def contains(x, z):
        px, py = int((x - left) / metres), int((z - top) / metres)
        for dx in (0, -slack, slack):
            for dy in (0, -slack, slack):
                u, v = px + dx, py + dy
                if 0 <= u < width and 0 <= v < height and data[u, v] > 60:
                    return True
        return False
    return contains


class MapImages:
    """Area maps of one game package, extracted on first use into ``folder`` (background thread)."""

    def __init__(self, folder, nup):
        self.folder = Path(folder)
        self.nup = Path(nup) if nup else None
        self.table, self.status = None, ''
        self.images = {}                 # texture -> PIL image (loaded once)
        self.composites = {}             # (map texture, paper texture) -> map drawn on its paper
        self._busy = set()
        self._lock = threading.Lock()

    # ---- the table of maps ----------------------------------------------------------------
    def _key(self):
        stat = self.nup.stat()
        return {'version': TABLE_VERSION, 'nup': str(self.nup), 'size': stat.st_size, 'mtime': int(stat.st_mtime)}

    def load_table(self):
        """The calibration table, from the cache or read once from the game package."""
        if self.table is not None:
            return self.table
        if not self.nup or not self.nup.is_file():
            self.status = 'maps: set the game file (.nup) in Settings to see the area maps'
            self.table = {}
            return self.table
        cache = self.folder / 'maps.json'
        try:
            data = json.loads(cache.read_text(encoding='utf-8'))
            if data.get('key') == self._key():
                self.table = data['maps']
                return self.table
        except (OSError, ValueError, KeyError):
            pass
        try:
            from oot_rando.formats.inspect_nup import Nup
            from oot_rando.formats.inspect_resources import Byml
            nup = Nup(self.nup)
            try:
                read = (lambda path: Byml(nup.read(nup.latest('romfs/' + path))).root)
                self.table = table_from(read(MENU), read(CAPTURE), dungeon_floors(nup.entries))
            finally:
                nup.stream.close()
            self.folder.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({'key': self._key(), 'maps': self.table}, indent=1), encoding='utf-8')
        except Exception as error:      # no map images is not an error: the grid stays
            self.status = f'maps: could not read the map list ({error})'
            self.table = {}
        return self.table

    def calibration(self, map_name):
        return self.load_table().get(map_name)

    def floors(self, map_name):
        """Floor names of a dungeon, bottom first ([] for an overworld map)."""
        return [f['name'] for f in (self.calibration(map_name) or {}).get('floors') or ()]

    def paper(self, map_name):
        """The paper texture behind a map: the Ganon and Gerudo papers for their areas, the darker
        one for dungeons, the plain one elsewhere."""
        calibration = self.calibration(map_name) or {}
        if map_name.startswith(PAPER_GANON):
            return 'Paper/LocalMapPaper_Ganon_00'
        if map_name.startswith(PAPER_GERUDO):
            return 'Paper/LocalMapPaper_Gerudo_00'
        return 'Paper/LocalMapPaper_01' if calibration.get('floors') else 'Paper/LocalMapPaper_00'

    def texture(self, map_name, floor=None):
        calibration = self.calibration(map_name)
        if not calibration:
            return None
        if calibration.get('floors'):
            levels = calibration['floors']
            return next((f['texture'] for f in levels if f['name'] == floor), levels[0]['texture'])
        return calibration['texture']

    def floor_shapes(self, map_name, ready=None):
        """[(floor, contains(x, z))] for a dungeon, where ``contains`` tells whether a point of
        the world is drawn on that floor; None until every floor image is there."""
        calibration = self.calibration(map_name)
        if not calibration or not calibration.get('floors'):
            return None
        shapes = []
        for level in calibration['floors']:
            image = self._load(level['texture'], ready)
            if image is None:
                shapes.append(None)
            else:
                shapes.append((level['name'], contains_test(calibration, image)))
        return None if None in shapes else shapes

    # ---- one image ------------------------------------------------------------------------
    def image(self, map_name, ready=None, floor=None):
        """The PIL image of the map (of one floor of a dungeon), or None while it is being
        extracted (``ready()`` is then called from the worker thread) or when there is none."""
        texture = self.texture(map_name, floor)
        image = self._load(texture, ready) if texture else None
        if image is None:
            return None
        paper_name = self.paper(map_name)
        paper = self._load(paper_name, ready)
        if paper is None:
            return image                 # the paper comes a moment later (or never: plain colour)
        key = (texture, paper_name)
        if key not in self.composites:
            self.composites[key] = on_paper(image, paper)
        return self.composites[key]

    def ui_image(self, name, ready=None):
        """A piece of pause-screen art (UI_TEXTURES) as a PIL image, or None while it is extracted."""
        return self._load('UI/' + name, ready)

    def paper_image(self, map_name):
        """The paper alone (for the colour around it), or None."""
        return self.images.get(self.paper(map_name))

    def _load(self, texture, ready=None):
        if texture in self.images:
            return self.images[texture]
        path = self.folder / (texture.replace('/', '__') + '.png')
        if path.is_file():
            try:
                from PIL import Image
                with Image.open(path) as opened:
                    self.images[texture] = opened.convert('RGBA')
                return self.images[texture]
            except Exception:
                path.unlink(missing_ok=True)
        if texture.startswith(('Paper/', 'UI/')):
            return None          # one read of the whole UI archive: left to the background pass
        with self._lock:
            if texture in self._busy:
                return None
            self._busy.add(texture)
        threading.Thread(target=self._extract, args=(texture, path, ready), daemon=True).start()
        return None

    def textures(self):
        """Every texture the table names (area maps and dungeon floors)."""
        names = []
        for name in sorted({self.paper(m) for m in self.load_table()}):
            names.append(name)
        names += ['UI/' + name for name in UI_TEXTURES]
        for calibration in self.load_table().values():
            for name in [calibration.get('texture')] + [f['texture'] for f in calibration.get('floors') or ()]:
                if name and name not in names:
                    names.append(name)
        return names

    def prefetch(self, ready=None):
        """Extract every map not on disk yet, so that switching areas later is instant.

        The work runs in a separate process (``python -m oot_rando maps-extract``): decoding a map
        takes about a second of CPU that would otherwise freeze the window. Started once per game
        file; ``ready()`` is called (from a reader thread) after each map."""
        if getattr(self, '_prefetching', False) or not self.load_table():
            return
        with _PREFETCH_LOCK:                             # one background pass per game file, ever
            if self.nup in _PREFETCHED:
                return
            _PREFETCHED.add(self.nup)
        missing = [t for t in self.textures() if not (self.folder / (t.replace('/', '__') + '.png')).is_file()]
        if not missing:
            return
        self._prefetching = True
        threading.Thread(target=self._prefetch, args=(missing, ready), daemon=True).start()

    def _prefetch(self, textures, ready):
        import subprocess
        import sys
        from oot_rando.paths import FROZEN
        command = [sys.executable] + ([] if FROZEN else ['-m', 'oot_rando'])
        command += ['maps-extract', str(self.nup), str(self.folder)] + list(textures)
        done = 0
        self.status = f'Preparing the area maps from your game: 0/{len(textures)}…'
        try:
            with self._lock:
                self._busy.update(textures)
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            for line in process.stdout:
                kind, _, texture = line.strip().partition(' ')
                if kind in ('ok', 'fail'):
                    done += 1
                    with self._lock:
                        self._busy.discard(texture)
                    self.status = f'Preparing the area maps from your game: {done}/{len(textures)}…'
                    if ready:
                        ready()
            process.wait()
        except Exception as error:
            self.status = f'maps: could not prepare the maps ({error})'
        else:
            self.status = ''
        finally:
            with self._lock:
                self._busy.difference_update(textures)       # anything left: opened on demand
            if ready:
                ready()

    def _save(self, nup, texture, path):
        from PIL import Image
        from oot_rando.tracker.icon_extract import decode_icon_bytes
        if texture.startswith(('Paper/', 'UI/')):
            image = paper_from(nup, texture.split('/', 1)[1])
            if texture.startswith('Paper/'):     # the paper at the maps' scale; UI art as it is
                image = image.resize((round(image.width * KEEP_WIDTH / TEXTURE_WIDTH),
                                      round(image.height * KEEP_WIDTH / TEXTURE_WIDTH)), Image.LANCZOS)
            self.folder.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix('.tmp.png')
            image.save(temporary)
            temporary.replace(path)
            return
        image = decode_icon_bytes(nup.read(nup.latest('romfs/' + TEXTURE.format(texture))))
        if image.width > KEEP_WIDTH:
            image = image.resize((KEEP_WIDTH, round(image.height * KEEP_WIDTH / image.width)), Image.LANCZOS)
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix('.tmp.png')
        image.save(temporary)
        temporary.replace(path)

    def _extract(self, texture, path, ready):
        try:
            from oot_rando.formats.inspect_nup import Nup
            nup = Nup(self.nup)
            try:
                self._save(nup, texture, path)
            finally:
                nup.stream.close()
            if not getattr(self, '_prefetching', False):
                self.status = ''
        except Exception as error:
            self.status = f'maps: could not extract {texture} ({error})'
        finally:
            with self._lock:
                self._busy.discard(texture)
            if ready:
                ready()


def extract_main(argv):
    """``python -m oot_rando maps-extract GAME.nup FOLDER TEXTURE...``: decode map textures to PNG
    (run by MapImages.prefetch in its own process). Prints ``ok <texture>`` or
    ``fail <texture>`` per map, as each is done."""
    if len(argv) < 2:
        print('usage: maps-extract GAME.nup FOLDER TEXTURE...', file=sys.stderr)
        return 2
    from oot_rando.formats.inspect_nup import Nup
    images = MapImages(Path(argv[1]), Path(argv[0]))
    nup = Nup(images.nup)
    try:
        for texture in argv[2:]:
            path = images.folder / (texture.replace('/', '__') + '.png')
            try:
                if not path.is_file():
                    images._save(nup, texture, path)
                print('ok', texture, flush=True)
            except Exception:
                print('fail', texture, flush=True)
    finally:
        nup.stream.close()
    return 0
