"""Native GIF89a writer and reader for the Studio RGB332 profile."""
import struct


def palette():
    return bytes(value for i in range(256)
                 for value in ((i >> 5) * 255 // 7, ((i >> 2) & 7) * 255 // 7, (i & 3) * 85))


def write_gif(target, source, width, height, count, fps):
    with target.open("xb") as out, source.open("rb") as rgb:
        try:
            out.write(struct.pack("<6sHHBBB", b"GIF89a", width, height, 0xF7, 0, 0) + palette())
            out.write(b"!\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00")
            frame_size = width * height * 3
            for index in range(count):
                pixels = rgb.read(frame_size)
                if len(pixels) != frame_size:
                    raise ValueError("Incomplete RGB frame")
                delay = max(1, round((index + 1) * 100 / fps) - round(index * 100 / fps))
                out.write(struct.pack("<BBBBHBB", 33, 249, 4, 4, delay, 0, 0))
                out.write(struct.pack("<BHHHHBB", 44, 0, 0, width, height, 0, 8))
                codes = bytearray()
                accumulator = bits = 0
                def emit(code):
                    nonlocal accumulator, bits
                    accumulator |= code << bits
                    bits += 9
                    while bits >= 8:
                        codes.append(accumulator & 255)
                        accumulator >>= 8
                        bits -= 8
                for start in range(0, frame_size, 600):
                    emit(256)
                    for pos in range(start, min(start + 600, frame_size), 3):
                        r, g, b = pixels[pos:pos + 3]
                        emit((r & 224) | ((g >> 3) & 28) | (b >> 6))
                emit(257)
                if bits:
                    codes.append(accumulator)
                for pos in range(0, len(codes), 255):
                    block = codes[pos:pos + 255]
                    out.write(bytes([len(block)]) + block)
                out.write(b"\0")
            out.write(b";")
        except Exception:
            out.close()
            target.unlink()
            raise


def read_gif_rgb(source, target, width, height, count):
    with source.open("rb") as gif, target.open("xb") as rgb:
        def take(size):
            data = gif.read(size)
            if len(data) != size:
                raise ValueError("Truncated GIF")
            return data

        def blocks():
            while size := take(1)[0]:
                yield take(size)

        header = take(13)
        if header[:6] != b"GIF89a" or struct.unpack_from("<HH", header, 6) != (width, height):
            raise ValueError("GIF dimensions must match the original STR")
        if header[10] != 0xF7 or take(768) != palette():
            raise ValueError("Import requires the Studio RGB332 GIF profile")
        colors = palette()
        frames = 0
        while (tag := take(1)) != b";":
            if tag == b"!":
                take(1)
                for _ in blocks():
                    pass
                continue
            if tag != b"," or take(9) != struct.pack("<HHHHB", 0, 0, width, height, 0) or take(1) != b"\x08":
                raise ValueError("Unsupported GIF frame layout")
            if frames >= count:
                raise ValueError("GIF has more frames than the original STR")
            pixels = bytearray()
            accumulator = bits = literals = 0
            ended = False
            for block in blocks():
                for byte in block:
                    if ended:
                        continue
                    accumulator |= byte << bits
                    bits += 8
                    if bits < 9:
                        continue
                    code = accumulator & 511
                    accumulator >>= 9
                    bits -= 9
                    if code == 256:
                        literals = 0
                    elif code == 257:
                        ended = True
                    elif code < 256 and literals < 200 and len(pixels) < width * height * 3:
                        pixels.extend(colors[code * 3:code * 3 + 3])
                        literals += 1
                    else:
                        raise ValueError("Unsupported GIF compression profile")
            if not ended or len(pixels) != width * height * 3:
                raise ValueError("Incomplete GIF frame")
            rgb.write(pixels)
            frames += 1
        if frames != count:
            raise ValueError("GIF frame count differs from the original STR")
