"""Developer tool: size up the game's item models as "donors" for a custom item model (read-only).

A new model (a Present, say) can go into the game without any outside model tool by writing
our own triangles and texture *into a copy* of an existing item model, the way OotrR already
builds the Archipelago item from the Fire Medallion (patching/ap_item.py): same buffers, same
sizes, so nothing else in the file moves. For that, the donor must have at least as many
vertices and triangles as the new model, a vertex layout we can write, and no skinning.

This lists, for every model file matching ``--pattern`` (default: item models), its BFRES
version, and for each shape: vertex count, triangle count per level of detail, vertex
attributes with their formats, and the material names. Only numbers and names are written:
nothing of the game's models or textures leaves your computer.

    (from your OotrR folder) python tools/model_survey.py GAME.nup [--report model_survey.txt] [--pattern "^Model/Item_"]
"""
import argparse
import re
import struct
import sys
from pathlib import Path

ROOT = Path.cwd() if (Path.cwd() / 'src' / 'oot_rando').is_dir() else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from oot_rando.formats.inspect_nup import Nup  # noqa: E402
from oot_rando.formats.inspect_resources import decompress, dictionaries  # noqa: E402

# Vertex attribute formats (high byte: component layout, low byte: type), as named by Switch Toolbox.
FORMATS = {
    0x0201: 'u8 unorm', 0x0202: 'u8 snorm', 0x0203: 'u8 uint', 0x0204: 'u8 sint',
    0x0901: 'u8x2 unorm', 0x0902: 'u8x2 snorm', 0x0903: 'u8x2 uint',
    0x0B01: 'u8x4 unorm', 0x0B02: 'u8x4 snorm', 0x0B03: 'u8x4 uint',
    0x0E02: '10_10_10_2 snorm', 0x0E01: '10_10_10_2 unorm',
    0x0A01: 'u16 unorm', 0x0A05: 'f16', 0x1201: 'u16x2 unorm', 0x1202: 'u16x2 snorm', 0x1205: 'f16x2',
    0x1501: 'u16x4 unorm', 0x1505: 'f16x4', 0x1405: 'f32', 0x1705: 'f32x2', 0x1805: 'f32x3', 0x1905: 'f32x4',
    0x1703: 'u32x2', 0x1803: 'u32x3', 0x1903: 'u32x4',
}
INDEX_FORMATS = {0: 'u8', 1: 'u16', 2: 'u32'}


def string(data, offset):
    length = struct.unpack_from('<H', data, offset)[0]
    return bytes(data[offset + 2:offset + 2 + length]).decode('utf-8', 'replace')


def survey_model(data):
    """{'version', 'shapes': [...], 'materials': [...]} of one decompressed BFRES."""
    if data[:8] != b'FRES    ':
        raise ValueError('not a BFRES model')
    micro, minor, major = data[8], data[9], struct.unpack_from('<H', data, 10)[0]
    rlt = struct.unpack_from('<I', data, 0x18)[0]
    if data[rlt:rlt + 4] != b'_RLT':
        raise ValueError('relocation table not found')
    buffers = struct.unpack_from('<QI', data, rlt + 16 + 24)[1]
    result = {'version': f'{major}.{minor}.{micro}', 'size': len(data), 'shapes': [], 'materials': []}
    at = data.find(b'FSHP')
    while 0 <= at < rlt:
        shape = {'name': '?'}
        try:
            shape['name'] = string(data, struct.unpack_from('<Q', data, at + 8)[0])
            fvtx = struct.unpack_from('<Q', data, at + 0x10)[0]
            if data[fvtx:fvtx + 4] != b'FVTX':
                raise ValueError('no vertex block')
            shape['vertices'] = struct.unpack_from('<I', data, fvtx + 0x50)[0]
            shape['buffers'] = data[fvtx + 0x4D]
            attributes = struct.unpack_from('<Q', data, fvtx + 8)[0]
            shape['attributes'] = []
            for index in range(data[fvtx + 0x4C]):
                entry = attributes + index * 16
                name = string(data, struct.unpack_from('<Q', data, entry)[0])
                fmt = struct.unpack_from('<H', data, entry + 8)[0]
                offset, buffer = struct.unpack_from('<HH', data, entry + 12)
                shape['attributes'].append((name, FORMATS.get(fmt, hex(fmt)), buffer, offset))
            shape['skinned'] = any(a[0].startswith(('_i', '_w')) for a in shape['attributes'])
            shape['lods'] = []
            mesh_array = struct.unpack_from('<Q', data, at + 0x18)[0]
            for level in range(data[at + 0x5B]):
                start, primitive, kind, total, base = struct.unpack_from('<5I', data, mesh_array + level * 0x38 + 0x20)
                shape['lods'].append((total // 3 if primitive == 3 else total, INDEX_FORMATS.get(kind, kind), primitive))
        except (struct.error, ValueError, IndexError) as error:
            shape['error'] = str(error)
        result['shapes'].append(shape)
        at = data.find(b'FSHP', at + 4)
    at = data.find(b'FMAT')
    while 0 <= at < rlt:
        try:
            result['materials'].append(string(data, struct.unpack_from('<Q', data, at + 8)[0]))
        except (struct.error, IndexError):
            pass
        at = data.find(b'FMAT', at + 4)
    return result


def report_lines(path, info):
    lines = [f'{path}  (BFRES {info["version"]}, {info["size"]:,} bytes)']
    for shape in info['shapes']:
        if 'error' in shape:
            lines.append(f'  shape {shape["name"]}: could not read ({shape["error"]})')
            continue
        tris = ', '.join(f'{t} tris' for t, _, _ in shape['lods'])
        kinds = {k for _, k, _ in shape['lods']}
        lines.append(f'  shape {shape["name"]}: {shape["vertices"]} vertices, LODs [{tris}], '
                     f'index {"/".join(map(str, kinds))}, {shape["buffers"]} buffer(s)'
                     + (', SKINNED' if shape['skinned'] else ''))
        lines.append('    ' + '; '.join(f'{n} {f} (buf {b} +{o})' for n, f, b, o in shape['attributes']))
    if info['materials']:
        lines.append('  materials: ' + ', '.join(info['materials']))
    return lines


def survey(nup_path, pattern):
    nup = Nup(nup_path)
    dicts = dictionaries(nup)
    members = {}
    for package in ('0', '1'):
        prefix = package + '/romfs/'
        for member in nup.entries:
            if member.startswith(prefix):
                members[member[len(prefix):]] = member
    rx = re.compile(pattern)
    paths = sorted(p for p in members if p.endswith('.bfres.zs') and rx.search(p))
    lines, donors = [f'{len(paths)} model files match {pattern!r}', ''], []
    for path in paths:
        try:
            info = survey_model(decompress(nup.read(members[path]), dicts))
        except Exception as error:      # one odd file must not stop the survey
            lines += [f'{path}: could not read ({error})', '']
            continue
        lines += report_lines(path, info) + ['']
        ok = [s for s in info['shapes'] if 'error' not in s and not s['skinned'] and s['lods']]
        if ok:
            best = max(ok, key=lambda s: s['vertices'])
            donors.append((best['vertices'], best['lods'][0][0], path, best['name']))
    lines += ['Best unskinned donor shapes (vertices, triangles at LOD 0, file, shape):']
    lines += [f'  {v:6} {t:6}  {p}  {s}' for v, t, p, s in sorted(donors, reverse=True)[:40]]
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('nup', help='your game package (.nup)')
    parser.add_argument('--report', default='model_survey.txt', help='text report to write')
    parser.add_argument('--pattern', default=r'^Model/(Item_|Obj_TBox|Obj_Tbox|TBox)',
                        help='regular expression on the RomFS path of the models to list')
    args = parser.parse_args()
    lines = survey(args.nup, args.pattern)
    Path(args.report).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'{lines[0]}; report written to {args.report}')


if __name__ == '__main__':
    main()
