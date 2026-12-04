"""Textures packed in the game's multi-texture UI archives (``UI/Layout2Archive/*.bntx.zs``).

Used by the Map Tracker for the pause screen's map paper (``LocalMapPaper_*``), decoded from the
player's own game like the maps (nothing ships with OotrR); ``tools/ui_textures.py`` lists them.
"""
import struct

ARCHIVES = 'UI/Layout2Archive/{}.Product.100.Nin_Ounce_NVN2.bntx.zs'
ASTC = {0x2d: (4, 4), 0x2e: (5, 4), 0x2f: (5, 5), 0x30: (6, 5), 0x31: (6, 6),
        0x32: (8, 5), 0x33: (8, 6), 0x34: (8, 8)}
# format type -> (name, block width, block height, bytes per block)
FORMATS = {0x02: ('R8', 1, 1, 1), 0x07: ('R5G6B5', 1, 1, 2), 0x09: ('R8G8', 1, 1, 2), 0x0b: ('R8G8B8A8', 1, 1, 4),
           0x0c: ('B8G8R8A8', 1, 1, 4), 0x1a: ('BC1', 4, 4, 8), 0x1b: ('BC2', 4, 4, 16), 0x1c: ('BC3', 4, 4, 16),
           0x1d: ('BC4', 4, 4, 8), 0x1e: ('BC5', 4, 4, 16), 0x1f: ('BC6H', 4, 4, 16), 0x20: ('BC7', 4, 4, 16)}
FORMATS.update({k: (f'ASTC{w}x{h}', w, h, 16) for k, (w, h) in ASTC.items()})


def name_at(data, offset):
    length = struct.unpack_from('<H', data, offset)[0]
    return bytes(data[offset + 2:offset + 2 + length]).decode('utf-8', 'replace')


def textures(data):
    """[(name, width, height, format type, block height log2, image bytes)] of a BNTX."""
    if data[:4] != b'BNTX':
        raise ValueError('not a BNTX archive')
    found, at = [], data.find(b'BRTI')
    while at >= 0:
        try:
            tile_mode = struct.unpack_from('<H', data, at + 0x12)[0]
            fmt = struct.unpack_from('<I', data, at + 0x1C)[0] >> 8
            width, height = struct.unpack_from('<II', data, at + 0x24)
            layout = struct.unpack_from('<I', data, at + 0x34)[0] & 7
            size = struct.unpack_from('<I', data, at + 0x50)[0]
            name = name_at(data, struct.unpack_from('<Q', data, at + 0x60)[0])
            mips = struct.unpack_from('<Q', data, at + 0x70)[0]
            start = struct.unpack_from('<Q', data, mips)[0]
            if tile_mode == 0 and 0 < width <= 8192 and 0 < height <= 8192:
                found.append((name, width, height, fmt, layout, data[start:start + size]))
        except (struct.error, IndexError):
            pass
        at = data.find(b'BRTI', at + 4)
    return found


def deblock(raw, width_blocks, height_blocks, bpe, block_height_log2):
    """Tegra block-linear -> linear rows, for any bytes-per-element (GOB = 64 bytes x 8 rows)."""
    gob_height = 1 << block_height_log2
    row_bytes = width_blocks * bpe
    width_gobs = -(-row_bytes // 64)
    out = bytearray(row_bytes * height_blocks)
    for y in range(height_blocks):
        gob_row = (y // (8 * gob_height)) * 512 * gob_height * width_gobs + ((y % (8 * gob_height)) // 8) * 512
        y_in = (y & 1) * 16 + ((y >> 1) & 1) * 32 + ((y >> 2) & 1) * 128      # address bits y0 y1 . y2
        for xb in range(0, row_bytes, 16 if bpe >= 16 else bpe):
            step = 16 if bpe >= 16 else bpe
            address = (gob_row + (xb // 64) * 512 * gob_height + y_in
                       + (xb & 15) + ((xb >> 4) & 1) * 64 + ((xb >> 5) & 1) * 256)   # bytes 0-3, x4, x5
            out[y * row_bytes + xb:y * row_bytes + xb + step] = raw[address:address + step]
    return bytes(out)


def decode(width, height, fmt, layout, raw):
    import texture2ddecoder
    from PIL import Image
    name, bw, bh, bpe = FORMATS[fmt]
    wb, hb = -(-width // bw), -(-height // bh)
    linear = deblock(raw, wb, hb, bpe, layout)
    if fmt in ASTC:
        return Image.frombytes('RGBA', (width, height), texture2ddecoder.decode_astc(linear, width, height, bw, bh), 'raw', 'BGRA')
    if name.startswith('BC'):
        decoder = {'BC1': texture2ddecoder.decode_bc1, 'BC3': texture2ddecoder.decode_bc3,
                   'BC4': texture2ddecoder.decode_bc4, 'BC5': texture2ddecoder.decode_bc5,
                   'BC7': texture2ddecoder.decode_bc7}[name]
        return Image.frombytes('RGBA', (width, height), decoder(linear, width, height), 'raw', 'BGRA')
    mode = {'R8': 'L', 'R8G8B8A8': 'RGBA', 'B8G8R8A8': 'RGBA'}[name]
    return Image.frombytes(mode, (width, height), linear, 'raw', 'BGRA' if name == 'B8G8R8A8' else mode)
