"""Developer tool: dump an event flow of the game as text (read-only), to study an NPC.

Writes every event of the flow (base and ``.110`` update): its kind, actor and action or
query, parameters and where it goes next, so a reward and the tests before it can be found.
Names and numbers only.

    python tools/flow_survey.py GAME.nup Npc_Hylia_048_BottleShop [--report flow_survey.txt]
"""
import argparse
import sys
from pathlib import Path

ROOT = Path.cwd() if (Path.cwd() / 'src' / 'oot_rando').is_dir() else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from oot_rando.formats.inspect_nup import Nup  # noqa: E402
from oot_rando.formats.inspect_resources import decompress, dictionaries  # noqa: E402
from oot_rando.formats.evfl_tools import parse_flow  # noqa: E402


def members(nup):
    latest = {}
    for full in sorted(nup.entries):
        prefix, _, rest = full.partition('/')
        if rest.startswith('romfs/') and (rest[6:] not in latest or prefix == '1'):
            latest[rest[6:]] = full
    return latest


def name_of(ref):
    value = getattr(ref, 'v', ref)
    return getattr(value, 'name', None) if value is not None else None


def describe(event):
    data = event.data
    kind = type(data).__name__
    parts = [f'{event.name:12} {kind:16}']
    actor = getattr(data, 'actor', None)
    if actor is not None:
        parts.append(f'actor={getattr(getattr(actor, "v", actor), "identifier", actor)}')
    for attr in ('actor_action', 'actor_query'):
        value = getattr(data, attr, None)
        if value is not None:
            parts.append(f'{attr[6:]}={getattr(getattr(value, "v", value), "v", value)}')
    params = getattr(data, 'params', None)
    if params is not None and params.data:
        parts.append('params=' + repr(dict(params.data)))
    nxt = getattr(data, 'nxt', None)
    if nxt is not None and name_of(nxt):
        parts.append('-> ' + name_of(nxt))
    cases = getattr(data, 'cases', None)
    if cases:
        parts.append('cases=' + repr({k: name_of(v) for k, v in cases.items()}))
    forks = getattr(data, 'forks', None)
    if forks:
        parts.append('forks=' + repr([name_of(f) for f in forks]) + ' join=' + str(name_of(data.join)))
    called = getattr(data, 'entry_point_name', None)
    if called:
        parts.append(f'sub={getattr(data, "res_flowchart_name", "")}:{called}')
    return '  '.join(str(p) for p in parts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('nup')
    parser.add_argument('flow', help='flow name, e.g. Npc_Hylia_048_BottleShop')
    parser.add_argument('--report', default='flow_survey.txt')
    args = parser.parse_args(argv)
    lines = []
    nup = Nup(args.nup)
    try:
        dicts = dictionaries(nup)
        files = members(nup)
        paths = [p for p in (f'Event/EventFlow/{args.flow}.bfevfl.zs', f'Event/EventFlow/{args.flow}.110.bfevfl.zs')
                 if p in files]
        if not paths:
            print('No such flow:', args.flow)
            return 1
        for path in paths:
            flow = parse_flow(decompress(nup.read(files[path]), dicts))
            chart = flow.flowchart
            lines.append(f'== {path}: {len(chart.events)} events')
            for entry in chart.entry_points:
                lines.append(f'  entry {entry.name} -> {name_of(entry.main_event)}')
            for event in chart.events:
                lines.append('  ' + describe(event))
            lines.append('')
    finally:
        nup.stream.close()
    Path(args.report).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'report in {Path(args.report).resolve()} ({len(lines)} lines)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
