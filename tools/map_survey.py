"""Developer tool: find what the game has for a map tracker (read-only; nothing is written into the game).

Lists, from your own game package:

* every RomFS file whose path mentions a map (``map``, ``minimap``, ``areamap``...), grouped by folder;
* the UI texture folders (``UI/Tex/...``) and how many textures each holds;
* every map layout (``Banc/<Area>/<Map>_Static|_Dynamic``): the maps a check can stand in, child and adult;
* any game-data table whose name mentions a map (the pause screen must turn world positions into
  map pixels somewhere: its origin and scale are what the tracker needs to place pins).

With ``--extract``, it also decodes the matching ``.bntx.zs`` textures to PNG in a folder of your
choice, so you can see which ones are the pause-screen maps. Those PNGs come from your copy of the
game: keep them on your computer, and share only the report (file names and sizes).

    python tools/map_survey.py GAME.nup [--report map_survey.txt] [--extract out_dir] [--pattern map]
"""
import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from oot_rando.formats.inspect_nup import Nup  # noqa: E402



def effective_members(nup):
    """``{romfs path: member}``, the update's copy over the base's (world_maps.effective_members)."""
    result = {}
    for package in ('0', '1'):
        prefix = package + '/romfs/'
        for member in sorted(nup.entries):
            if member.startswith(prefix):
                result[member[len(prefix):]] = member
    return result


LAYOUT = re.compile(r'^Banc/([^/]+)/(.+?)_(Static|Dynamic)\.bcett\.byml\.zs$')


def survey(nup_path, pattern):
    nup = Nup(nup_path)
    try:
        members = effective_members(nup)
    finally:
        nup.stream.close()
    wanted = re.compile(pattern, re.IGNORECASE)
    lines = [f'Game package: {Path(nup_path).name}', f'RomFS files: {len(members)}', '']

    matches = defaultdict(list)
    for path in members:
        if (wanted.search(path) or wanted.search(path.rsplit('/', 1)[-1])
                or wanted.search(path.rsplit('/', 1)[0] if '/' in path else '')):
            matches[path.rsplit('/', 1)[0] if '/' in path else '.'].append(path)
    lines.append(f'== Files whose path matches /{pattern}/ ({sum(map(len, matches.values()))})')
    for folder in sorted(matches):
        lines.append(f'{folder}/  ({len(matches[folder])})')
        for path in sorted(matches[folder])[:60]:
            lines.append('    ' + path.rsplit('/', 1)[-1])
        if len(matches[folder]) > 60:
            lines.append(f'    ... and {len(matches[folder]) - 60} more')
    lines.append('')

    textures = defaultdict(int)
    for path in members:
        if path.startswith('UI/') and path.endswith('.bntx.zs'):
            textures[path.rsplit('/', 1)[0]] += 1
    lines.append(f'== UI texture folders ({len(textures)})')
    for folder in sorted(textures):
        lines.append(f'{folder}/  {textures[folder]} textures')
    lines.append('')

    maps = defaultdict(set)
    for path in members:
        found = LAYOUT.match(path)
        if found:
            maps[found.group(1)].add(found.group(2))
    lines.append(f'== Map layouts by area ({sum(map(len, maps.values()))} maps in {len(maps)} areas)')
    for area in sorted(maps):
        lines.append(f'{area}: ' + ', '.join(sorted(maps[area])))
    lines.append('')

    tables = [path for path in members if not path.startswith(('Banc/', 'UI/Tex/'))
              and re.search(r'map|area|scene|field', path, re.IGNORECASE)
              and not path.endswith(('.bfres.zs', '.bfsha.zs'))]
    lines.append(f'== Other files that may hold map origins and scales ({len(tables)})')
    lines.extend('    ' + path for path in sorted(tables)[:300])
    if len(tables) > 300:
        lines.append(f'    ... and {len(tables) - 300} more')
    return '\n'.join(lines) + '\n', sorted(p for paths in matches.values() for p in paths if p.endswith('.bntx.zs'))


def extract(nup_path, paths, out_dir):
    from oot_rando.tracker.icon_extract import decode_icon_bytes
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    nup = Nup(nup_path)
    ok = 0
    try:
        for path in paths:
            try:
                image = decode_icon_bytes(nup.read(nup.latest('romfs/' + path)))
                target = out / (path.replace('/', '__')[:-len('.bntx.zs')] + '.png')
                image.save(target)
                ok += 1
                print('ok', path, f'{image.width}x{image.height}')
            except Exception as error:   # one texture must not stop the others
                print('fail', path + ':', error)
    finally:
        nup.stream.close()
    print(f'{ok} of {len(paths)} textures decoded into {out}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('nup', help='your game package (base game and update in one .nup)')
    parser.add_argument('--report', default='map_survey.txt', help='where to write the report')
    parser.add_argument('--pattern', default=r'map', help='regular expression a path must match (default: map)')
    parser.add_argument('--extract', metavar='DIR', help='also decode the matching textures to PNG in DIR')
    args = parser.parse_args(argv)
    report, textures = survey(args.nup, args.pattern)
    Path(args.report).write_text(report, encoding='utf-8')
    print(f'Report written to {args.report} ({len(textures)} matching textures)')
    if args.extract:
        extract(args.nup, textures, args.extract)
    return 0


if __name__ == '__main__':
    sys.exit(main())
