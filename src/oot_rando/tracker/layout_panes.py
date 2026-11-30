"""Read the panes of a UI layout (``.bflyt``) from the game's layout archives (read-only).

A layout is a tree of panes (plain panes, pictures, texts, windows), each with a name, a position
(``translate``, layout units, origin at the parent's centre, y up) and a size. The tracker uses
the world map's layout to know where the game draws each area's name banner.
"""
import struct

PANES = {b'pan1', b'pic1', b'txt1', b'wnd1', b'bnd1', b'prt1', b'ali1', b'scr1'}


def _name(raw):
    return raw.split(b'\0', 1)[0].decode('utf-8', 'replace')


def panes(data):
    """[{'name', 'kind', 'parent', 'depth', 'x', 'y', 'width', 'height', 'scale', 'visible',
    'text', 'textures'}] in file order. ``text``: a text pane's default text (else None)."""
    if data[:4] != b'FLYT':
        raise ValueError('Expected FLYT')
    endian = '<' if data[4:6] == b'\xff\xfe' else '>'
    header = struct.unpack_from(endian + 'H', data, 6)[0]
    count = struct.unpack_from(endian + 'H', data, 0x10)[0]
    offset, result, stack, last = header, [], [], None
    textures, materials = [], []
    for _ in range(count):
        if offset + 8 > len(data):
            break
        magic = data[offset:offset + 4]
        size = struct.unpack_from(endian + 'I', data, offset + 4)[0]
        if size < 8:
            break
        if magic == b'txl1':
            number = struct.unpack_from(endian + 'H', data, offset + 8)[0]
            base = offset + 12
            for i in range(number):
                at = base + struct.unpack_from(endian + 'I', data, base + 4 * i)[0]
                textures.append(_name(data[at:at + 128]))
        elif magic == b'mat1':
            number = struct.unpack_from(endian + 'H', data, offset + 8)[0]
            for i in range(number):
                at = offset + struct.unpack_from(endian + 'I', data, offset + 12 + 4 * i)[0]
                materials.append(_name(data[at:at + 0x1c]))
        elif magic in PANES:
            p = offset + 8
            flags = data[p]
            name = _name(data[p + 4:p + 0x1c])
            x, y, _z = struct.unpack_from(endian + '3f', data, p + 0x24)
            sx, sy = struct.unpack_from(endian + '2f', data, p + 0x3c)
            width, height = struct.unpack_from(endian + '2f', data, p + 0x44)
            pane = {'name': name, 'kind': magic.decode(), 'parent': stack[-1] if stack else None,
                    'depth': len(stack), 'x': round(x, 2), 'y': round(y, 2), 'width': round(width, 2),
                    'height': round(height, 2), 'scale': (round(sx, 3), round(sy, 3)),
                    'visible': bool(flags & 1), 'text': None, 'material': None}
            body = p + 0x4c
            try:
                if magic == b'txt1':
                    material = struct.unpack_from(endian + 'H', data, body + 4)[0]
                    pane['material'] = materials[material] if material < len(materials) else material
                    text_offset = struct.unpack_from(endian + 'I', data, body + 0x10)[0]
                    length = struct.unpack_from(endian + 'H', data, body + 2)[0]
                    if text_offset and length:
                        raw = data[offset + text_offset:offset + text_offset + length]
                        pane['text'] = raw.decode('utf-16-le' if endian == '<' else 'utf-16-be',
                                                  'replace').split('\0', 1)[0]
                elif magic == b'pic1':
                    material = struct.unpack_from(endian + 'H', data, body + 0x20)[0]
                    pane['material'] = materials[material] if material < len(materials) else material
            except (struct.error, IndexError):
                pass
            result.append(pane)
            last = name
        elif magic == b'pas1':
            stack.append(last)
        elif magic == b'pae1':
            if stack:
                stack.pop()
        offset += size
    for pane in result:
        pane['textures'] = textures
    return result


def buil_panes(data):
    """The panes of a remake layout (``.buil``, "Nintendo.Ui.ResModels.LayoutResData"):
    {name: {'x', 'y', 'width', 'height', 'scale', 'parent'}}, ``x``/``y`` relative to the parent's
    centre (layout units, y up) and ``ax``/``ay`` the same from the root's centre.

    The file keeps after its "UIL" header a table of pane names and one of pane records (68 bytes:
    scale at +16, translate x/y at +28/+32, parent index at +40, size at +44/+48)."""
    if data[:4] != b'BFFH':
        raise ValueError('Expected a BFFH layout')
    head = data.find(b'UIL\0')
    if head < 0:
        raise ValueError('No UIL header')
    names_at, records_at = struct.unpack_from('<QQ', data, head + 0x20)
    count = struct.unpack_from('<I', data, head + 0x38)[0]
    names, records = [], []
    for i in range(count):
        at = struct.unpack_from('<Q', data, names_at + 8 * i)[0]
        names.append(data[at:data.index(b'\0', at)].decode('utf-8', 'replace'))
        records.append(struct.unpack_from('<Q', data, records_at + 8 * i)[0])
    result = {}
    for name, at in zip(names, records):
        sx, sy = struct.unpack_from('<2f', data, at + 16)
        x, y = struct.unpack_from('<2f', data, at + 28)
        parent = struct.unpack_from('<I', data, at + 40)[0]
        width, height = struct.unpack_from('<2f', data, at + 44)
        result[name] = {'x': x, 'y': y, 'width': width, 'height': height, 'scale': (sx, sy),
                        'parent': names[parent] if parent < len(names) else None}
    for pane in result.values():                 # from the root: the parents' positions added
        ax, ay, seen, up = pane['x'], pane['y'], set(), pane['parent']
        while up and up not in seen and up in result:
            seen.add(up)
            ax += result[up]['x']
            ay += result[up]['y']
            up = result[up]['parent']
        pane['ax'], pane['ay'] = ax, ay
    return result


def ancestors(found, name):
    """The names of a pane's parents, nearest first."""
    out, up = [], found.get(name, {}).get('parent')
    while up and up not in out and up in found:
        out.append(up)
        up = found[up]['parent']
    return out
