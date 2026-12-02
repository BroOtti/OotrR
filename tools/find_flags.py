"""Developer tool: find which save flags (GameData) the game uses for items the tracker cannot read
yet, such as the masks, Cojiro and the Odd Potion (read-only).

The save stores each flag only as a hash of its name, so a name has to be guessed and checked.
This takes the game's own names as guesses: every actor in ``Pack/Actor`` (``Item_Mask_Keaton``…)
and, with ``--deep``, every name-like string in the game's files that mentions a wanted word. Each
guess is tried as ``IsGet.<name>`` and in the forms the tracker already knows (``Weapon_…``,
``Armor_Child_…``, ``Armor_Adult_…``), plus as written. The report lists the flags that exist,
with their type, and the ``IsGet.`` names found anywhere. It holds names only, nothing of a seed.

    python tools/find_flags.py GAME.nup [--words "Mask|Cojiro|Potion"] [--deep] [--report flags.txt]
    python tools/find_flags.py GAME.nup --all [--report all_flags.txt]

``--all`` scans every file and keeps every name, whatever its words: the report then lists every
save flag whose name appears anywhere in the game, of every type (a dictionary of the save).
"""
import argparse
import re
import sys
import time
from pathlib import Path

ROOT = Path.cwd() if (Path.cwd() / 'src' / 'oot_rando').is_dir() else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from oot_rando.catalog.hashing import murmur3  # noqa: E402
from oot_rando.formats.inspect_nup import Nup  # noqa: E402
from oot_rando.formats.inspect_resources import Byml, decompress, dictionaries, sarc  # noqa: E402
from oot_rando.game.tracking_metadata import GAMEDATA  # noqa: E402

WORDS = r'Mask|Cojiro|Potion|Medicine|Cucco|Chicken|Niwa|Kokko|Odd|Hen|Trade|Exchange|Borrow|Rent'
FORMS = ('{}', 'Weapon_{}', 'Armor_Child_{}', 'Armor_Adult_{}', 'Item_{}')
SKIP = ('.bntx', '.bfstm', '.bwav', '.bars', '.mp4', '.webm', '.bfsha', '.bnsh', '.bfres', '.ta', '.bkres')
NAME = re.compile(rb'[A-Za-z][A-Za-z0-9_.]{3,80}')


def schema_flags(nup, dicts):
    data = Byml(decompress(nup.read(nup.latest('romfs/' + GAMEDATA)), dicts)).root['Data']
    flags = {}
    for typ, entries in data.items():
        for entry in entries:
            if 'Hash' in entry:
                flags[int(entry['Hash'])] = (typ, entry.get('SaveFileIndex'))
    return flags


def guesses(name):
    base = name[len('Item_'):] if name.startswith('Item_') else name
    for form in FORMS:
        for stem in {name, base}:
            yield form.format(stem)


def members(nup, dicts, deep_limit=64 << 20):
    """(path, bytes) of every file of the game as it runs, opening .zs and SARC packs."""
    paths = {}
    for full in nup.entries:
        prefix, _, rest = full.partition('/')
        if rest.startswith('romfs/') and (rest not in paths or prefix == '1'):
            paths[rest] = full
    for rest, full in sorted(paths.items()):
        if rest.lower().endswith(SKIP) or rest.lower().endswith(tuple(s + '.zs' for s in SKIP)):
            continue
        try:
            data = nup.read(full)
            if rest.endswith('.zs'):
                data = decompress(data, dicts)
        except Exception:                              # noqa: BLE001 - one file never stops the scan
            continue
        if len(data) > deep_limit:
            continue
        yield rest, data
        if data[:4] == b'SARC':
            try:
                for name, inner in sarc(data).items():
                    if name.endswith('.zs'):
                        try:
                            inner = decompress(inner, dicts)
                        except Exception:              # noqa: BLE001
                            continue
                    yield rest + '/' + name, inner
            except Exception:                          # noqa: BLE001
                continue


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('nup', help='your game package (.nup)')
    parser.add_argument('--words', default=WORDS, help='regular expression of the words wanted')
    parser.add_argument('--deep', action='store_true', help='also scan the strings of every game file (slow)')
    parser.add_argument('--all', action='store_true', help='every name of every file, every flag found (implies --deep)')
    parser.add_argument('--report', default='flags_report.txt', help='where to write the report')
    args = parser.parse_args(argv)
    if args.all:
        args.deep, args.words = True, '.'
    wanted = re.compile(args.words, re.IGNORECASE)
    nup = Nup(args.nup)
    started = time.time()
    try:
        dicts = dictionaries(nup)
        flags = schema_flags(nup, dicts)
        print(f'{len(flags)} flags in the save layout')
        names, isget, where = set(), set(), {}
        for full in nup.entries:
            rest = full.partition('/')[2]
            if rest.startswith('romfs/Pack/Actor/'):
                actor = rest.rsplit('/', 1)[1].split('.')[0]
                names.add(actor)
                where.setdefault(actor, 'actor')
        print(f'{len(names)} actor names')
        if args.deep:
            count = 0
            for path, data in members(nup, dicts):
                count += 1
                if count % 2000 == 0:
                    print(f'  {count} files scanned, {time.time() - started:.0f} s')
                for found in NAME.findall(data):
                    text = found.decode('ascii', 'ignore').strip('.')
                    if text.startswith('IsGet.'):
                        isget.add(text)
                        where.setdefault(text, path)
                    elif args.all and ('_' not in text and '.' not in text):
                        continue                       # plain words: no flag name looks like that
                    elif wanted.search(text):
                        names.add(text)
                        where.setdefault(text, path)
            print(f'{count} files scanned')
    finally:
        nup.stream.close()

    hits = {}
    print(f'trying {len(names)} names…')
    for name in sorted(names):
        if args.all and not name.startswith(('Item_', 'Armor_', 'Weapon_', 'Obj_', 'TBox_', 'Npc_')):
            for text in (name, 'IsGet.' + name):     # plain strings: as written and as IsGet.
                found = flags.get(murmur3(text))
                if found:
                    hits.setdefault(text, (found, name))
            continue
        for guess in guesses(name):
            for text in ('IsGet.' + guess, guess):
                found = flags.get(murmur3(text))
                if found:
                    hits.setdefault(text, (found, name))
    for text in sorted(isget):
        found = flags.get(murmur3(text))
        if found:
            hits.setdefault(text, (found, text))

    lines = [f'Save flags found for the words: {args.words}', '']
    for text, ((typ, save), source) in sorted(hits.items()):
        if wanted.search(text):
            lines.append(f'{text:56} {typ:10} save {save}   from {source} ({where.get(source, "")})')
    lines += ['', 'Every IsGet. flag that exists, among the names tried:', '']
    lines += [f'  {text}' for text in sorted(t for t in hits if t.startswith('IsGet.'))]
    lines += ['', 'Actor names with a wanted word (tried as IsGet.<form>):', '']
    lines += [f'  {n}' for n in sorted(n for n in names if wanted.search(n))]
    Path(args.report).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'{sum(1 for t in hits if wanted.search(t))} matching flags; report in {args.report} '
          f'({time.time() - started:.0f} s)')


if __name__ == '__main__':
    main()
