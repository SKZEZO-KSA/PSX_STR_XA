"""Capacity-checked video replacement in standard Sony MDEC STR sectors."""
from dataclasses import dataclass
import struct
from str_variants import bs_header, sony_header

MAGIC = b'\x60\x01\x01\x80'
CHUNK = 2016
OFFSETS = {2048: 0, 2336: 8, 2352: 24}


def frame_timeline(frame_sectors, frame_count, fps, cd_speed, irregular):
    """Return frame presentation times followed by the playback end time."""
    if irregular and frame_sectors and len(frame_sectors)==frame_count:
        start = frame_sectors[0]
        seconds = tuple((sector-start)/(75*cd_speed) for sector in frame_sectors)
        if all(left < right for left,right in zip(seconds, seconds[1:])):
            return (*seconds, seconds[-1]+1/fps)
    return tuple(i/fps for i in range(frame_count+1))


@dataclass
class VideoFrame:
    chunks: dict
    size: int
    count: int
    dimensions: bytes
    metadata: bytes


def preview_frames(data,sector_size):
    """Walk frame boundaries in sector order, including reused frame numbers."""
    offset=OFFSETS[sector_size]
    current={}
    finished=[]
    for base in range(0,len(data),sector_size):
        at=base+offset
        header=data[at:at+32]
        if not sony_header(header):
            continue
        part,count,number,size=struct.unpack_from("<HHII",header,4)
        dimensions=header[16:20]
        metadata=header[20:28]
        channel=tuple(data[at-8:at-6]) if offset else ()
        if channel and metadata[2:4]==b"\0\x38" and metadata[4:]==dimensions:
            channel=channel[:1]
        key=(channel,number)
        if part==0:
            if key in current:
                raise ValueError(f"Incomplete frame {number} before a new frame")
            current[key]=VideoFrame({},size,count,dimensions,metadata)
        frame=current.get(key)
        if frame is None:
            continue
        if frame.count!=count or part in frame.chunks:
            raise ValueError(f"Invalid sector sequence in frame {number}")
        frame.chunks[part]=at
        if len(frame.chunks)==count:
            finished.append((key,frame))
            del current[key]
    return sorted(finished,key=lambda item:item[1].chunks[0])


def video_frames(data, sector_size):
    offset = OFFSETS[sector_size]
    frames = {}
    for base in range(0,len(data),sector_size):
        at = base+offset
        if not sony_header(data[at:at+32]):
            continue
        if sector_size != 2048:
            sub = data[at-8:at-4]
            if sub != data[at-4:at] or sub[2]&4 or (sector_size==2352 and data[base+15]!=2):
                raise ValueError(f'Unsupported video subheader at sector {base//sector_size}')
        else:
            sub = b'\0\0'
        chunk,count,number,size = struct.unpack_from('<HHII',data,at+4)
        if not 0<=chunk<count or not 0<size<=count*CHUNK:
            raise ValueError(f'Invalid frame {number}')
        key = (*sub[:2],number)
        dimensions = data[at+16:at+20]
        metadata = data[at+20:at+28]
        frame = frames.setdefault(key,VideoFrame({},size,count,dimensions,metadata))
        if (frame.size,frame.count,frame.dimensions,frame.metadata)!=(size,count,dimensions,metadata) or chunk in frame.chunks:
            raise ValueError(f'Inconsistent or duplicate chunk in frame {number}')
        frame.chunks[chunk] = at
    if not frames or any(len(frame.chunks)!=frame.count for frame in frames.values()):
        raise ValueError('Missing or incomplete MDEC frames')
    return frames


def repack_bytes(original, donor, original_size, donor_size, update_checksum):
    source = video_frames(original,original_size)
    edits = video_frames(donor,donor_size)
    if len(source)!=len(edits):
        raise ValueError(f'Frame count differs: source {len(source)}, donor {len(edits)}')
    if source.keys()==edits.keys():
        pairs = [(key,frame,edits[key]) for key,frame in source.items()]
    else:
        # Encoders may start numbering at zero or use a different channel.
        if len({key[:2] for key in source})!=1 or len({key[:2] for key in edits})!=1:
            raise ValueError('Frame identifiers must match for multiplexed video')
        pairs = [(a,source[a],edits[b]) for a,b in zip(source,edits)]
        if len({a[2]-b[2] for a,b in zip(source,edits)}) != 1:
            raise ValueError('Donor frame numbering has gaps or a different order')
    out = bytearray(original)
    offset = OFFSETS[original_size]
    for key,target,edit in pairs:
        if not bs_header(target.metadata) or not bs_header(edit.metadata):
            if original==donor:
                continue
            raise ValueError("Custom STR headers are preview-only")
        if target.dimensions!=edit.dimensions or target.metadata[6:]!=edit.metadata[6:]:
            raise ValueError(f'Frame {key[2]} has a different resolution or MDEC bitstream version')
        if edit.size>target.count*CHUNK:
            raise ValueError(f'Frame {key[2]} needs {edit.size} bytes, capacity is {target.count*CHUNK}')
        payload = b''.join(donor[edit.chunks[i]+32:edit.chunks[i]+2048]
                           for i in range(edit.count))[:edit.size]
        previous = b''.join(original[target.chunks[i]+32:target.chunks[i]+2048]
                            for i in range(target.count))[:target.size]
        if edit.size==target.size and edit.metadata==target.metadata and payload==previous:
            continue
        payload = payload.ljust(target.count*CHUNK,b'\0')
        for index,at in target.chunks.items():
            struct.pack_into('<I',out,at+12,edit.size)
            out[at+20:at+28] = edit.metadata
            out[at+32:at+2048] = payload[index*CHUNK:(index+1)*CHUNK]
            base = at-offset
            if original_size==2352:
                raw = out[base:base+2352]
                update_checksum(raw)
                out[base:base+2352] = raw
            elif original_size==2336:
                raw = bytearray(16)+out[base:base+2336]
                update_checksum(raw)
                out[base:base+2336] = raw[16:]
    return out


def edc_table():
    for i in range(256):
        value = i
        for _ in range(8):
            value = (value >> 1) ^ (0xD8018001 if value & 1 else 0)
        yield value


EDC = tuple(edc_table())
FORWARD = tuple(((i << 1) ^ (0x11D if i & 128 else 0)) for i in range(256))
BACKWARD = {i ^ value: i for i, value in enumerate(FORWARD)}


def parity(source, major_count, minor_count, major_mult, minor_inc):
    result = bytearray(major_count * 2)
    for major in range(major_count):
        index = (major >> 1) * major_mult + (major & 1)
        a = b = 0
        for _ in range(minor_count):
            value = source[index]
            index = (index + minor_inc) % (major_count * minor_count)
            a = FORWARD[a ^ value]
            b ^= value
        a = BACKWARD[FORWARD[a] ^ b]
        result[major] = a
        result[major + major_count] = a ^ b
    return result


def fix_sector(sector):
    checksum = 0
    form2 = bool(sector[18]&0x20)
    end = 2348 if form2 else 2072
    for value in sector[16:end]:
        checksum = (checksum >> 8) ^ EDC[(checksum ^ value) & 255]
    struct.pack_into("<I",sector,end,checksum)
    if form2:
        return
    source = b"\0" * 4 + sector[16:2076]
    sector[2076:2248] = parity(source, 86, 24, 2, 86)
    sector[2248:2352] = parity(source + sector[2076:2248], 52, 43, 86, 88)


