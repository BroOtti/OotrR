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

Groups gather several checks into one marker with a name of its own (the four chests of Mido's
House as "KF Midos Chests"): the marker stands at the group's ``x``/``z`` and shows each check's
icon side by side. ``checks`` holds [area, check name] pairs::

    "groups": {"KokiriForest_Child": [{"name": "KF Midos Chests", "x": -52.0, "z": -40.0,
                                       "checks": [["KokiriForest", "KF Mido House Chest 1"], …]}]}

Keys: the area of the place (``KokiriForest``: the child and adult maps of an area share their
positions, so one correction serves both) and the check's name (stable from seed to seed, where
check ids are not). Fields: ``x``/``z`` (metres, the game's own axes), ``floor`` (a dungeon floor
name such as ``B1`` or ``2F``), ``hidden`` (leave the map; the check is listed beside it) and
``icon`` (the picture drawn for the check: ``chest``, ``heart``, ``skulltula``… see map_model.ICONS)
and ``spot`` (the game actor a placed check stands on, such as a Gold Skulltula: its save flag
ticks the check).
"""
import copy
import json
from pathlib import Path

DEFAULT_PATH = Path(__file__).with_name('map_pins.json')
FIELDS = ('x', 'z', 'floor', 'hidden', 'maps', 'icon', 'spot', 'age')   # age: 'child', 'adult' or 'both'


# Pictures whose places stay on that age's map: the adult Market is a ruin, what is placed by
# hand on the child's (bowling, shooting gallery…) is not there, and the reverse (the Temple of
# Time's adult checks).
ONE_AGE_PICTURES = ('Market_Child', 'Market_Adult')


def both_ages(maps, age=None):
    """The maps a check placed by hand is shown on: with no age set in its pin (or both), the
    other age's map of the same area too (same coordinates), so a check placed on Zora's Fountain
    as a child is on the frozen adult picture as well (Ryan, 01/12)."""
    result = list(maps)
    if age in ('child', 'adult'):
        # One age only: on that age's picture of the area, whichever picture it was placed on
        # (the Temple of Time's adult checks placed on the child Market, 01/12).
        mine, other = ('_Child', '_Adult') if age == 'child' else ('_Adult', '_Child')
        return list(dict.fromkeys(name[:-len(other)] + mine if name.endswith(other) else name for name in maps))
    for name in maps:
        if name in ONE_AGE_PICTURES and age != 'both':   # "both" asked for: the other picture too
            continue
        for mine, other in (('_Child', '_Adult'), ('_Adult', '_Child')):
            if name.endswith(mine):
                twin = name[:-len(mine)] + other
                if twin not in result:
                    result.append(twin)
    return result


class Pins:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self.pins = {}
        self.links = {}                  # map -> [{'to': map, 'x', 'z', 'floor'?}]
        self.groups = {}                 # map -> [{'name', 'x', 'z', 'floor'?, 'checks': [[area, name]]}]
        self.version = 0                 # goes up on every change: views know to redraw
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            self.pins = {area: {name: {k: v for k, v in fix.items() if k in FIELDS}
                                for name, fix in checks.items() if isinstance(fix, dict)}
                         for area, checks in (data.get('pins') or {}).items() if isinstance(checks, dict)}
            self.links = {name: [dict(link) for link in links if isinstance(link, dict) and link.get('to')]
                          for name, links in (data.get('links') or {}).items() if isinstance(links, list)}
            self.groups = {name: [dict(g, checks=[list(c) for c in g.get('checks') or () if len(c) == 2])
                                  for g in groups if isinstance(g, dict) and g.get('name')]
                           for name, groups in (data.get('groups') or {}).items() if isinstance(groups, list)}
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
        for name in [n for n in self.groups if n in into]:
            self.groups.setdefault(into[name], []).extend(self.groups.pop(name))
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

    # ---- groups ---------------------------------------------------------------------------
    def groups_on(self, map_name):
        return [dict(g, checks=[list(c) for c in g['checks']]) for g in self.groups.get(map_name, ())]

    def add_group(self, map_name, name, x, z, floor=None):
        group = {'name': name, 'x': round(x, 3), 'z': round(z, 3), 'checks': []}
        if floor:
            group['floor'] = floor
        self.groups.setdefault(map_name, []).append(group)
        self.version += 1
        return len(self.groups[map_name]) - 1

    def move_group(self, map_name, index, x, z):
        self.groups[map_name][index].update(x=round(x, 3), z=round(z, 3))
        self.version += 1

    def rename_group(self, map_name, index, name):
        self.groups[map_name][index]['name'] = name
        self.version += 1

    def remove_group(self, map_name, index):
        del self.groups[map_name][index]
        if not self.groups[map_name]:
            del self.groups[map_name]
        self.version += 1

    def group_of(self, map_name, area, name):
        """Index of the group of ``map_name`` that holds this check, or None."""
        for index, group in enumerate(self.groups.get(map_name, ())):
            if [area, name] in group['checks']:
                return index
        return None

    def add_to_group(self, map_name, index, area, name):
        """Put a check in a group (taking it out of any other group of the same map)."""
        self.take_from_group(map_name, area, name)
        self.groups[map_name][index]['checks'].append([area, name])
        self.version += 1

    def take_from_group(self, map_name, area, name):
        changed = False
        for group in self.groups.get(map_name, ()):
            if [area, name] in group['checks']:
                group['checks'].remove([area, name])
                changed = True
        if changed:
            self.version += 1
        return changed

    def link_age(self, map_name, index, age):
        """Show a link at one age only ('child'/'adult'), or at both ('both': the default)."""
        link = self.links[map_name][index]
        if age in ('child', 'adult'):
            link['age'] = age
        else:
            link.pop('age', None)
        self.version += 1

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
        if self.groups:
            data['groups'] = {name: groups for name, groups in sorted(self.groups.items())}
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
                      **({'floor': fix['floor']} if fix.get('floor') else {}),
                      **({'age': fix['age']} if fix.get('age') in ('child', 'adult') else {})}
                     for area, fix in added.get(row.get('name'), ()) for name in both_ages(fix['maps'], fix.get('age'))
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
                if fix.get('age') in ('child', 'adult', 'both'):    # shown at one age, or both
                    place['age'] = fix['age']
                kept.append(place)
            row['places'] = kept + extra
            result.append(row)
        return result
