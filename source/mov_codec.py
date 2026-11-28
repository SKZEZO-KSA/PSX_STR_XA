"""Native QuickTime MOV for uncompressed 24-bit RGB video."""
from fractions import Fraction
import struct

MATRIX = struct.pack(">9I", 65536, 0, 0, 0, 65536, 0, 0, 0, 1 << 30)


def u32(*values):
    return struct.pack(f">{len(values)}I", *values)


def atom(tag, *parts):
    return u32(8 + sum(map(len, parts))) + tag + b"".join(parts)


def movie_headers(width, height, frames, fps, offset):
    rate = Fraction(fps).limit_denominator(100100)
    scale, ticks = rate.numerator, rate.denominator
    duration = frames * ticks
    clock = u32(0, 0, 0, scale, duration)
    movie = atom(b"mvhd", clock, u32(65536), bytes(12), MATRIX, bytes(24), u32(2))
    track = atom(b"tkhd", u32(3, 0, 0, 1, 0, duration), bytes(16), MATRIX,
                 u32(width << 16, height << 16))
    media = atom(b"mdhd", clock, bytes(4))
    handler = atom(b"hdlr", u32(0), b"mhlrvide", bytes(12), b"\x05Video")
    entry = atom(b"raw ", bytes(6), struct.pack(">H", 1), bytes(16),
                 struct.pack(">HH", width, height), u32(72 << 16, 72 << 16, 0),
                 struct.pack(">H", 1), b"\x03RGB" + bytes(28), struct.pack(">HH", 24, 65535))
    table = atom(b"stbl", atom(b"stsd", u32(0, 1), entry),
                 atom(b"stts", u32(0, 1, frames, ticks)),
                 atom(b"stsc", u32(0, 1, 1, frames, 1)),
                 atom(b"stsz", u32(0, width * height * 3, frames)),
                 atom(b"stco", u32(0, 1, offset)))
    data = atom(b"dinf", atom(b"dref", u32(0, 1), atom(b"url ", u32(1))))
    info = atom(b"minf", atom(b"vmhd", u32(1, 0, 0)), data, table)
    return atom(b"moov", movie, atom(b"trak", track, atom(b"mdia", media, handler, info)))


def write_mov(target, source, width, height, frames, fps):
    ftyp = atom(b"ftyp", b"qt  ", u32(0), b"qt  ")
    size = width * height * 3 * frames
    if size + 8 >= 1 << 32 or source.stat().st_size != size:
        raise ValueError("MOV RGB data is incomplete or exceeds the native 4 GB limit")
    headers = movie_headers(width, height, frames, fps, len(ftyp) + 8)
    with target.open("xb") as output, source.open("rb") as rgb:
        try:
            output.write(ftyp + u32(size + 8) + b"mdat")
            while block := rgb.read(1024 * 1024):
                output.write(block)
            output.write(headers)
        except OSError:
            output.close()
            target.unlink()
            raise


def children(stream, start, end):
    while start + 8 <= end:
        stream.seek(start)
        size, tag = struct.unpack(">I4s", stream.read(8))
        if not 8 <= size <= end - start:
            raise ValueError("Invalid MOV atom length")
        yield tag, start + 8, start + size
        start += size
    if start != end:
        raise ValueError("Truncated MOV atom")


def locate(stream, start, end, tags):
    for tag in tags:
        for name, body, limit in children(stream, start, end):
            if name == tag:
                start, end = body, limit
                break
        else:
            raise ValueError(f"MOV is missing {tag.decode('ascii')}")
    return start, end


def read_mov_rgb(source, target, width, height, frames):
    with source.open("rb") as stream:
        length = source.stat().st_size
        media_start, media_end = locate(stream, 0, length, (b"mdat",))
        table = locate(stream, 0, length, (b"moov", b"trak", b"mdia", b"minf", b"stbl"))

        def read(tag, minimum):
            start, end = locate(stream, *table, (tag,))
            if end - start < minimum:
                raise ValueError("Truncated MOV sample table")
            stream.seek(start)
            return stream.read(minimum)

        description = read(b"stsd", 94)
        if (description[4:8] != u32(1) or description[12:16] != b"raw "
                or struct.unpack_from(">HH", description, 40) != (width, height)
                or struct.unpack_from(">H", description, 90)[0] != 24):
            raise ValueError("MOV must use 24-bit uncompressed RGB at the original STR resolution")
        if read(b"stsc", 20)[4:] != u32(1, 1, frames, 1):
            raise ValueError("MOV must use the Studio single-chunk layout")
        bytes_per_frame = width * height * 3
        if read(b"stsz", 12)[4:] != u32(bytes_per_frame, frames):
            raise ValueError("MOV frame count differs from the original STR")
        offset_entry, offset = struct.unpack(">II", read(b"stco", 12)[4:])
        remaining = bytes_per_frame * frames
        if offset_entry != 1 or not media_start <= offset <= media_end - remaining:
            raise ValueError("Invalid MOV video offset")
        stream.seek(offset)
        with target.open("xb") as rgb:
            while remaining:
                block = stream.read(min(remaining, 1024 * 1024))
                if not block:
                    raise ValueError("Truncated MOV video")
                rgb.write(block)
                remaining -= len(block)
