"""Documented PS1 movie sector dialects; original data is only read here."""
from dataclasses import dataclass, field
import struct

OFFSETS = {2048: 0, 2336: 8, 2352: 24}
SONY_TYPES = {0x8001, 0, 1}


def cdxa_range(data):
    if data[:4]!=b"RIFF" or data[8:12]!=b"CDXA":
        return 0,len(data)
    sync=b"\0"+b"\xff"*10+b"\0"
    offset=12
    while offset+8<=len(data):
        kind,length=struct.unpack_from("<4sI",data,offset)
        begin,end=offset+8,offset+8+length
        if end>len(data):
            break
        if kind==b"data" and length and length%2352==0 and data[begin:begin+12]==sync:
            return begin,end
        offset=end+(length&1)
    # Some legacy rips have a 44-byte CDXA envelope with zeroed chunk fields.
    if (len(data)-44)%2352==0 and data[44:56]==sync:
        return 44,len(data)
    raise ValueError("Invalid RIFF CDXA sector data")


def iki_table(packet,width,height):
    if (len(packet)<12 or packet[2:4]!=b"\0\x38"
            or struct.unpack_from("<HH",packet,4)!=(width,height)):
        return None
    size,=struct.unpack_from("<H",packet,8)
    end=10+size
    count=((width+15)//16)*((height+15)//16)*6
    if size<2 or size%2 or end>len(packet):
        raise ValueError("Invalid IKI compressed header size")
    cursor=10
    table=bytearray()
    while len(table)<count*2:
        if cursor>=end:
            raise ValueError("Truncated IKI quantizer table")
        flags=packet[cursor]
        cursor+=1
        for bit in range(8):
            if len(table)==count*2:
                break
            used=2 if flags&(1<<bit) else 1
            if cursor+used>end:
                raise ValueError("Truncated IKI token")
            if used==1:
                table.append(packet[cursor])
                cursor+=1
                continue
            length,distance=packet[cursor]+3,packet[cursor+1]
            cursor+=2
            if distance&128:
                if cursor>=end:
                    raise ValueError("Truncated IKI back-reference")
                distance=((distance&127)<<8)|packet[cursor]
                cursor+=1
            distance+=1
            if distance>len(table) or len(table)+length>count*2:
                raise ValueError("Invalid IKI back-reference")
            for _ in range(length):
                table.append(table[-distance])
    return end,tuple((hi<<8)|lo for hi,lo in zip(table[:count],table[count:]))


def bs_header(value):
    return (len(value)>=8 and value[2:4]==b"\0\x38"
            and 1<=int.from_bytes(value[4:6],"little")<=63
            and int.from_bytes(value[6:8],"little") in (1,2,3))


def sony_header(payload):
    if len(payload)<32 or payload[:2]!=b"\x60\x01":
        return False
    kind,part,count,_,length,width,height = struct.unpack_from("<HHHIIHH",payload,2)
    if kind not in SONY_TYPES or not (part<count<=128 and 8<=length<=count*2016):
        return False
    if not (16<=width<=1024 and 16<=height<=1024):
        return False
    if kind==0x8001:
        return True
    return bs_header(payload[20:28]) or payload[20:28]==bytes(8)


@dataclass
class VariantFrame:
    kind: str
    number: int
    count: int
    width: int
    height: int
    length: int
    parts: dict = field(default_factory=dict)


def special_header(payload,sector_size):
    if len(payload)<32:
        return None
    if payload[:4]==b"SMJ\x01":
        part,last,number=struct.unpack_from("<BBH",payload,4)
        if 2<=part<=last<=31:
            return "FF8 SMJ",number,part-2,last-1,320,224,0,8,2048
    if payload[:4]==b"\x60\x01\x04\0" and sector_size!=2048:
        part,count,number,words,w,h=struct.unpack_from("<HHIIHH",payload,4)
        if len(payload)>=2324 and 2<=part<count==10 and 8<=words*4<=8*2292 and 16<=w<=1024 and 16<=h<=1024:
            return "FF9 STR/MBG",number,9-part,8,w,h,words*4,32,2324
    if payload[0]==1 and payload[12:16]==bytes(4):
        part=payload[1]
        count,tag,number,w,h=struct.unpack_from("<HHHHH",payload,2)
        if tag in (1,3) and part<count<=32 and (w,h) in ((304,224),(320,176),(128,96)):
            return "Ace Combat 3 SPB",number,part,count,w,h,0,32,2048
    return None


def variant_kind(payload,sector_size):
    header = special_header(payload,sector_size)
    if header:
        return header[0]
    if judge_layout(payload):
        return "Judge Dredd IXA"
    return {
        b"\xaa\xbb\xcc\xdd":"EA/Crusader chunk stream",
        b"VLC0":"EA VLC0 chunk stream",
        b"VMNK":"Policenauts VMNK",
        b"\x01XSP":"Sentient XSP",
        b"\x74\x55\x89\x08":"Best Sports",
    }.get(payload[:4])


def judge_layout(payload):
    if payload[:4]!=bytes(4):
        return None
    if bs_header(payload[4:12]):
        return 10,240,0
    if payload[4:8]==b"\x28\0\0\0" and bs_header(payload[44:52]):
        return 9,352,40
    return None


def read_special(data,sector_size):
    """Assemble video packets in physical presentation order, without SPU audio."""
    offset=OFFSETS[sector_size]
    frames={}
    judge=None
    judge_number=-1
    for base in range(0,len(data),sector_size):
        at=base+offset
        payload=data[at:at+(2048 if sector_size==2048 else 2324)]
        if sector_size!=2048 and data[at-6]&4:
            continue
        header=special_header(payload,sector_size)
        layout=judge_layout(payload)
        if layout:
            judge=layout
            judge_number+=1
        if not header and judge:
            part=int.from_bytes(payload[:4],"little")
            count,height,prefix=judge
            if (part or layout) and part<count:
                header=("Judge Dredd IXA",judge_number,part,count,320,height,0,
                        4+(prefix if not part else 0),2048)
        if not header:
            continue
        kind,number,part,count,w,h,length,start,end=header
        channel=tuple(data[at-8:at-6]) if sector_size!=2048 else ()
        key=(kind,channel,number)
        frame=frames.setdefault(key,VariantFrame(kind,number,count,w,h,length))
        if (frame.count,frame.width,frame.height,frame.length)!=(count,w,h,length) or part in frame.parts:
            raise ValueError(f"{kind}: inconsistent frame {number}")
        frame.parts[part]=(base//sector_size,at+start,at+end)
    if not frames:
        return ()
    if len({key[:2] for key in frames})!=1:
        raise ValueError("Multiple proprietary STR video streams require channel selection")
    ordered=tuple(sorted(frames.values(),key=lambda f:min(v[0] for v in f.parts.values())))
    for frame in ordered:
        if len(frame.parts)!=frame.count:
            raise ValueError(f"{frame.kind}: incomplete frame {frame.number}")
        _,start,_=frame.parts[0]
        if not bs_header(data[start:start+8]):
            raise ValueError(f"{frame.kind}: unsupported bitstream in frame {frame.number}")
    return ordered


def special_packet(data,frame):
    payload=b"".join(data[start:end] for _,start,end in
                     (frame.parts[i] for i in range(frame.count)))
    return payload[:frame.length] if frame.length else payload
