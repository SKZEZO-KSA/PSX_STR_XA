"""Read and rebuild ZIP and Quake PACK archives containing PlayStation movies."""
from dataclasses import dataclass
from pathlib import Path
import shutil
import struct
import zipfile

MOVIE_SUFFIXES = {".str", ".strv", ".mbg", ".spb", ".mov", ".iki", ".ik2", ".ixa", ".xa", ".xas"}
BLOCK = 1024 * 1024


@dataclass(frozen=True)
class ArchiveMovie:
    name: str
    index: int
    kind: str


def pack_entries(source):
    header = source.read(12)
    if len(header) != 12 or header[:4] != b"PACK":
        raise ValueError("The PAK does not have a Quake PACK directory")
    offset, length = struct.unpack_from("<II", header, 4)
    size = source.seek(0, 2)
    if offset < 12 or length % 64 or length > 64 * 65536 or offset + length > size:
        raise ValueError("Invalid PACK directory")
    source.seek(offset)
    entries = []
    for _ in range(length // 64):
        name, start, count = struct.unpack("<56sII", source.read(64))
        if start < 12 or start + count > size:
            raise ValueError("Invalid PACK entry extent")
        entries.append((name, start, count))
    return entries


def discover_archive(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            return tuple(ArchiveMovie(info.filename, index, "zip")
                         for index, info in enumerate(archive.infolist())
                         if not info.is_dir() and Path(info.filename).suffix.casefold() in MOVIE_SUFFIXES)
    with path.open("rb") as source:
        return tuple(ArchiveMovie(name.split(b"\x00", 1)[0].decode("cp437"), index, "pack")
                     for index, (name, _, _) in enumerate(pack_entries(source))
                     if Path(name.split(b"\x00", 1)[0].decode("cp437")).suffix.casefold() in MOVIE_SUFFIXES)


def copy_exact(source, target, length):
    while length:
        chunk = source.read(min(length, BLOCK))
        if not chunk:
            raise ValueError("Truncated archive entry")
        target.write(chunk)
        length -= len(chunk)


def extract_archive_movie(path, movie, target):
    with target.open("xb") as output:
        try:
            if movie.kind == "zip":
                with zipfile.ZipFile(path) as archive, archive.open(archive.infolist()[movie.index]) as source:
                    shutil.copyfileobj(source, output, BLOCK)
            else:
                with path.open("rb") as source:
                    _, start, count = pack_entries(source)[movie.index]
                    source.seek(start)
                    copy_exact(source, output, count)
        except Exception:
            output.close()
            target.unlink()
            raise


def rebuild_archive(path, movie, replacement, target):
    with target.open("xb") as output:
        try:
            if movie.kind == "zip":
                rebuild_zip(path, movie.index, replacement, output)
            else:
                rebuild_pack(path, movie.index, replacement, output)
        except Exception:
            output.close()
            target.unlink()
            raise


def rebuild_zip(path, selected, replacement, output):
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(output, "w", allowZip64=True) as target:
        target.comment = source.comment
        for index, entry in enumerate(source.infolist()):
            selected_entry = index == selected
            with (replacement.open("rb") if selected_entry else source.open(entry)) as stream:
                size = replacement.stat().st_size if selected_entry else entry.file_size
                with target.open(entry, "w", force_zip64=size >= zipfile.ZIP64_LIMIT) as written:
                    shutil.copyfileobj(stream, written, BLOCK)


def rebuild_pack(path, selected, replacement, output):
    with path.open("rb") as source:
        entries = pack_entries(source)
        output.write(bytes(12))
        directory = bytearray()
        for index, (name, offset, length) in enumerate(entries):
            start = output.tell()
            if index == selected:
                length = replacement.stat().st_size
                with replacement.open("rb") as stream:
                    copy_exact(stream, output, length)
            else:
                source.seek(offset)
                copy_exact(source, output, length)
            directory.extend(struct.pack("<56sII", name, start, length))
        start = output.tell()
        output.write(directory)
        output.seek(0)
        output.write(struct.pack("<4sII", b"PACK", start, len(directory)))
