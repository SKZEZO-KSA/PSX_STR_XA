"""Index and extract interleaved PlayStation CD-XA audio tracks."""
from dataclasses import dataclass
from mmap import ACCESS_READ, mmap

from str_variants import cdxa_range

SYNC = b"\x00" + b"\xff" * 10 + b"\x00"


@dataclass(frozen=True)
class XATrack:
    file_number: int
    channel: int
    coding: int
    sector_size: int
    stream_offset: int
    indices: tuple
    clip_number: int = 1

    @property
    def key(self):
        return self.file_number, self.channel, self.coding

    @property
    def name(self):
        return f"XA {self.file_number:02X}-{self.channel:02X} / {self.clip_number:02d} [{self.coding:02X}]"


def xa_key(header):
    file_number, channel, mode, coding = header
    if channel < 32 and mode & 0x24 == 0x24:
        return file_number, channel, coding & 0x55
    return None


def discover_xa(path):
    if not path.stat().st_size:
        raise ValueError("Empty XA bank")
    with path.open("rb") as source, mmap(source.fileno(), 0, access=ACCESS_READ) as data:
        begin, end = cdxa_range(data)
        size = end - begin
        if size % 2352 == 0 and data[begin:begin + 12] == SYNC:
            sector, sub = 2352, 16
        elif size % 2336 == 0:
            sector, sub = 2336, 0
        else:
            raise ValueError("XA requires 2352-byte or 2336-byte sectors")
        tracks = {}
        last_coding = {}
        for index, at in enumerate(range(begin + sub, end, sector)):
            header = data[at:at + 4]
            if data[at + 4:at + 8] != header:
                continue
            key = xa_key(header)
            if key is None:
                continue
            clips = tracks.setdefault(key, [])
            previous = last_coding.get(key[:2])
            last_coding[key[:2]] = key
            # Split at XA EOR/EOF, changes in coding and long inactive gaps.
            if not clips or clips[-1][1] or previous != key or index - clips[-1][0][-1] > 128:
                clips.append(([], False))
            indices, _ = clips[-1]
            indices.append(index)
            clips[-1] = (indices, bool(header[2] & 0x81))
        if not tracks:
            raise ValueError("No valid XA audio tracks found")
        result = [XATrack(*key, sector, begin, tuple(indices), number)
                  for key, clips in tracks.items()
                  for number, (indices, _) in enumerate(clips, 1)]
        return tuple(sorted(result, key=lambda clip: clip.indices[0]))


def extract_xa(path, track, target):
    with path.open("rb") as bank, target.open("xb") as output:
        try:
            for index in track.indices:
                bank.seek(track.stream_offset + index * track.sector_size)
                sector = bank.read(track.sector_size)
                if len(sector) != track.sector_size:
                    raise ValueError("Truncated XA bank")
                output.write(sector)
        except Exception:
            output.close()
            target.unlink()
            raise
