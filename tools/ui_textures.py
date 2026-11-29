"""Developer tool: list (and optionally decode) the textures packed in one of the game's UI texture
archives, such as ``UI/Layout2Archive/Common.Product.100.Nin_Ounce_NVN2.bntx.zs`` (read-only).

The pause screen's art (the paper behind the area maps, frames, buttons) is not in loose files:
it sits in these multi-texture BNTX archives. This lists every texture inside (name, size, format)
and, with ``--extract``, decodes the ones whose name matches to PNG in a folder of your choice.
The PNGs come from your copy of the game: keep them on your computer, share only the list.

    python tools/ui_textures.py GAME.nup [--archive Common] [--report ui_list.txt]
                                [--extract OUT_DIR --names "Paper|Map"]
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path.cwd() if (Path.cwd() / 'src' / 'oot_rando').is_dir() else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from oot_rando.formats.inspect_nup import Nup  # noqa: E402
from oot_rando.tracker.ui_textures import ARCHIVES, FORMATS, decode, textures  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('nup', help='your game package (.nup)')
    parser.add_argument('--archive', default='Common', help='Common, Title or ZeldaNotes (default: Common)')
    parser.add_argument('--report', default='ui_textures_list.txt', help='where to write the list')
    parser.add_argument('--extract', metavar='DIR', help='also decode matching textures to PNG in DIR')
    parser.add_argument('--names', default='.', help='regular expression on texture names to extract')
    args = parser.parse_args(argv)
    import zstandard
    nup = Nup(args.nup)
    try:
        data = zstandard.ZstdDecompressor().decompress(nup.read(nup.latest('romfs/' + ARCHIVES.format(args.archive))),
                                                       max_output_size=1 << 30)
    finally:
        nup.stream.close()
    found = textures(data)
    lines = [f'{ARCHIVES.format(args.archive)}: {len(found)} textures', '']
    for name, width, height, fmt, _, _ in sorted(found):
        lines.append(f'{name:60} {width:5} x {height:<5} {FORMATS.get(fmt, (hex(fmt),))[0]}')
    Path(args.report).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'{len(found)} textures listed in {args.report}')
    if args.extract:
        out = Path(args.extract)
        out.mkdir(parents=True, exist_ok=True)
        wanted = re.compile(args.names, re.IGNORECASE)
        ok = 0
        for name, width, height, fmt, layout, raw in found:
            if not wanted.search(name):
                continue
            try:
                decode(width, height, fmt, layout, raw).save(out / (name + '.png'))
                ok += 1
            except Exception as error:     # one texture must not stop the others
                print('fail', name + ':', error)
        print(f'{ok} textures decoded into {out}')


if __name__ == '__main__':
    main()
