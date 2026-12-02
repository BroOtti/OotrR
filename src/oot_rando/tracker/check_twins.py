"""Checks listed twice: a remake check and the logic's own row for the same place.

The seed's check list has two sources. Remake sources come from the Switch 2 game itself, with
short names ("DT Basement Chest"); a remake chest the randomizer could not link to a logic
location is filler-only ("junk") and covers no logic location. Every logic location no remake
source covers then gets a row of its own ("ap#Deku Tree Basement Chest", the N64 randomizer's
name). For such a pair the tracker shows one row: the remake check, which has a place on the map
and a flag in the save, with the logic row's accessibility (its logic location).

Pairs come from the names (the logic name, with the remake's short area names written out) and
from ``check_twins.json`` beside this file: pairs whose names differ, written with the Map
Tracker's pin editor (logic name -> remake name, both stable from seed to seed)::

    {"version": 1, "twins": {"Graveyard Shield Grave Chest": "Graveyard Shield Chest"}}
"""
import json
import re
from pathlib import Path

DEFAULT_PATH = Path(__file__).with_name('check_twins.json')
# The remake's short area names, as the logic writes them.
SHORT_NAMES = {'DT': 'Deku Tree', 'DC': 'Dodongos Cavern', 'Jabu': 'Jabu Jabus Belly', 'FoT': 'Forest Temple',
               'FiT': 'Fire Temple', 'WT': 'Water Temple', 'SpT': 'Spirit Temple', 'Shadow': 'Shadow Temple',
               'Well': 'Bottom of the Well', 'IC': 'Ice Cavern', 'GTG': 'Gerudo Training Ground',
               'Ganons': 'Ganons Castle', "Ganon's": 'Ganons Castle'}


def key(name):
    """A name compared without its age, its short area name, case or punctuation."""
    name = re.sub(r'\s*\((?:child|adult)\)$', '', name or '')
    first, _, rest = name.partition(' ')
    if first in SHORT_NAMES:
        name = SHORT_NAMES[first] + (' ' + rest if rest else '')
    return re.sub(r'[^a-z0-9]', '', name.lower().replace("'", ''))


def is_logic_row(row):
    return str(row.get('id', '')).startswith('ap#')


class Twins:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self.names = {}                  # logic name -> remake name, written in the pin editor
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            self.names = {str(a): str(b) for a, b in (data.get('twins') or {}).items()}
        except (OSError, ValueError, AttributeError):
            pass

    def link(self, logic_name, remake_name):
        self.names[logic_name] = remake_name

    def unlink(self, logic_name):
        self.names.pop(logic_name, None)

    def save(self):
        temporary = self.path.with_suffix('.tmp')
        data = {'version': 1, 'twins': dict(sorted(self.names.items()))}
        temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        temporary.replace(self.path)

    def find(self, rows):
        """{logic row id: remake row id} for the rows of one seed: each remake check that the
        randomizer left unlinked (filler-only) and its logic row, in the same zone, one to one."""
        remake = [r for r in rows if not is_logic_row(r) and r.get('logic') == 'junk']
        by_name = {}
        for row in remake:
            by_name.setdefault((row.get('zone'), key(row.get('name'))), []).append(row)
        named = {}
        for row in remake:
            named.setdefault((row.get('zone'), row.get('name')), row)
        pairs, taken = {}, set()
        for row in rows:
            if not is_logic_row(row):
                continue
            zone, name = row.get('zone'), row.get('name')
            twin = None
            if name in self.names:                       # written by hand: wins over the names
                twin = named.get((zone, self.names[name])) or next(
                    (r for r in remake if r.get('name') == self.names[name]), None)
            if twin is None:
                twin = next((r for r in by_name.get((zone, key(name)), ()) if r['id'] not in taken), None)
            if twin is not None and twin['id'] not in taken:
                pairs[row['id']] = twin['id']
                taken.add(twin['id'])
        return pairs


def merge(rows, pairs):
    """The rows without the logic rows that have a twin; each twin remake row (a copy) takes its
    logic row's ``logic`` (so it is no longer filler-only) and names it in ``twin``."""
    logic_rows = {row['id']: row for row in rows if row['id'] in pairs}
    back = {remake: logic for logic, remake in pairs.items()}
    result = []
    for row in rows:
        if row['id'] in pairs:
            continue
        if row['id'] in back:
            twin = logic_rows[back[row['id']]]
            row = dict(row, logic=twin.get('logic', 'vanilla'), twin=twin['id'], twin_name=twin.get('name'))
        result.append(row)
    return result


def same_rule(rows):
    """Chests the logic treats as one place (``remake_world.CHEST_RULE_EVENTS``): one may be
    filler-only (the Goron City sign puzzle's Fail chest) while its partner holds the logic
    location. The filler-only one shows its partner's access; the logic itself is unchanged."""
    from oot_rando.game.remake_world import CHEST_RULE_EVENTS
    partner = {}
    for row in rows:
        event = CHEST_RULE_EVENTS.get(row.get('id'))
        if event and row.get('logic') not in ('junk', None) and event not in partner:
            partner[event] = row
    result = []
    for row in rows:
        event = CHEST_RULE_EVENTS.get(row.get('id'))
        other = partner.get(event)
        if other is not None and other['id'] != row['id'] and row.get('logic') == 'junk' and not row.get('twin'):
            row = dict(row, logic=other.get('logic'), twin=other['id'])
        result.append(row)
    return result
