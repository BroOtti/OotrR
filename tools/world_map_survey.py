"""Developer tool: find where the game's world map draws each area's name banner (read-only).

Writes a text report (names and numbers only, no art) with:

* the files inside the UI layout archives (``UI/Layout2Archive/*.blarc.zs``);
* every pane of each layout whose name mentions the map (name, kind, parent, position, size, text);
* the game's location tables (``Work/Location/*``) and the area names of the English messages.

    python tools/world_map_survey.py GAME.nup [--report world_map_survey.txt] [--layouts "map|world"]
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path.cwd() if (Path.cwd() / 'src' / 'oot_rando').is_dir() else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from oot_rando.formats.inspect_nup import Nup  # noqa: E402
from oot_rando.formats.inspect_resources import Byml, decompress, dictionaries, sarc  # noqa: E402
from oot_rando.tracker.layout_panes import panes  # noqa: E402


def members(nup):
    latest = {}
    for full in sorted(nup.entries):
        prefix, _, rest = full.partition('/')
        if rest.startswith('romfs/') and (rest[6:] not in latest or prefix == '1'):
            latest[rest[6:]] = full
    return latest


def unpack(data, dicts):
    """SARC files of an archive, nested SARCs opened too ({path: bytes})."""
    out = {}
    for name, raw in sarc(data).items():
        if name.endswith('.zs'):
            try:
                raw = decompress(raw, dicts)
                name = name[:-3]
            except Exception:                          # noqa: BLE001
                pass
        if raw[:4] == b'SARC':
            for inner, value in unpack(raw, dicts).items():
                out[name + '/' + inner] = value
        else:
            out[name] = raw
    return out


def text_of(raw):
    try:
        return raw.decode('utf-16-le').split('\0', 1)[0]
    except UnicodeDecodeError:
        return raw[:80].hex()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('nup')
    parser.add_argument('--report', default='world_map_survey.txt')
    parser.add_argument('--layouts', default='map|world|location', help='regex on layout names to dump')
    parser.add_argument('--save', metavar='DIR', help='also save the matching layout files (.buil/.bflyt) in DIR, '
                        'to study their format (they come from your game: keep them on your computer)')
    args = parser.parse_args(argv)
    wanted = re.compile(args.layouts, re.IGNORECASE)
    lines = []
    nup = Nup(args.nup)
    try:
        dicts = dictionaries(nup)
        files = members(nup)
        read = (lambda path: decompress(nup.read(files[path]), dicts))

        # 1. layouts
        for path in sorted(p for p in files if p.startswith('UI/Layout2Archive/') and '.blarc' in p):
            try:
                inside = unpack(read(path), dicts)
            except Exception as error:                 # noqa: BLE001
                lines.append(f'== {path}: unreadable ({error})')
                continue
            lines.append(f'== {path}: {len(inside)} files')
            for name in sorted(inside):
                lines.append(f'    {name}  ({len(inside[name])} bytes)')
            if args.save:
                out = Path(args.save)
                out.mkdir(parents=True, exist_ok=True)
                for name in sorted(inside):
                    if wanted.search(name.rsplit('/', 1)[-1]):
                        (out / name.rsplit('/', 1)[-1]).write_bytes(inside[name])
            for name in sorted(inside):
                if not name.endswith('.bflyt') or not wanted.search(name):
                    continue
                try:
                    found = panes(inside[name])
                except Exception as error:             # noqa: BLE001
                    lines.append(f'-- {name}: unreadable ({error})')
                    continue
                lines.append('')
                lines.append(f'-- {name}: {len(found)} panes; textures: {", ".join(found[0]["textures"]) if found else ""}')
                for p in found:
                    extra = f' text={p["text"]!r}' if p['text'] else ''
                    extra += f' mat={p["material"]}' if p['material'] is not None else ''
                    lines.append(f'    {"  " * p["depth"]}{p["kind"]} {p["name"]:28} parent={p["parent"]} '
                                 f'pos=({p["x"]}, {p["y"]}) size=({p["width"]}, {p["height"]}) '
                                 f'scale={p["scale"]} vis={int(p["visible"])}{extra}')
            lines.append('')

        # 2. location tables
        locations = sorted(p for p in files if re.search(r'(^|/)Location/', p) or 'Location.' in p.rsplit('/', 1)[-1])
        lines.append(f'== Location files ({len(locations)})')
        for path in locations[:200]:
            try:
                raw = read(path) if path.endswith('.zs') else nup.read(files[path])
                if raw[:4] == b'SARC':
                    lines.append(f'{path}: archive of {len(sarc(raw))} files')
                    for inner, value in sarc(raw).items():
                        if value[:2] in (b'YB', b'BY') and 'Location' in inner:
                            lines.append(f'  {inner}: ' + json.dumps(Byml(value).root, default=str))
                    continue
                lines.append(f'{path}: ' + json.dumps(Byml(raw).root, default=str))
            except Exception as error:                 # noqa: BLE001
                lines.append(f'{path}: unreadable ({error})')
        lines.append('')

        # 3. English area names
        from oot_rando.formats import msbt
        for path in sorted(p for p in files if p.startswith('Mals/') and p.startswith('Mals/USen')):
            try:
                archive = sarc(read(path))
            except Exception as error:                 # noqa: BLE001
                lines.append(f'== {path}: unreadable ({error})')
                continue
            lines.append(f'== {path}: {len(archive)} message files')
            for name in sorted(archive):
                if not re.search(r'location|map|place|area|world', name, re.IGNORECASE):
                    continue
                try:
                    message = msbt.load(archive[name])
                except Exception as error:             # noqa: BLE001
                    lines.append(f'-- {name}: unreadable ({error})')
                    continue
                lines.append(f'-- {name}: {len(message.labels)} labels')
                for label, index in sorted(message.labels.items()):
                    lines.append(f'    {label} = {message.texts[index][:200]!r}')
    finally:
        nup.stream.close()
    Path(args.report).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'report in {args.report} ({len(lines)} lines)')


if __name__ == '__main__':
    main()
