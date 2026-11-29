"""Where each check stands in the game's maps, for the tracker's map view.

Every source the full randomizer knows keeps its variants: the map layout it was found in
(``Banc/<Area>/<Map>_Static|_Dynamic.bcett.byml.zs``), the actor's index there and, already, its
``position`` (the actor's ``Translate``, x, y, z in metres). A check's places are those positions,
taken while the player's own game is read for the seed: nothing from the game is shipped, and no
position is copied into the repository. A variant without a position is looked up in its layout.

The seed's ``checks.json`` carries them as ``places`` on each check row:
``[{"map": "KokiriForest_Child", "area": "KokiriForest", "age": "child", "x": .., "y": .., "z": ..}]``
(one place per map, child and adult maps apart; ``age`` is None for a map both ages share).
Checks with no actor in a map (NPC gifts, songs, events) have no ``places``.
"""
import math
import re

LAYOUT = re.compile(r'^Banc/([^/]+)/(.+?)_(?:Static|Dynamic)\.bcett\.byml\.zs$')


def map_of(resource):
    """``(area, map name)`` of a layout path, or None for anything else."""
    found = LAYOUT.match(resource or '')
    return (found.group(1), found.group(2)) if found else None


def map_age(name):
    """Age of a map by its name (as remake_world.map_age): None for a map both ages share."""
    return 'child' if '_Child' in name else 'adult' if '_Adult' in name else None


def position(actor):
    """The actor's ``Translate`` as three finite floats, or None."""
    value = actor.get('Translate') if isinstance(actor, dict) else None
    if not isinstance(value, list) or len(value) != 3:
        return None
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value):
        return None
    return tuple(float(v) for v in value)


def cached(read_root):
    """``read_root`` (layout path -> decoded BYML root) that decodes each layout once."""
    roots = {}

    def read(path):
        if path not in roots:
            roots[path] = read_root(path)
        return roots[path]
    return read


def places(entry, read_root=None):
    """The places of one source entry (its ``variants``), one per map, in map order. ``read_root``
    (layout path -> decoded BYML root) is only used for a variant that carries no position."""
    found = {}
    for variant in entry.get('variants') or ():
        resource, index = variant.get('resource'), variant.get('index')
        where = map_of(resource)
        if not where:
            continue
        area, name = where
        if name in found:
            continue
        point = position({'Translate': variant.get('position')})
        if point is None and read_root and type(index) is int and index >= 0:
            try:
                actors = read_root(resource).get('Actors') or []
            except Exception:   # one unreadable layout must not cost the other checks their places
                actors = []
            point = position(actors[index]) if index < len(actors) else None
        if point:
            found[name] = {'map': name, 'area': area, 'age': map_age(name),
                           'x': round(point[0], 3), 'y': round(point[1], 3), 'z': round(point[2], 3)}
    return [found[name] for name in sorted(found)]


def attach(rows, matches, read_root=None):
    """Add ``places`` to the catalogue rows whose source has an actor in a map; returns how many."""
    count = 0
    for row in rows:
        entry = matches.get(row.get('id'))
        if not entry:
            continue
        found = places(entry, read_root)
        if found:
            row['places'] = found
            count += 1
    return count
