"""Native STR authoring from numbered PNG frames and optional PCM WAV."""
from fractions import Fraction
from pathlib import Path
import re
import struct
import wave

from PIL import Image

from mdec_codec import encode_frame
from str_repack import CHUNK, fix_sector
from xa_codec import encode_sound_group


def png_frames(folder):
    def natural(path):
        return tuple(int(piece) if piece.isdecimal() else piece
                     for piece in re.split(r"(\d+)",path.name.casefold()))
    return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower()==".png"),
                  key=natural)


def raw_sector(lba,payload,submode,coding=0,eof=False):
    minute,remainder = divmod(lba+150,4500)
    second,frame = divmod(remainder,75)
    if minute>99:
        raise ValueError("STR sector address exceeds CD limits")
    def bcd(n):
        return (n//10)*16+n%10
    header=bytes((bcd(minute),bcd(second),bcd(frame),2))
    sub=bytes((1,1 if submode&4 else 0,submode|(0x80 if eof else 0),coding))
    sector=bytearray(b"\0"+b"\xff"*10+b"\0"+header+sub*2+payload)
    sector.extend(bytes(2352-len(sector)))
    fix_sector(sector)
    return sector


class XAAudio:
    def __init__(self, wav, bits, speed):
        channels,rate = wav.getnchannels(),wav.getframerate()
        if wav.getsampwidth()!=2 or channels not in (1,2) or rate not in (18900,37800):
            raise ValueError("WAV must be PCM 16-bit, mono or stereo, 18.9 or 37.8 kHz")
        self.wav = wav
        self.channels = channels
        self.coding = (channels==2) | ((rate==18900)<<2) | ((bits==8)<<4)
        self.values = 28*(32//bits)
        self.interval = self.values*18//channels*75*speed//rate
        self.history = [[0,0] for _ in range(channels)]

    def sector(self, groups=18):
        data = bytearray()
        for _ in range(groups):
            pcm = self.wav.readframes(self.values//self.channels)
            samples = struct.unpack(f"<{self.values}h",pcm.ljust(2*self.values,b"\0"))
            data.extend(encode_sound_group(samples,self.coding,self.history))
        return bytes(data)


def create_str(folder,destination,fps,version=2,sector_size=2352,wav_path=None,bits=4,speed=2):
    paths = png_frames(Path(folder))
    fps = Fraction(str(fps))
    if not paths or not 1<=fps<=30 or speed not in (1,2) or version not in (2,3):
        raise ValueError("Select PNG frames, 1–30 FPS, MDEC v2/v3 and CD speed 1x or 2x")
    if sector_size not in (2048,2336,2352) or bits not in (4,8):
        raise ValueError("Unsupported sector size or XA depth")
    if wav_path and sector_size==2048:
        raise ValueError("2048-byte STR supports video only")
    with Image.open(paths[0]) as first:
        width,height = first.size
    if not (16<=width<=640 and 16<=height<=512) or width%16 or height%16:
        raise ValueError("PNG dimensions must be multiples of 16 within 640×512")
    wav = wave.open(str(wav_path),"rb") if wav_path else None
    destination = Path(destination)
    try:
        audio = XAAudio(wav,bits,speed) if wav else None
        created = False
        try:
            with destination.open("xb") as out:
                created = True
                for i,path in enumerate(paths):
                    start,end = (int(Fraction(j*75*speed,1)/fps) for j in (i,i+1))
                    slots = range(start,end)
                    video_slots = [lba for lba in slots if not audio or lba%audio.interval!=audio.interval-1]
                    if not video_slots:
                        raise ValueError("The selected FPS and CD speed leave no video sectors")
                    with Image.open(path) as image:
                        if image.size!=(width,height):
                            raise ValueError(f"Dimensions differ in {path.name}")
                        rgb = image.convert("RGB").tobytes()
                    packet = encode_frame(rgb,width,height,version,len(video_slots)*CHUNK)
                    payload = packet.ljust(len(video_slots)*CHUNK,b"\0")
                    part = 0
                    for lba in slots:
                        last = i+1==len(paths) and lba+1==end
                        if audio and lba%audio.interval==audio.interval-1:
                            physical=raw_sector(lba,audio.sector(),0x64,audio.coding,last)
                        else:
                            header=struct.pack("<IHHIIHH",0x80010160,part,len(video_slots),
                                               i+1,len(packet),width,height)+packet[:8]+bytes(4)
                            frame=header+payload[part*CHUNK:(part+1)*CHUNK]
                            part+=1
                            physical=frame if sector_size==2048 else raw_sector(lba,frame,0x48,eof=last)
                        out.write(physical[16:] if sector_size==2336 else physical)
        except Exception:
            if created:
                destination.unlink(missing_ok=True)
            raise
    finally:
        if wav:
            wav.close()
