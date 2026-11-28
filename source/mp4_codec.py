"""Studio MP4 profile: all-intra AVC with I_PCM macroblocks."""
from fractions import Fraction
import struct

from mov_codec import MATRIX, atom, locate, u32


class Bits:
    def __init__(self):
        self.data = bytearray()
        self.pending = ""

    def add(self, value, count):
        self.pending += format(value, f"0{count}b")
        while len(self.pending) >= 8:
            self.data.append(int(self.pending[:8], 2))
            self.pending = self.pending[8:]

    def ue(self, value):
        size = (value + 1).bit_length()
        self.add(value + 1, 2 * size - 1)

    def aligned(self):
        if self.pending:
            self.add(0, 8 - len(self.pending))
        return bytes(self.data)

    def rbsp(self):
        self.add(1, 1)
        return self.aligned()


def escape(data):
    output = bytearray()
    zeros = 0
    for byte in data:
        if zeros == 2 and byte <= 3:
            output.append(3)
            zeros = 0
        output.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return bytes(output)


def unescape(data):
    output = bytearray()
    zeros = 0
    for byte in data:
        if zeros == 2 and byte == 3:
            zeros = 0
            continue
        output.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return output


def parameters(width, height):
    if width <= 0 or height <= 0 or width % 2 or height % 2 or max(width, height) > 1024:
        raise ValueError("MP4 requires even dimensions up to 1024 pixels")
    w, h = (width + 15) // 16, (height + 15) // 16
    s = Bits()
    for value in (66, 192, 51):
        s.add(value, 8)
    for value in (0, 0, 2, 0):
        s.ue(value)
    s.add(0, 1)
    s.ue(w - 1)
    s.ue(h - 1)
    s.add(3, 2)
    crop = width != w * 16 or height != h * 16
    s.add(int(crop), 1)
    if crop:
        for value in (0, (w * 16 - width) // 2, 0, (h * 16 - height) // 2):
            s.ue(value)
    s.add(0, 1)
    p = Bits()
    p.ue(0)
    p.ue(0)
    p.add(0, 2)
    for _ in range(3):
        p.ue(0)
    p.add(0, 3)
    for _ in range(3):
        p.ue(0)
    p.add(0, 3)
    return b"\x67" + escape(s.rbsp()), b"\x68" + escape(p.rbsp())


def macroblock_headers():
    bits = Bits()
    for value in (0, 2, 0):
        bits.ue(value)
    bits.add(0, 4)
    bits.ue(0)
    bits.add(0, 2)
    bits.ue(0)
    bits.ue(25)
    first = bits.aligned()
    bits = Bits()
    bits.ue(25)
    return first, bits.aligned()


def encode_picture(rgb, width, height):
    first, following = macroblock_headers()
    data = bytearray()
    for top in range(0, height, 16):
        for left in range(0, width, 16):
            data.extend(following if data else first)
            y_plane, u_plane, v_plane = bytearray(), bytearray(), bytearray()
            for y in range(16):
                row = min(top + y, height - 1) * width
                for x in range(16):
                    pos = 3 * (row + min(left + x, width - 1))
                    r, g, b = rgb[pos:pos + 3]
                    y_plane.append(((66*r + 129*g + 25*b + 128) >> 8) + 16)
                    if not ((x | y) & 1):
                        u_plane.append(((-38*r - 74*g + 112*b + 128) >> 8) + 128)
                        v_plane.append(((112*r - 94*g - 18*b + 128) >> 8) + 128)
            data.extend(y_plane + u_plane + v_plane)
    return b"\x65" + escape(data + b"\x80")


def decode_picture(nal, width, height):
    if nal[:1] != b"\x65":
        raise ValueError("Expected the Studio AVC intra-frame profile")
    data = unescape(nal[1:])
    pos = 0
    first, following = macroblock_headers()
    rgb = bytearray(width * height * 3)
    for top in range(0, height, 16):
        for left in range(0, width, 16):
            header = following if pos else first
            if data[pos:pos + len(header)] != header:
                raise ValueError("Unsupported AVC macroblock")
            pos += len(header)
            block = data[pos:pos + 384]
            if len(block) != 384:
                raise ValueError("Truncated AVC macroblock")
            pos += 384
            for y in range(min(16, height - top)):
                for x in range(min(16, width - left)):
                    luma = block[y * 16 + x] - 16
                    chroma = y // 2 * 8 + x // 2
                    u, v = block[256 + chroma] - 128, block[320 + chroma] - 128
                    r = (298*luma + 409*v + 128) >> 8
                    g = (298*luma - 100*u - 208*v + 128) >> 8
                    b = (298*luma + 516*u + 128) >> 8
                    index = ((top + y) * width + left + x) * 3
                    rgb[index:index + 3] = bytes(max(0, min(255, v)) for v in (r, g, b))
    if data[pos:] != b"\x80":
        raise ValueError("Unexpected AVC data after the final macroblock")
    return rgb


def headers(width, height, sizes, fps, offset):
    sps, pps = parameters(width, height)
    avcc = atom(b"avcC", b"\x01" + sps[1:4] + b"\xff\xe1",
                struct.pack(">H", len(sps)), sps, b"\x01", struct.pack(">H", len(pps)), pps)
    rate = Fraction(fps).limit_denominator(100100)
    ticks = rate.denominator
    clock = u32(0, 0, 0, rate.numerator, len(sizes) * ticks)
    movie = atom(b"mvhd", clock, u32(65536), bytes(12), MATRIX, bytes(24), u32(2))
    track = atom(b"tkhd", u32(3, 0, 0, 1, 0, len(sizes) * ticks), bytes(16), MATRIX,
                 u32(width << 16, height << 16))
    handler = atom(b"hdlr", u32(0), b"\0\0\0\0vide", bytes(12), b"Video\0")
    visual = atom(b"avc1", bytes(6), struct.pack(">H", 1), bytes(16),
                  struct.pack(">HH", width, height), u32(72 << 16, 72 << 16, 0),
                  struct.pack(">H", 1), bytes(32), struct.pack(">HH", 24, 65535), avcc)
    table = atom(b"stbl", atom(b"stsd", u32(0, 1), visual),
                 atom(b"stts", u32(0, 1, len(sizes), ticks)),
                 atom(b"stsc", u32(0, 1, 1, len(sizes), 1)),
                 atom(b"stsz", u32(0, 0, len(sizes), *sizes)), atom(b"stco", u32(0, 1, offset)))
    data = atom(b"dinf", atom(b"dref", u32(0, 1), atom(b"url ", u32(1))))
    info = atom(b"minf", atom(b"vmhd", u32(1, 0, 0)), data, table)
    media = atom(b"mdia", atom(b"mdhd", clock, bytes(4)), handler, info)
    return atom(b"moov", movie, atom(b"trak", track, media))


def write_mp4(target, source, width, height, count, fps):
    parameters(width, height)
    ftyp = atom(b"ftyp", b"isom", u32(512), b"isomiso2avc1mp41")
    sizes = []
    frame_size = width * height * 3
    if source.stat().st_size != frame_size * count:
        raise ValueError("Incomplete RGB video")
    with target.open("xb") as out, source.open("rb") as rgb:
        try:
            out.write(ftyp + u32(0) + b"mdat")
            for _ in range(count):
                packet = encode_picture(rgb.read(frame_size), width, height)
                sizes.append(len(packet) + 4)
                if out.tell() + sizes[-1] >= 1 << 32:
                    raise ValueError("MP4 exceeds the native 4 GB limit")
                out.write(u32(len(packet)) + packet)
            end = out.tell()
            out.write(headers(width, height, sizes, fps, len(ftyp) + 8))
            out.seek(len(ftyp))
            out.write(u32(end - len(ftyp)))
        except Exception:
            out.close()
            target.unlink()
            raise


def read_mp4_rgb(source, target, width, height, count):
    parameters(width, height)
    with source.open("rb") as stream:
        length = source.stat().st_size
        mdat, end = locate(stream, 0, length, (b"mdat",))
        table = locate(stream, 0, length, (b"moov", b"trak", b"mdia", b"minf", b"stbl"))

        def read(tag, size):
            start, stop = locate(stream, *table, (tag,))
            if stop - start != size:
                raise ValueError("Expected the Studio MP4 sample layout")
            stream.seek(start)
            return stream.read(size)

        if read(b"stco", 12) != u32(0, 1, mdat) or read(b"stsc", 20) != u32(0, 1, 1, count, 1):
            raise ValueError("Expected the Studio MP4 chunk layout")
        sizes = read(b"stsz", 12 + 4 * count)
        if sizes[:12] != u32(0, 0, count):
            raise ValueError("MP4 frame count differs from the original STR")
        stream.seek(mdat)
        with target.open("xb") as rgb:
            for (size,) in struct.iter_unpack(">I", sizes[12:]):
                if not 5 <= size <= end - stream.tell() or size > width * height * 4 + 16384:
                    raise ValueError("Invalid MP4 frame length")
                length = stream.read(4)
                if length != u32(size - 4):
                    raise ValueError("Expected one AVC NAL per frame")
                rgb.write(decode_picture(stream.read(size - 4), width, height))
