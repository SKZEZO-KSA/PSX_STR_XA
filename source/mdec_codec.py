"""In-process MDEC codec and standard STR frame demultiplexing."""
import ctypes
import mmap
from pathlib import Path
import struct

from str_repack import CHUNK, OFFSETS, fix_sector, video_frames, preview_frames
from str_variants import bs_header, cdxa_range, iki_table, read_special, special_packet

_codec = ctypes.CDLL(str(Path(__file__).with_name("mdec_native.dll")))
_codec.mdec_init.argtypes = []
_codec.mdec_init.restype = None
_codec.mdec_init()
_codec.mdec_decode.argtypes = (ctypes.c_char_p, ctypes.c_size_t,
                               ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p)
_codec.mdec_decode.restype = ctypes.c_int
_codec.mdec_decode_lain.argtypes = _codec.mdec_decode.argtypes
_codec.mdec_decode_lain.restype = ctypes.c_int
_codec.mdec_decode_iki.argtypes = (ctypes.c_char_p,ctypes.c_size_t,ctypes.c_size_t,
                                  ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p)
_codec.mdec_decode_iki.restype = ctypes.c_int
_codec.mdec_encode.argtypes = (ctypes.c_char_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_int,
                               ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t)
_codec.mdec_encode.restype = ctypes.c_int


def decode_frame(packet, width, height):
    if not (0 < width <= 4096 and 0 < height <= 4096):
        raise ValueError("Invalid MDEC frame dimensions")
    result = ctypes.create_string_buffer(width*height*3)
    iki = None if bs_header(packet) else iki_table(packet,width,height)
    if iki:
        offset,codes = iki
        table = (ctypes.c_uint16*len(codes))(*codes)
        status = _codec.mdec_decode_iki(packet,len(packet),offset,width,height,table,result)
    elif len(packet)>=8 and 1<=packet[0]<=63 and 1<=packet[1]<=63 and packet[6:8]==bytes(2) and (
            packet[2:4]==b"\0\x38" or int.from_bytes(packet[2:4],"little")<=4765):
        status = _codec.mdec_decode_lain(packet,len(packet),width,height,result)
    else:
        status = _codec.mdec_decode(packet,len(packet),width,height,result)
    if status:
        raise ValueError(f"Unsupported or damaged MDEC frame ({status})")
    return result.raw


def decode_video_frame(data, frame, width, height):
    packet = b"".join(data[frame.chunks[i]+32:frame.chunks[i]+2048]
                      for i in range(frame.count))[:frame.size]
    if not bs_header(packet) and bs_header(packet[40:48]) and packet[46:48]==b"\1\0":
        packet = packet[40:]
    return decode_frame(packet, width, height)


def preview_first_frame(source, offset, sector_size, sector_count):
    with source.open("rb") as stream:
        stream.seek(offset)
        data = stream.read(min(sector_count, 256) * sector_size)
    frames = preview_frames(data, sector_size)
    if not frames:
        return None
    frame = frames[0][1]
    width, height = struct.unpack("<HH", frame.dimensions)
    return width, height, decode_video_frame(data, frame, width, height)


def decode_str(source, sector_size, target, dimensions, on_first_frame=None, special=False, *, recover_corrupt=False):
    with Path(source).open("rb") as stream, mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as mapped:
        begin,end=cdxa_range(mapped)
        data=mapped[begin:end] if begin else mapped
        if special:
            with Path(target).open("wb") as output:
                for index,frame in enumerate(read_special(data,sector_size)):
                    if (frame.width,frame.height)!=dimensions:
                        raise ValueError("Video dimensions change within the stream")
                    rgb=decode_frame(special_packet(data,frame),frame.width,frame.height)
                    output.write(rgb)
                    if index==0 and on_first_frame:
                        on_first_frame(rgb)
            return
        frames = preview_frames(data,sector_size)
        repaired = 0
        previous = None
        with Path(target).open("wb") as output:
            for index, (key, frame) in enumerate(frames):
                width,height = struct.unpack("<HH",frame.dimensions)
                if (width,height)!=dimensions:
                    raise ValueError(f"Frame {key[1]} has a different resolution")
                try:
                    rgb = decode_video_frame(data, frame, width, height)
                except ValueError:
                    if not recover_corrupt or previous is None:
                        raise
                    rgb = previous
                    repaired += 1
                output.write(rgb)
                previous = rgb
                if index==0 and on_first_frame:
                    on_first_frame(rgb)
        return repaired


def encode_frame(rgb,width,height,version,capacity):
    if len(rgb)!=width*height*3:
        raise ValueError("RGB data does not match the frame dimensions")
    output = ctypes.create_string_buffer(capacity)
    for scale in (2,4,6,8,10,13,16,20,25,32,40,50,63):
        length = _codec.mdec_encode(rgb,width,height,version,scale,output,capacity)
        if length>0:
            return output.raw[:length]
        if length==-1:
            raise ValueError("Unsupported dimensions or MDEC version")
    raise ValueError(f"Encoded frame exceeds its original {capacity}-byte sector allocation")


def replace_image(data,sector_size,index,rgb,width,height):
    frames = tuple(video_frames(data,sector_size).values())
    if not 0<=index<len(frames):
        raise ValueError("Frame index is outside the STR")
    frame = frames[index]
    if not bs_header(frame.metadata):
        raise ValueError("Custom STR headers are preview-only")
    if (width,height)!=struct.unpack("<HH",frame.dimensions):
        raise ValueError("Replacement image must match the STR frame dimensions")
    version, = struct.unpack_from("<H",frame.metadata,6)
    output = bytearray(data)
    write_frame(output, sector_size, frame, rgb, width, height, version)
    return output


def write_frame(output, sector_size, frame, rgb, width, height, version):
    if version not in (2, 3):
        raise ValueError("Video repack currently supports MDEC version 2 or 3")
    packet = encode_frame(rgb,width,height,version,frame.count*CHUNK)
    padded = packet.ljust(frame.count*CHUNK,b"\0")
    for chunk,at in frame.chunks.items():
        struct.pack_into("<I",output,at+12,len(packet))
        output[at+20:at+28] = packet[:8]
        output[at+32:at+2048] = padded[chunk*CHUNK:(chunk+1)*CHUNK]
        base = at-OFFSETS[sector_size]
        if sector_size==2352:
            raw = output[base:base+2352]
            fix_sector(raw)
            output[base:base+2352] = raw
        elif sector_size==2336:
            raw = bytearray(16)+output[base:base+2336]
            fix_sector(raw)
            output[base:base+2336] = raw[16:]


def repack_rgb(original, sector_size, raw_video):
    output = bytearray(original)
    frames = preview_frames(original, sector_size)
    if not frames:
        raise ValueError("The original has no standard MDEC video frames")
    with Path(raw_video).open("rb") as replacement:
        for _, frame in frames:
            if not bs_header(frame.metadata):
                raise ValueError("This STR dialect cannot be repacked from standard video")
            width, height = struct.unpack("<HH", frame.dimensions)
            version = int.from_bytes(frame.metadata[6:8], "little")
            expected = width * height * 3
            pixels = replacement.read(expected)
            if len(pixels) != expected:
                raise ValueError("The replacement video has fewer frames than the original STR")
            write_frame(output, sector_size, frame, pixels, width, height, version)
        if replacement.read(1):
            raise ValueError("The replacement video has more frames than the original STR")
    return output
