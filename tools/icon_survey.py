"""Developer tool: list the game's item icons and its pause-menu layouts (read-only).

Writes the names of every icon (``UI/Tex/Icon/<name>.bntx.zs``), the names of every UI layout,
and the panes (name, position) of the layouts that look like the Items, Equipment and
Collection screens, so the Map Tracker's item picker can lay its icons out like the game's.
Names and numbers only: no picture is written.

    python tools/icon_survey.py GAME.nup [--report icon_survey.txt]
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path.cwd() if (Path.cwd() / 'src' / 'oot_rando').is_dir() else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from oot_rando.formats.inspect_nup import Nup  # noqa: E402
from oot_rando.formats.inspect_resources import decompress, dictionaries, sarc  # noqa: E402
from oot_rando.tracker.layout_panes import buil_panes  # noqa: E402

MENU_WORDS = re.compile(r'item|equip|collect|quest|pouch|inventory|menu|pause|song|gear|weapon', re.I)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('nup')
    parser.add_argument('--report', default='icon_survey.txt')
    args = parser.parse_args(argv)
    lines = []
    nup = Nup(args.nup)
    try:
        icons = sorted({e.split('/romfs/UI/Tex/Icon/', 1)[1].split('.bntx', 1)[0]
                        for e in nup.entries if '/romfs/UI/Tex/Icon/' in e})
        lines.append(f'== {len(icons)} icons (UI/Tex/Icon)')
        lines += icons
        dicts = dictionaries(nup)
        archives = sorted({e.split('/romfs/', 1)[1] for e in nup.entries
                           if '/romfs/UI/Layout2Archive/' in e and e.endswith('.blarc.zs')})
        for archive in archives:
            try:
                files = sarc(decompress(nup.read(nup.latest('romfs/' + archive)), dicts))
            except Exception as error:      # noqa: BLE001 - one archive must not stop the survey
                lines.append(f'== {archive}: unreadable ({error})')
                continue
            layouts = sorted(path for path in files if path.endswith('.buil'))
            lines.append(f'== {archive}: {len(layouts)} layouts')
            lines += ['  ' + path.rsplit('/', 1)[-1] for path in layouts]
            for path in layouts:
                name = path.rsplit('/', 1)[-1]
                if not MENU_WORDS.search(name):
                    continue
                try:
                    panes = buil_panes(files[path])
                except Exception as error:  # noqa: BLE001
                    lines.append(f'-- {name}: unreadable ({error})')
                    continue
                lines.append(f'-- {name}: {len(panes)} panes')
                for pane, info in panes.items():
                    def num(key):
                        value = info.get(key)
                        return f'{value:.1f}' if isinstance(value, (int, float)) else str(value)
                    lines.append(f"    {pane}  x={num('ax')} y={num('ay')} w={num('width')} h={num('height')} "
                                 f"parent={info.get('parent')}")
    finally:
        nup.stream.close()
    Path(args.report).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'{len(icons)} icons, {len(archives)} layout archives: {args.report}')


if __name__ == '__main__':
    main()
