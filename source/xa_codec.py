"""PlayStation CD-XA ADPCM sound groups, independent of media executables."""
from collections import Counter

PREDICTORS = ((0, 0), (60, 0), (115, -52), (98, -55))


def parameter(group, unit, bits):
    if bits == 8:
        copies = [group[unit + bank] for bank in (0, 4, 8, 12)]
    else:
        base = unit + (4 if unit >= 4 else 0)
        copies = [group[base], group[base+4]]
    valid = [value for value in copies if value < 64 and (value & 15) <= 12]
    return Counter(valid or copies).most_common(1)[0][0]


def decode_sound_group(group, coding, history):
    """Decode a 128-byte group to interleaved signed 16-bit PCM values."""
    stereo = bool(coding & 1)
    bits = 8 if coding & 16 else 4
    channels = 2 if stereo else 1
    if len(group) != 128 or len(history) < channels:
        raise ValueError('Invalid XA sound group or channel state')
    units = []
    for unit in range(32//bits):
        control = parameter(group,unit,bits)
        shift = control & 15
        if shift > 12:
            shift = 9
        first,second = PREDICTORS[(control >> 4) & 3]
        channel = unit % channels
        previous,older = history[channel]
        decoded = []
        mask = (1 << bits)-1
        sign = 1 << (bits-1)
        byte_position = unit if bits == 8 else unit//2
        bit_position = 4*(unit%2) if bits == 4 else 0
        for row in range(28):
            packed = group[16 + row*4 + byte_position]
            value = (packed >> bit_position) & mask
            signed = (value ^ sign)-sign
            prediction = (first*previous + second*older + 32) >> 6
            value = (signed << (16-bits) >> shift) + prediction
            value = min(32767,max(-32768,value))
            older,previous = previous,value
            decoded.append(value)
        history[channel][:] = previous,older
        units.append(decoded)
    if stereo:
        return [sample for index in range(0,len(units),2)
                for pair in zip(units[index],units[index+1]) for sample in pair]
    return [sample for unit in units for sample in unit]


def encode_sound_group(samples, coding, history):
    """Encode one PCM group by selecting the predictor and shift for each unit."""
    channels = 2 if coding & 1 else 1
    bits = 8 if coding & 16 else 4
    units = 32//bits
    if len(samples)!=28*units:
        raise ValueError("Wrong PCM sample count for XA group")
    group = bytearray(128)
    bound = 1<<(bits-1)
    for unit in range(units):
        channel = unit%channels
        first = unit//channels*28*channels+channel
        pcm = samples[first:first+28*channels:channels]
        best = None
        for predictor,(pos,neg) in enumerate(PREDICTORS):
            for shift in range(13 if bits==4 else 9):
                step = 1<<(16-bits-shift)
                prev,older = history[channel]
                codes = []
                error = 0
                for sample in pcm:
                    pred = (pos*prev+neg*older+32)>>6
                    residual = (sample-pred+step//2)//step
                    code = max(-bound,min(bound-1,residual))
                    value = max(-32768,min(32767,pred+code*step))
                    error += (value-sample)**2
                    if best is not None and error>=best[0]:
                        break
                    codes.append(code&(2*bound-1))
                    older,prev = prev,value
                if len(codes)==28:
                    best = (error,(predictor<<4)|shift,codes,prev,older)
                    if error==0:
                        break
            if best is not None and best[0]==0:
                break
        _,control,codes,prev,older = best
        history[channel][:] = prev,older
        if bits==8:
            for bank in (0,4,8,12):
                group[unit+bank] = control
        else:
            base = unit+(4 if unit>=4 else 0)
            group[base] = group[base+4] = control
        for row,code in enumerate(codes):
            if bits==8:
                group[16+row*4+unit] = code
            else:
                group[16+row*4+unit//2] |= code<<(4*(unit%2))
    return group


def restore_duration(samples, channels, rate, target_frames):
    """Extend shortened XA audio with waveform-aligned overlap-add."""
    from array import array
    from math import sqrt

    frames = len(samples) // channels
    overlap = max(8, rate // 100)
    hop = overlap * 3
    window = hop + overlap
    if frames < window or target_frames <= frames:
        return samples

    output = array("h", samples[:window * channels])
    radius = overlap // 2
    limit = frames - window
    for write in range(hop, target_frames - overlap, hop):
        center = min(limit, round(write * (frames - window) / max(1, target_frames - window)))
        left, right = max(0, center - radius), min(limit, center + radius)
        best, best_score = center, -2.0
        for candidate in range(left, right + 1, 4):
            dot = energy = 0
            for i in range(0, overlap, 4):
                for channel in range(channels):
                    a = output[(write + i) * channels + channel]
                    b = samples[(candidate + i) * channels + channel]
                    dot += a * b
                    energy += b * b
            if not energy:
                continue
            score = dot / sqrt(energy)
            if score > best_score or (best_score == -2.0 and best == center):
                best, best_score = candidate, score
        for i in range(overlap):
            for channel in range(channels):
                at = (write + i) * channels + channel
                incoming = samples[(best + i) * channels + channel]
                output[at] = (output[at] * (overlap - i) + incoming * i) // overlap
        output.extend(samples[(best + overlap) * channels:(best + window) * channels])
    return output[:target_frames * channels]


def normalize_pcm_wav(source, target, channels, rate):
    """Convert little-endian integer PCM WAV to the destination XA layout."""
    from array import array
    import sys
    import wave

    with wave.open(str(source), "rb") as input_wav:
        count = input_wav.getnframes()
        in_channels = input_wav.getnchannels()
        in_rate = input_wav.getframerate()
        width = input_wav.getsampwidth()
        if in_channels not in (1, 2) or width not in (1, 2, 3, 4) or not count:
            raise ValueError("Choose a nonempty mono or stereo PCM WAV")
        raw = input_wav.readframes(count)
    if len(raw) != count * in_channels * width:
        raise ValueError("Truncated WAV samples")
    if width == 2:
        pcm = array("h", raw)
        if sys.byteorder != "little":
            pcm.byteswap()
    elif width == 1:
        pcm = array("h", ((value - 128) << 8 for value in raw))
    else:
        pcm = array("h", (int.from_bytes(raw[i:i + width], "little", signed=True)
                          >> (8 * (width - 2)) for i in range(0, len(raw), width)))
    if in_channels == 2 and channels == 1:
        pcm = array("h", ((pcm[i] + pcm[i + 1]) // 2 for i in range(0, len(pcm), 2)))
    elif in_channels == 1 and channels == 2:
        stereo = array("h", [0]) * (len(pcm) * 2)
        stereo[::2] = stereo[1::2] = pcm
        pcm = stereo
    if in_rate != rate:
        length = max(1, (count * rate + in_rate // 2) // in_rate)
        result = array("h")
        for frame in range(length):
            start, phase = divmod(frame * in_rate, rate)
            start = min(start, count - 1)
            end = min(count - 1, start + 1)
            if in_rate > rate:
                # Average source sample coverage to suppress aliasing.
                first = frame * in_rate
                last = min((frame + 1) * in_rate, count * rate)
                if last <= first:
                    result.extend(pcm[-channels:])
                    continue
                for channel in range(channels):
                    weighted = 0
                    for index in range(first // rate, (last - 1) // rate + 1):
                        weight = min(last, (index + 1) * rate) - max(first, index * rate)
                        weighted += pcm[index * channels + channel] * weight
                    result.append(weighted // (last - first))
            else:
                for channel in range(channels):
                    a, b = pcm[start * channels + channel], pcm[end * channels + channel]
                    result.append((a * (rate - phase) + b * phase) // rate)
        pcm = result
    if sys.byteorder != "little":
        pcm.byteswap()
    with wave.open(str(target), "wb") as out:
        out.setparams((channels, 2, rate, 0, "NONE", ""))
        out.writeframes(pcm.tobytes())
