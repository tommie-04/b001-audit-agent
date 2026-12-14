"""Bounded PNG validation before writing any object. No native decoder dependency."""
import struct
import zlib

MAX_BYTES = 10 * 1024**2
DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
ADAM7 = [(0,0,8,8), (4,0,8,8), (0,4,4,8), (2,0,4,4), (0,2,2,4), (1,0,2,2), (0,1,1,2)]


def valid_png(data):
    if len(data) > MAX_BYTES or data[:8] != b'\x89PNG\r\n\x1a\n':
        return False
    offset = 8
    compressed = bytearray()
    palette = started = ended = False
    while offset + 12 <= len(data):
        length, kind = struct.unpack_from('>I4s', data, offset)
        end = offset + 8 + length
        if end + 4 > len(data) or zlib.crc32(data[offset+4:end]) != struct.unpack_from('>I', data, end)[0]:
            return False
        chunk = data[offset+8:end]
        if offset == 8:
            if kind != b'IHDR' or length != 13:
                return False
            w, h, depth, color, compression, filt, interlace = struct.unpack('>IIBBBBB', chunk)
            if (not w or not h or max(w,h) > 8192 or w*h > 16_000_000 or compression or filt
                    or interlace > 1 or depth not in DEPTHS.get(color, ())):
                return False
        elif kind == b'PLTE':
            if palette or started or color in (0,4) or not length or length % 3 or length > 768 or (color == 3 and length > 3 << depth):
                return False
            palette = True
        elif kind == b'IDAT':
            if ended or (color == 3 and not palette):
                return False
            started = True
            compressed.extend(chunk)
        elif kind == b'IEND':
            if length or end+4 != len(data) or not compressed:
                return False
            break
        elif not kind.isalpha() or kind[0] < 97 or kind == b'acTL':
            return False
        elif started:
            ended = True
        offset = end + 4
    else:
        return False

    passes = ADAM7 if interlace else [(0,0,1,1)]
    rows = []
    for x,y,dx,dy in passes:
        width = len(range(x,w,dx))
        if width:
            rows.extend([1 + (width * depth * CHANNELS[color] + 7)//8] * len(range(y,h,dy)))
    decoder = zlib.decompressobj()
    try:
        pixels = decoder.decompress(compressed, sum(rows)+1)
    except zlib.error:
        return False
    if not decoder.eof or decoder.unused_data or len(pixels) != sum(rows):
        return False
    pos = 0
    for stride in rows:
        if pixels[pos] > 4:
            return False
        pos += stride
    return True
