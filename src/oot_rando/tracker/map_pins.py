"""Hand corrections of the Map Tracker's pins (``map_pins.json`` beside this file).

The game's own positions put most checks in the right place, but some need a hand: chests a few
centimetres apart that should show as separate squares, a check that sits on the wrong floor of a
dungeon, an actor parked far from where the player meets it. The corrections are plain numbers
written by the team with the pin editor (Map Tracker, with ``OOTRR_MAP_EDITOR=1``), not game
data, so they ship with OotrR and every player gets them.

File format (sorted, so changes read well in a diff)::

    {"version": 1,
     "pins": {"KokiriForest": {"KF Mido House Chest 3": {"x": -50.2, "z": -43.6},
                               "KF Storms Grotto Chest": {"hidden": true}},
              "InsideTheDekuTree": {"Deku Tree Lobby Chest": {"floor": "1F"}}}}

A check the game gives no place (an NPC gift, a reward…) can be put on a map by hand: its
correction then has ``maps`` (the maps it is added to) with ``x``/``z``, and ``floor`` in a dungeon::

    "KokiriForest": {"KF Gift from Saria": {"maps": ["KokiriForest_Child"], "x": -20.5, "z": 4.0}}

Links are buttons on a map that open another map, where the game moves on to another area (the
Deku Tree on Kokiri Forest opens Inside the Deku Tree)::

    "links": {"KokiriForest_Child": [{"to": "InsideTheDekuTree", "x": 102.0, "z": 30.5}]}

Keys: the area of the place (``KokiriForest``: the child and adult maps of an area share their
positions, so one correction serves both) and the check's name (stable from seed to seed, where
check ids are not). Fields: ``x``/``z`` (metres, the game's own axes), ``floor`` (a dungeon floor
name such as ``B1`` or ``2F``) and ``hidden`` (leave the map; the check is listed beside it).
"""
import copy
import json
from pathlib import Path

DEFAULT_PATH = Path(__file__).with_name('map_pins.json')
FIELDS = ('x', 'z', 'floor', 'hidden', 'maps')


class Pins:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self.pins = {}
        self.links = {}                  # map -> [{'to': map, 'x', 'z', 'floor'?}]
        self.version = 0                 # goes up on every change: views know to redraw
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            self.pins = {area: {name: {k: v for k, v in fix.items() if k in FIELDS}
                                for name, fix in checks.items() if isinstance(fix, dict)}
                         for area, checks in (data.get('pins') or {}).items() if isinstance(checks, dict)}
            self.links = {name: [dict(link) for link in links if isinstance(link, dict) and link.get('to')]
                          for name, links in (data.get('links') or {}).items() if isinstance(links, list)}
        except (OSError, ValueError, AttributeError):
            pass

    def get(self, area, name):
        return dict(self.pins.get(area, {}).get(name, {}))

    def set(self, area, name, **fields):
        """Change some fields of one correction; a field set to None is removed."""
        fix = self.pins.setdefault(area, {}).setdefault(name, {})
        for key, value in fields.items():
            if key not in FIELDS:
                raise ValueError(f'unknown pin field {key}')
            if value is None or value is False:
                fix.pop(key, None)
            else:
                fix[key] = round(value, 3) if isinstance(value, float) else list(value) if key == 'maps' else value
        if not fix:
            del self.pins[area][name]
            if not self.pins[area]:
                del self.pins[area]
        self.version += 1

    def reset(self, area, name):
        if self.pins.get(area, {}).pop(name, None) is not None:
            if not self.pins[area]:
                del self.pins[area]
            self.version += 1

    # ---- links ----------------------------------------------------------------------------
    def links_on(self, map_name):
        return list(self.links.get(map_name, ()))

    def add_link(self, map_name, to, x, z, floor=None):
        link = {'to': to, 'x': round(x, 3), 'z': round(z, 3)}
        if floor:
            link['floor'] = floor
        self.links.setdefault(map_name, []).append(link)
        self.version += 1
        return len(self.links[map_name]) - 1

    def move_link(self, map_name, index, x, z):
        self.links[map_name][index].update(x=round(x, 3), z=round(z, 3))
        self.version += 1

    def point_link(self, map_name, index, angle):
        """Which way the link's arrow points: degrees clockwise from up (0 = up, the game's own)."""
        link = self.links[map_name][index]
        if angle % 360:
            link['angle'] = angle % 360
        else:
            link.pop('angle', None)
        self.version += 1

    def rename_maps(self, into, placed=True):
        """Move links (and hand-placed checks) from the maps in ``into`` to the maps they fold into.
        True if anything changed."""
        changed = False
        for name in [n for n in self.links if n in into]:
            self.links.setdefault(into[name], []).extend(self.links.pop(name))
            changed = True
        for links in self.links.values():
            for link in links:
                if link['to'] in into:
                    link['to'] = into[link['to']]
                    changed = True
        for checks in self.pins.values() if placed else ():
            for fix in checks.values():
                if any(m in into for m in fix.get('maps') or ()):
                    fix['maps'] = list(dict.fromkeys(into.get(m, m) for m in fix['maps']))
                    changed = True
        if changed:
            self.version += 1
        return changed

    def remove_link(self, map_name, index):
        del self.links[map_name][index]
        if not self.links[map_name]:
            del self.links[map_name]
        self.version += 1

    def save(self):
        data = {'version': 1, 'pins': {area: dict(sorted(checks.items()))
                                       for area, checks in sorted(self.pins.items())}}
        if self.links:
            data['links'] = {name: links for name, links in sorted(self.links.items())}
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        temporary.replace(self.path)

    def apply(self, rows):
        """The tracker rows with the corrections applied to their places (new lists; ``rows`` is
        left as it is). Hidden places are dropped; a moved place keeps its height (y)."""
        if not self.pins:
            return rows
        added = {}                       # check name -> [(area, correction)] placed by hand
        for area, checks in self.pins.items():
            for name, fix in checks.items():
                if fix.get('maps') and 'x' in fix and 'z' in fix and not fix.get('hidden'):
                    added.setdefault(name, []).append((area, fix))
        result = []
        for row in rows:
            places = row.get('places') or []
            extra = [{'map': name, 'area': area, 'x': fix['x'], 'z': fix['z'], 'y': 0.0, 'added': True,
                      **({'floor': fix['floor']} if fix.get('floor') else {})}
                     for area, fix in added.get(row.get('name'), ()) for name in fix['maps']
                     if not any(p.get('map') == name for p in places)]
            if not extra and (not places or not any(row.get('name') in self.pins.get(p.get('area'), {})
                                                    for p in places)):
                result.append(row)
                continue
            row = dict(row)
            kept = []
            for place in places:
                fix = self.pins.get(place.get('area'), {}).get(row.get('name'))
                if not fix:
                    kept.append(place)
                    continue
                if fix.get('hidden'):
                    continue
                place = copy.copy(place)
                place.update({k: fix[k] for k in ('x', 'z', 'floor') if k in fix})
                kept.append(place)
            row['places'] = kept + extra
            result.append(row)
        return result
