"""Ganon's Castle trials: fewer trials to complete, and trial doors locked by their medallion.

How the remake runs the trials (``Event/EventFlow/Defeat_Ganon.bfevfl``): shooting the
dark magic of a trial with a Light Arrow plays its entry ``InsideGanonCastle_Dungeon_
BarrierRemove_<Trial>``, which sets the saved Bool of the same name and subtracts one from
the saved Int ``InsideGanonCastle_Dungeon_Barrier_Count`` (6 in a new game). Back in the
central room (``InsideGanonCastle_Level_Room_01`` logic) a count of 0 clears the room step,
whose entry ``..._BarrierRemove_All`` sets ``InsideGanonCastle_IsAllBarrierClear``: the
tower barrier (``Obj_GanonCastle_Barrier_A_01``) is deleted on that flag. The same entry
then plays ``Dm_InsideGanonCastle_0090``, whose ``HavePlayedEvent`` flag creates the area
that sends the tower elevator (``Obj_InsideGanonCastle_ElevatedFloor_A_01``, module
``..._Prefab_e183``) and four pots of the room (``..._Prefab_75af``).

* **Trials skipped** (:func:`start_values`): written at the end of the opening, each trial
  not required starts done (its Bool set: its dark magic is deleted by its room's logic,
  the lobby shows it completed) and the count starts at the number of required trials.
  With no trial left the barrier flag and the cutscene flag are set too, so the tower
  is open from the start (barrier gone, elevator working; seen in game: without the
  cutscene flag the elevator never comes).
  The rooms and chests of a skipped trial stay open.
* **Medallion locked trials** (:func:`door_records`): the lobby doors leading into the
  trials (``Obj_InsideGanonCastle_SwitchShutter_A_01``) open through their ``NomralEvent`` row,
  whose flow moves Link and opens the door (``Common_Dungeon_OpenShutterMove``). Each door
  gets its own row ``RandoTrialDoor_<Trial>``, a copy of its row with a new entry point in
  the same flowchart: while ``IsGet.Item_Medal_<Trial>`` is false the entry ends at once
  (the door stays shut), else it runs the original entry as a local sub-flow.

Nothing here is validated in game.
"""
import io

from oot_rando.catalog.dungeons import GANON_TRIALS as TRIALS
from oot_rando.formats.evfl_tools import params_by_event, parse_flow
BARRIER_FLAG = 'InsideGanonCastle_Dungeon_BarrierRemove_'
BARRIER_COUNT = 'InsideGanonCastle_Dungeon_Barrier_Count'
ALL_CLEAR = 'InsideGanonCastle_IsAllBarrierClear'
ALL_CLEAR_CUTSCENE = 'HavePlayedEvent.Dm_InsideGanonCastle_0090'
MEDAL_FLAG = 'IsGet.Item_Medal_'
MAP = 'Banc/InsideGanonCastle/InsideGanonCastle_Static.bcett.byml.zs'
DOOR = 'Obj_InsideGanonCastle_SwitchShutter_A_01'
# Door of the lobby (around the tower barrier, room 1) leading into each trial, by hash: they
# all use the door's default ``NomralEvent``. (The doors with ``InsideGanonCastle_LookBarrierFrom
# Door_<Trial>`` are the last doors of the trials, before their barrier room: locking those
# left the whole trial open; seen in game.)
DOORS = {
    'Forest': 2419854912261814384,
    'Fire': 399054663657392680,
    'Water': 7124800717538768497,
    'Shadow': 8495610940054253979,
    'Spirit': 609021425778003787,
    'Light': 936558425084482814,
}
# Blackboard default of ``NomralEvent`` (DoorShutter.engine__component__BlackboardParamTable).
DEFAULT_DOOR_EVENT = 'Common_Dungeon_OpenShutterMoveToPlusZ'
PREFIX = 'RandoTrialDoor_'
FLOWS = 'Event/EventFlow/'


def start_values(required):
    """GameData written at the start for the required trials (empty for the six of them)."""
    required = tuple(required)
    if not set(required) <= set(TRIALS):
        raise ValueError('Unknown trial: ' + ', '.join(sorted(set(required) - set(TRIALS))))
    if len(required) == len(TRIALS):
        return {}
    values = {BARRIER_FLAG + trial: True for trial in TRIALS if trial not in required}
    values[BARRIER_COUNT] = len(required)
    if not required:
        values[ALL_CLEAR] = True
        values[ALL_CLEAR_CUTSCENE] = True
    return values


def door_records(map_root, settings_rows):
    """One record per trial door: its new row, the row it copies and where the door stands.

    ``map_root``: root of :data:`MAP`; ``settings_rows``: EventSetting rows by id."""
    actors = map_root.get('Actors', [])
    records = []
    for trial in TRIALS:
        ident = DOORS[trial]
        found = [i for i, actor in enumerate(actors) if actor.get('Hash') == ident]
        if len(found) != 1:
            raise ValueError(f'{trial} trial door not found.')
        actor = actors[found[0]]
        current = (actor.get('Dynamic') or {}).get('NomralEvent')
        if actor.get('Gyaml') != DOOR or current is not None:
            raise ValueError(f'Unexpected {trial} trial door.')
        base = current or DEFAULT_DOOR_EVENT
        row = settings_rows.get(base)
        if row is None or not str(row.get('FlowchartFileName', '')).endswith('.evfc'):
            raise ValueError('Unknown trial door event: ' + base)
        flow = row['FlowchartFileName'].rsplit('/', 1)[-1][:-len('.evfc')]
        records.append({'trial': trial, 'event': PREFIX + trial, 'base': base, 'entry': row['EntryPointName'],
                        'flow': FLOWS + flow + '.bfevfl.zs', 'flag': MEDAL_FLAG + trial,
                        'resource': MAP, 'index': found[0], 'before': current})
    if {r['event'] for r in records} & set(settings_rows):
        raise ValueError('Trial door rows already present.')
    return records


def map_edits(records):
    """``patch_strings`` edits pointing each trial door at its own row."""
    return [{'path': ('Actors', r['index'], 'Dynamic', 'NomralEvent'), 'before': r['before'], 'after': r['event']}
            for r in records]


def by_flow(records):
    flows = {}
    for record in records:
        flows.setdefault(record['flow'], []).append(record)
    return flows


def add_entries(raw, records):
    """New entry points ``record['event']``: run ``record['entry']`` only once ``record['flag']`` is set."""
    from evfl.actor import Actor
    from evfl.common import ActorIdentifier, StringHolder
    from evfl.container import Container
    from evfl.entry_point import EntryPoint
    from evfl.event import Event, SubFlowEvent, SwitchEvent
    from evfl.util import make_index, make_rindex
    from oot_rando.patching.event_patch import GAMEDATA_ACTOR_PARAMS
    flow = parse_flow(raw)
    chart = flow.flowchart
    expected = params_by_event(flow)
    entries = {e.name for e in chart.entry_points}
    events = {e.name for e in chart.events}
    actor = next((a for a in chart.actors if str(a.identifier) == 'GameDataActor'), None)
    if actor is None:
        actor = Actor()
        actor.identifier = ActorIdentifier('GameDataActor')
        actor.concurrent_clips = 1
        actor.params = Container()
        actor.params.data = dict(GAMEDATA_ACTOR_PARAMS)
        chart.actors.append(actor)
    query = next((q for q in actor.queries if q.v == 'EventQueryIsGameDataBool'), None)
    if query is None:
        query = StringHolder('EventQueryIsGameDataBool')
        actor.queries.append(query)
    for record in records:
        name, base = record['event'], record['entry']
        if base not in entries:
            raise ValueError(f'Trial door entry point missing: {record["flow"]}/{base}')
        if name in entries or name in events or name + '_Open' in events:
            raise ValueError('Trial door entry point already present: ' + name)
        check = Event()
        check.name, check.data = name, SwitchEvent()
        check.data.actor, check.data.actor_query = make_rindex(actor), make_rindex(query)
        check.data.params = Container()
        check.data.params.data = {'GameDataName': record['flag'], 'Index': -1}
        run = Event()
        run.name, run.data = name + '_Open', SubFlowEvent()
        run.data.entry_point_name = base
        chart.events.append(check)
        chart.events.append(run)
        # Case 0: the flag is set (the medallion is held); case 1, left out, ends the event.
        check.data.cases = {0: make_index(run)}
        entry = EntryPoint(name)
        entry.main_event = make_index(check)
        entry._sub_flow_event_indices = [len(chart.events) - 1]
        chart.entry_points.append(entry)
        expected[name] = dict(check.data.params.data)
        expected[name + '_Open'] = None
    stream = io.BytesIO()
    flow.write(stream)
    result = stream.getvalue()
    checked = parse_flow(result)
    if params_by_event(checked) != expected:
        raise ValueError('Trial doors changed unrelated parameters.')
    written = {e.name: e for e in checked.flowchart.entry_points}
    for record in records:
        check = written[record['event']].main_event.v
        cases = check.data.cases
        if (check.name != record['event'] or set(cases) != {0}
                or cases[0].v.name != record['event'] + '_Open'
                or cases[0].v.data.entry_point_name != record['entry']):
            raise ValueError('Trial door entry point wrongly chained: ' + record['event'])
    return result
