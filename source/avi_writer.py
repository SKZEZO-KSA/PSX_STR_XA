"""Uncompressed AVI video and PCM audio writer for tool-free export."""
from fractions import Fraction
import struct
import wave
from contextlib import contextmanager


@contextmanager
def chunk(stream, tag, kind=None):
    stream.write(tag+b"\0"*4)
    start = stream.tell()
    if kind:
        stream.write(kind)
    yield start
    end = stream.tell()
    size = end-start
    if size>=2**32:
        raise ValueError("AVI 1.0 cannot hold this video. Export PNG frames instead.")
    stream.seek(start-4)
    stream.write(struct.pack("<I",size))
    stream.seek(end)
    if size & 1:
        stream.write(b"\0")


def record(stream,tag,body):
    with chunk(stream,tag):
        stream.write(body)


def write_avi(target,source,wav,width,height,frames,fps):
    """Write BGR24 video and interleaved PCM using the original frame rate."""
    rate = Fraction(fps).limit_denominator(100100)
    scale,ticks = rate.denominator,rate.numerator
    stride = (width*3+3)&~3
    raw_size,frame_size = width*height*3,stride*height
    with target.open("xb") as stream, source.open("rb") as rgb:
        audio = wave.open(str(wav),"rb") if wav else None
        try:
            _write(stream,rgb,audio,width,height,frames,scale,ticks,stride,raw_size,frame_size)
        finally:
            if audio:
                audio.close()


def _write(f,rgb,audio,w,h,frames,scale,ticks,stride,raw_size,frame_size):
    sample_rate,align = (audio.getframerate(),audio.getsampwidth()*audio.getnchannels()) if audio else (0,0)
    channels = 2 if audio else 1
    samples = audio.getnframes() if audio else 0
    estimated = frame_size*frames + samples*align + frames*60 + 4096
    if estimated>=2**32:
        raise ValueError("AVI 1.0 cannot hold this video. Export PNG frames instead.")
    index = []
    with chunk(f,b"RIFF",b"AVI "):
        with chunk(f,b"LIST",b"hdrl"):
            record(f,b"avih",struct.pack("<14I",round(1_000_000*scale/ticks),
                   int(frame_size*ticks/scale)+sample_rate*align,0,0x110,frames,0,channels,
                   frame_size,w,h,0,0,0,0))
            with chunk(f,b"LIST",b"strl"):
                record(f,b"strh",struct.pack("<4s4sIHH8I4h",b"vids",b"DIB ",0,0,0,
                         0,scale,ticks,0,frames,frame_size,0xffffffff,0,0,0,w,h))
                record(f,b"strf",struct.pack("<IiiHHIIiiII",40,w,h,1,24,0,frame_size,0,0,0,0))
            if audio:
                with chunk(f,b"LIST",b"strl"):
                    record(f,b"strh",struct.pack("<4s4sIHH8I4h",b"auds",b"\0"*4,0,0,0,
                             0,align,sample_rate*align,0,samples,sample_rate*align,0xffffffff,align,0,0,0,0))
                    record(f,b"strf",struct.pack("<HHIIHH",1,audio.getnchannels(),sample_rate,
                             sample_rate*align,align,8*audio.getsampwidth()))
        with chunk(f,b"LIST",b"movi") as origin:
            def emit(tag,payload):
                index.append(struct.pack("<4sIII",tag,16,f.tell()-origin,len(payload)))
                record(f,tag,payload)
            padding = bytes(stride-w*3)
            for i in range(frames):
                pixels = rgb.read(raw_size)
                if len(pixels)!=raw_size:
                    raise ValueError("Incomplete RGB frame")
                rows = []
                for y in range(h-1,-1,-1):
                    start = y*w*3
                    src = pixels[start:start+w*3]
                    row = bytearray(w*3)
                    row[::3],row[1::3],row[2::3] = src[2::3],src[1::3],src[::3]
                    rows.append(bytes(row)+padding)
                emit(b"00db",b"".join(rows))
                if audio:
                    position = (i+1)*sample_rate*scale//ticks
                    block = audio.readframes(max(0,position-audio.tell()))
                    if block:
                        emit(b"01wb",block)
            if audio:
                while tail := audio.readframes(65536):
                    emit(b"01wb",tail)
        record(f,b"idx1",b"".join(index))


def read_avi_rgb(source, target, width, height, frames):
    """Read the uncompressed BGR24 AVI layout emitted by this application."""
    stride = (width * 3 + 3) & ~3
    frame_size = stride * height
    with source.open("rb") as stream, target.open("xb") as rgb:
        head = stream.read(12)
        if len(head) != 12 or head[:4] != b"RIFF" or head[8:] != b"AVI ":
            raise ValueError("Expected an uncompressed AVI file")
        end = struct.unpack_from("<I", head, 4)[0] + 8
        if end > source.stat().st_size:
            raise ValueError("Truncated AVI container")

        def entries(limit):
            while stream.tell() + 8 <= limit:
                tag, size = struct.unpack("<4sI", stream.read(8))
                start = stream.tell()
                next_chunk = start + size + (size & 1)
                if next_chunk > limit:
                    raise ValueError("Invalid AVI chunk length")
                yield tag, start, size
                stream.seek(next_chunk)

        video_header = False
        count = 0
        for tag, start, size in entries(end):
            if tag != b"LIST" or size < 4:
                continue
            kind = stream.read(4)
            if kind == b"hdrl":
                for subtag, substart, subsize in entries(start + size):
                    if subtag != b"LIST" or subsize < 4 or stream.read(4) != b"strl":
                        continue
                    video = False
                    for field, _, length in entries(substart + subsize):
                        if field == b"strh" and length >= 4:
                            video = stream.read(4) == b"vids"
                        elif field == b"strf" and video and length >= 40:
                            _, w, h, planes, bits, compression = struct.unpack("<IiiHHI", stream.read(20))
                            if (w, h, planes, bits, compression) != (width, height, 1, 24, 0):
                                raise ValueError("AVI must use uncompressed BGR24 at the original STR resolution")
                            video_header = True
            if kind == b"movi":
                if not video_header:
                    raise ValueError("AVI is missing its uncompressed video header")
                for frame_tag, _, length in entries(start + size):
                    if frame_tag not in (b"00db", b"00dc"):
                        continue
                    if length != frame_size or count >= frames:
                        raise ValueError("AVI frame size or count differs from the original STR")
                    pixels = stream.read(length)
                    for y in range(height - 1, -1, -1):
                        row = pixels[y * stride:y * stride + width * 3]
                        converted = bytearray(width * 3)
                        converted[::3], converted[1::3], converted[2::3] = row[2::3], row[1::3], row[::3]
                        rgb.write(converted)
                    count += 1
        if count != frames:
            raise ValueError("AVI frame count differs from the original STR")
