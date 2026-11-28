"""Read and extract STR extents from PlayStation ISO9660 disc images."""
from dataclasses import dataclass


SYNC = b'\x00' + b'\xff'*10 + b'\x00'


@dataclass(frozen=True)
class DiscMovie:
    name: str
    sector_size: int
    lba: int
    sectors: int


def discover_movies(path):
    """Return None for a standalone stream, or a movie list for a disc."""
    length = path.stat().st_size
    with path.open('rb') as source:
        def payload(lba, size):
            source.seek(lba*size)
            data = source.read(size)
            if len(data)!=size:
                raise ValueError('Truncated disc sector')
            if size==2352:
                if data[:12]!=SYNC or data[15] not in (1,2):
                    raise ValueError('Invalid raw disc sector')
                offset = 16 if data[15]==1 else 24
            else:
                offset = 8 if size==2336 else 0
            return data[offset:offset+2048]

        for size in (2352,2336,2048):
            if length < 17*size:
                continue
            try:
                descriptor = payload(16,size)
            except ValueError:
                continue
            if descriptor[1:7]==b'CD001\x01':
                break
        else:
            return None
        total = length//size
        for lba in range(16,min(total,80)):
            descriptor = payload(lba,size)
            if descriptor[:7]==b'\x01CD001\x01':
                break
        else:
            raise ValueError('ISO9660 primary volume descriptor missing')

        def walk(lba, byte_count, prefix, parents):
            count = (byte_count+2047)//2048
            if lba in parents or len(parents)>24 or count>8192 or lba+count>total:
                raise ValueError('Invalid ISO9660 directory extent')
            directory = b''.join(payload(i,size) for i in range(lba,lba+count))[:byte_count]
            offset = 0
            while offset<len(directory):
                record_length = directory[offset]
                if not record_length:
                    offset = (offset//2048+1)*2048
                    continue
                record = directory[offset:offset+record_length]
                offset += record_length
                if len(record)<34 or len(record)<33+record[32]:
                    raise ValueError('Invalid ISO9660 directory entry')
                name = record[33:33+record[32]]
                if name in (b'\0',b'\1'):
                    continue
                name = prefix+name.decode('ascii','replace').split(';')[0]
                start = int.from_bytes(record[2:6],'little')
                amount = int.from_bytes(record[10:14],'little')
                if record[25]&2:
                    yield from walk(start,amount,name+'/',parents+(lba,))
                elif name.lower().endswith(('.str','.strv','.mbg','.spb','.mov','.iki','.ik2','.ixa','.xa','.xas')) and not record[25]&0x80:
                    sectors = (amount+2047)//2048
                    if sectors and start+sectors<=total:
                        yield DiscMovie(name,size,start,sectors)

        root = descriptor[156:190]
        return tuple(walk(int.from_bytes(root[2:6],'little'),
                          int.from_bytes(root[10:14],'little'),'',()))


def extract_movie(path, movie, target):
    remaining = movie.sectors*movie.sector_size
    with path.open('rb') as source, target.open('xb') as output:
        source.seek(movie.lba*movie.sector_size)
        while remaining:
            chunk = source.read(min(remaining,1024*1024))
            if not chunk:
                raise ValueError('Truncated STR extent')
            output.write(chunk)
            remaining -= len(chunk)
