from __future__ import annotations

import argparse
from bisect import bisect_right
from fractions import Fraction
from xa_codec import decode_sound_group, normalize_pcm_wav, restore_duration
from mdec_codec import decode_str, preview_first_frame, repack_rgb, replace_image
from avi_writer import read_avi_rgb, write_avi
from gif_codec import read_gif_rgb, write_gif
from mov_codec import read_mov_rgb, write_mov
from mp4_codec import read_mp4_rgb, write_mp4
from str_create import XAAudio, create_str
from str_repack import preview_frames, OFFSETS
from str_variants import bs_header, sony_header, variant_kind, read_special, cdxa_range
from disc_movies import discover_movies, extract_movie
from xa_bank import XATrack, discover_xa, extract_xa
from archive_movies import ArchiveMovie, discover_archive, extract_archive_movie, rebuild_archive
from str_repack import repack_bytes, fix_sector, frame_timeline as sector_timeline
import hashlib
import array
import json
import urllib.request
import urllib.error
import zipfile
import mmap
import os
import queue
import shutil
import struct
import sys
import tempfile
import threading
import time
import wave
import winsound
import tkinter as tk
from collections import Counter, deque
from tkinterdnd2 import DND_FILES, TkinterDnD
from dataclasses import dataclass, replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    from PIL import Image, ImageTk
except ImportError:
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror(
        "Pillow غير مثبت",
        "ثبت Pillow أولاً:\n\npip install pillow",
    )
    raise SystemExit(1)


APP_NAME = "PSX STR XA"
SYNC = b"\x00" + (b"\xFF" * 10) + b"\x00"
VIDEO_MAGIC = b"\x60\x01\x01\x80"
SECTOR_SIZES = (2048, 2336, 2352)
STANDARD_FPS = (5.0, 6.0, 7.5, 8.0, 10.0, 12.0, 12.5, 15.0, 20.0, 24000 / 1001, 24.0, 25.0, 30000 / 1001, 30.0, 50.0, 60000 / 1001, 60.0)
XA_CODING_VALUES = (0x00, 0x01, 0x04, 0x05, 0x10, 0x11, 0x14, 0x15)
XA_POS_FILTER = (0, 60, 115, 98)
XA_NEG_FILTER = (0, 0, -52, -55)

DEVELOPER_NAME = "SKZEZO"


TRANSLATIONS = {
    "ar": {
        "audio_only": "هذا الملف يحتوي على صوت فقط. اختر المسار من إعدادات الصوت في قائمة المزيد.",
        "app_title": "PSX STR XA",
        "open_str": "STR فتح",
        "play": "تشغيل",
        "pause": "إيقاف مؤقت",
        "stop": "إيقاف",
        "save_frame": "PNG حفظ الإطار",
        "save_audio": "WAV حفظ الصوت",
        "mute": "كتم الصوت",
        "unmute": "تشغيل الصوت",
        "audio_available": "متوفر",
        "audio_unavailable": "غير موجود",
        "audio_player_missing": "تعذّر تشغيل الصوت.",
        "saved_audio": "تم حفظ الصوت: {filename}",
        "no_audio_title": "لا يوجد صوت",
        "no_audio_body": "لم يتم العثور على مسار XA صوتي داخل الملف.",
        "language": "اللغة:",
        "xa_mode": "XA وضع",
        "xa_auto": "تلقائي",
        "xa_apply": "تطبيق",
        "xa_dialog_title": "XA اختيار صيغة صوت",
        "xa_detected": "مكتشف",
        "xa_header": "من الترويسة",
        "xa_inferred": "تقدير تلقائي",
        "no_file": "لم يتم فتح ملف.",
        "open_hint": "لبدء العرض STR افتح ملف.",
        "decoding": "جارٍ فك الإطارات...",
        "fps": "FPS تلقائي:",
        "zoom": "التكبير:",
        "fit": "ملاءمة",


        "open_dialog": "فتح ملف PlayStation STR",
        "all_files": "كل الملفات",


        "analyzing": "جارٍ تجهيز المعاينة…",
        "ready_display": "جاهز للعرض.",
        "prepare_failed": "فشل تجهيز الملف.",
        "preview_error_title": "خطأ في العرض",
        "playing": "تشغيل...",
        "paused": "إيقاف مؤقت.",
        "stopped": "متوقف.",
        "finished": "انتهى الفيديو.",
        "frame_counter": "إطار {current:,} / {total:,}",
        "no_frame_title": "لا يوجد إطار",
        "no_frame_body": "أولاً STR افتح ملف.",
        "save_frame_title": "حفظ الإطار",
        "saved_frame": "تم حفظ الإطار: {filename}",
        "info_line": "{width}×{height}  |  {frames:,} إطار  |  {fps:g} FPS تلقائي  |  MDEC v{version}  |  قطاعات {sector_size} بايت  |  {speed}x  |  التداخل: {interleave}  |  XA: {xa_format}  |  الثقة: {confidence}%  |  الصوت: {audio}",
        "not_detected": "غير محدد",
    },
    "en": {
        "app_title": "PSX STR XA",
        "open_str": "Open STR",
        "play": "Play",
        "pause": "Pause",
        "stop": "Stop",
        "save_frame": "Save Frame PNG",
        "save_audio": "Save Audio WAV",
        "mute": "Mute",
        "unmute": "Unmute",
        "audio_available": "Available",
        "audio_unavailable": "Not found",
        "audio_player_missing": "Audio playback could not start.",
        "saved_audio": "Audio saved: {filename}",
        "no_audio_title": "No Audio",
        "no_audio_body": "No XA audio stream was found in this file.",
        "language": "Language:",
        "xa_mode": "XA Mode",
        "xa_auto": "Auto",
        "xa_apply": "Apply",
        "xa_dialog_title": "Select XA Audio Format",
        "xa_detected": "Detected",
        "xa_header": "From header",
        "xa_inferred": "Auto estimate",
        "no_file": "No file opened.",
        "open_hint": "Open a STR file to start previewing.",
        "decoding": "Decoding frames...",
        "fps": "Auto FPS:",
        "zoom": "Zoom:",
        "fit": "Fit",


        "open_dialog": "Open PlayStation STR File",
        "all_files": "All files",


        "analyzing": "Analyzing the STR file and preparing video preview...",
        "ready_display": "Ready to preview.",
        "prepare_failed": "Failed to prepare the file.",
        "preview_error_title": "Preview Error",
        "playing": "Playing...",
        "paused": "Paused.",
        "stopped": "Stopped.",
        "finished": "Video finished.",
        "frame_counter": "Frame {current:,} / {total:,}",
        "no_frame_title": "No Frame",
        "no_frame_body": "Open a STR file first.",
        "save_frame_title": "Save Frame",
        "saved_frame": "Frame saved: {filename}",
        "info_line": "{width}×{height}  |  {frames:,} frames  |  Auto {fps:g} FPS  |  MDEC v{version}  |  {sector_size}-byte sectors  |  {speed}x  |  Interleave: {interleave}  |  XA: {xa_format}  |  Confidence: {confidence}%  |  Audio: {audio}",
        "not_detected": "Not detected",
    },
}


for _lang, _items in {
    "en": {
        "app_subtitle": "Preview, inspect, export and encode PlayStation STR media",
        "preview_section": "Preview",
        "playback_section": "Playback controls",
        "details_section": "Stream details",
        "current_file": "Current file",
        "language_short": "Language",
    },
    "ar": {
        "app_subtitle": "استعراض وفحص وتصدير وترميز ملفات PlayStation STR",
        "preview_section": "المعاينة",
        "playback_section": "أدوات التشغيل",
        "details_section": "تفاصيل الملف",
        "current_file": "الملف الحالي",
        "language_short": "اللغة",
    },
}.items():
    TRANSLATIONS[_lang].update(_items)

ERROR_TRANSLATIONS = {
    "unsupported_sector_size": {
        "ar": "حجم قطاع غير مدعوم: {sector_size}",
        "en": "Unsupported sector size: {sector_size}",
    },
    "invalid_file_size": {
        "ar": "حجم الملف لا يتوافق مع قطاعات 2048 أو 2336 أو 2352 بايت.",
        "en": "The file size does not match 2048, 2336, or 2352-byte sectors.",
    },
    "no_video_sectors": {
        "ar": "لم يتم العثور على قطاعات فيديو Sony MDEC.",
        "en": "No Sony MDEC video sectors were found.",
    },
    "no_valid_frames": {
        "ar": "لم يتم العثور على إطارات MDEC صالحة.",
        "en": "No valid MDEC frames were found.",
    },
    "unexpected_eof": {
        "ar": "نهاية غير متوقعة داخل ملف STR.",
        "en": "Unexpected end of the STR file.",
    },
    "native_decode_failed": {
        "ar": "لم يتمكن محرك الأداة من فك الفيديو.\n\n{detail}",
        "en": "The built-in decoder could not decode the video.\n\n{detail}",
    },
    "no_decoded_frames": {
        "ar": "تعذّر فك أي إطار من الفيديو.",
        "en": "The built-in decoder did not produce any frames.",
    },
    "first_frame_failed": {
        "ar": "فشل استخراج الإطار الأول.",
        "en": "Failed to extract the first frame.",
    },
}


class STRPreviewError(RuntimeError):
    def __init__(self, key: str, **params) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


def format_error(error: Exception, language: str) -> str:
    if isinstance(error, STRPreviewError):
        template = ERROR_TRANSLATIONS.get(error.key, {}).get(language)
        if template is None:
            template = ERROR_TRANSLATIONS.get(error.key, {}).get("en", error.key)
        return template.format(**error.params)
    return str(error)


@dataclass(frozen=True)
class FrameInfo:
    frame_number: int
    first_sector: int
    last_sector: int
    chunk_count: int
    width: int
    height: int
    bitstream_version: int
    quant_scale: int
    complete: bool


@dataclass(frozen=True)
class StreamInfo:
    source: Path
    file_size: int
    sector_size: int
    sector_count: int
    active_sector_count: int
    width: int
    height: int
    bitstream_version: int
    frame_count: int
    fps: float
    cd_speed: int
    interleave_interval: int | None
    interleave_remainder: int | None
    video_sector_indices: tuple[int, ...]
    audio_sector_indices: tuple[int, ...]
    audio_coding: int
    audio_file_number: int
    audio_channel_number: int
    audio_coding_source: str
    timing_source: str
    timing_confidence: float
    audio_confidence: float
    frames: tuple[FrameInfo, ...]
    proprietary_video: bool = False
    stream_offset: int = 0
    audio_tracks: tuple = ()
    audio_clips: tuple = ()


def bcd(value: int) -> int:
    return ((value // 10) << 4) | (value % 10)


def msf_bytes(lba: int) -> bytes:
    absolute = lba + 150
    minute = absolute // (75 * 60)
    absolute %= 75 * 60
    second = absolute // 75
    frame = absolute % 75
    return bytes((bcd(minute), bcd(second), bcd(frame)))


def payload_from_sector(sector: bytes, sector_size: int) -> bytes:
    if sector_size == 2048:
        return sector
    if sector_size == 2336:
        return sector[8:8 + 2048]
    if sector_size == 2352:
        return sector[24:24 + 2048]
    raise STRPreviewError("unsupported_sector_size", sector_size=sector_size)


def detect_sector_size(data: bytes) -> int:
    scored: list[tuple[float, int]] = []

    for size in SECTOR_SIZES:
        if len(data) < size or len(data) % size:
            continue

        checks = min(512, len(data) // size)
        video_hits = 0
        sync_hits = 0

        for index in range(checks):
            sector = data[index * size:(index + 1) * size]
            if size == 2352 and sector[:12] == SYNC:
                sync_hits += 1
            payload = sector[{2048:0,2336:8,2352:24}[size]:]
            if sony_header(payload) or variant_kind(payload,size):
                video_hits += 1

        score = video_hits / max(1, checks)
        if size == 2352:
            score += sync_hits / max(1, checks)

        scored.append((score, size))

    if not scored:
        raise STRPreviewError("invalid_file_size")

    score, sector_size = max(scored)
    if score <= 0:
        for _,size in scored:
            offset = {2048:0,2336:8,2352:24}[size]
            for start in range(512*size,len(data),size):
                payload = data[start+offset:start+size]
                if sony_header(payload) or variant_kind(payload,size):
                    return size
        raise STRPreviewError("no_video_sectors")
    return sector_size


def nearest_fps(value: float) -> float:
    return min(STANDARD_FPS, key=lambda fps: abs(float(fps) - value))


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * fraction))))
    return ordered[position]


def _frame_rate_candidates(cd_speed: int) -> tuple[float, ...]:
    sectors_per_second = 75.0 * cd_speed
    candidates = {float(value) for value in STANDARD_FPS}

    # Exact rates produced by a whole number of sectors per frame.
    for sectors_per_frame in range(1, 41):
        candidates.add(sectors_per_second / sectors_per_frame)

    # Common quarter-sector cadence patterns used for rates such as 20/24 fps.
    for whole in range(1, 31):
        for fraction in (0.25, 0.5, 0.75):
            candidates.add(sectors_per_second / (whole + fraction))

    return tuple(sorted(value for value in candidates if 3.0 <= value <= 75.0))


def detect_frame_rate(
    frames: list[FrameInfo],
    active_sector_count: int,
    cd_speed: int,
) -> tuple[float, float, str, float]:
    """
    Infer constant frame timing from frame presentation sectors.

    Returns fps, fit score in sectors, source label, and confidence 0..1.
    The sector cadence is independent of disc speed, so 1x/2x ambiguity is
    resolved by XA timing or the PS1 double-speed prior in the caller.
    """
    if len(frames) < 2:
        duration = active_sector_count / (75.0 * cd_speed)
        fps = len(frames) / duration if duration else 15.0
        return fps, 10.0, "average", 0.15

    starts = [frame.first_sector for frame in frames]
    base = starts[0]
    count = len(starts)
    span = max(1, starts[-1] - starts[0])
    average_spf = span / max(1, count - 1)
    raw_fps = (75.0 * cd_speed) / average_spf

    # Sample at most about 700 points to keep long movies fast.
    step = max(1, count // 700)
    sampled = list(range(0, count, step))
    if sampled[-1] != count - 1:
        sampled.append(count - 1)

    scored: list[tuple[float, float, float]] = []
    for fps in _frame_rate_candidates(cd_speed):
        sectors_per_frame = (75.0 * cd_speed) / fps
        residuals: list[float] = []
        for frame_index in sampled:
            expected = base + round(frame_index * sectors_per_frame)
            residual = abs(starts[frame_index] - expected)
            # A boundary XA sector can move a visible frame boundary by one.
            residuals.append(max(0.0, residual - 1.0))

        median_error = _percentile(residuals, 0.50)
        p90_error = _percentile(residuals, 0.90)
        drift_error = residuals[-1] if residuals else 0.0
        rate_distance = abs(fps - raw_fps) / max(1.0, raw_fps)
        score = median_error + (p90_error * 0.35) + (drift_error * 0.08) + (rate_distance * 2.0)

        # Prefer well-known display rates only when fit quality is tied.
        if any(abs(fps - standard) < 0.0005 for standard in STANDARD_FPS):
            score -= 0.03
        scored.append((score, fps, p90_error))

    scored.sort(key=lambda row: row[0])
    best_score, best_fps, p90_error = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else best_score + 1.0
    separation = max(0.0, second_score - best_score)

    if p90_error <= 1.0:
        source = "constant-sector-cadence"
        confidence = 0.82 + min(0.15, separation * 0.10)
    elif p90_error <= 3.0:
        source = "sector-cadence"
        confidence = 0.62 + min(0.18, separation * 0.08)
    else:
        # Variable or irregular timing. Average duration is safer.
        source = "average-duration"
        best_fps = raw_fps
        confidence = max(0.25, 0.55 - min(0.30, p90_error / 30.0))

    return float(best_fps), float(best_score), source, min(0.99, confidence)

def measured_xa_interval(indices):
    gaps = [b - a for a, b in zip(indices, indices[1:])]
    supported = (gap for gap in gaps if 1 <= gap <= 64)
    common = Counter(supported).most_common(1)
    if common and len(gaps) >= 3:
        interval, count = common[0]
        if count * 5 >= len(gaps) * 3:
            return interval
    return None


def find_interleave(data, sector_size, nonvideo, last_video_sector):
    # Validate ADPCM headers before estimating timing. A shifted sequence may
    # still be one track, so do not discard valid sectors off the dominant phase.
    indices = []
    for index in nonvideo:
        if index > last_video_sector:
            break
        start = index * sector_size
        payload = audio_payload_from_sector(data[start:start + sector_size], sector_size)
        quality = 0
        nonzero = False
        for offset in (0, 5 * 128, 10 * 128, 15 * 128):
            header = payload[offset:offset + 16]
            nonzero |= any(header)
            if _xa_header_layout_scores(header)[0] and all(map(_valid_xa_parameter, header)):
                quality += 1
        if quality >= 3:
            indices.append((index, nonzero))
    strong = tuple(index for index, nonzero in indices if nonzero)
    if len(strong) < 4:
        return None, None, ()
    interval = measured_xa_interval(strong)
    first, last = strong[0], strong[-1]
    # All-zero/silent headers need an established cadence to distinguish them
    # from padding. Keep valid nonzero groups even when the sector phase shifts.
    counts = Counter(index % interval for index in strong) if interval else Counter()
    remainder = counts.most_common(1)[0][0] if counts else None
    accepted = tuple(index for index, nonzero in indices
                     if nonzero or (interval and first <= index <= last and index % interval in counts))
    return interval, remainder, accepted


def sector_subheader(sector: bytes, sector_size: int) -> bytes | None:
    if sector_size == 2352 and len(sector) >= 24:
        return sector[16:20]
    if sector_size == 2336 and len(sector) >= 8:
        return sector[0:4]
    return None


def xa_audio_properties(coding: int) -> tuple[int, int, int]:
    """Return channels, sample rate, and coded bits per sample."""
    channels = 2 if (coding & 0x01) else 1
    sample_rate = 18900 if (coding & 0x04) else 37800
    bits_per_sample = 8 if (coding & 0x10) else 4
    return channels, sample_rate, bits_per_sample


def xa_format_label(coding: int, language: str = "en") -> str:
    channels, sample_rate, bits_per_sample = xa_audio_properties(coding)
    if language == "ar":
        channel_name = "ستيريو" if channels == 2 else "مونو"
    else:
        channel_name = "Stereo" if channels == 2 else "Mono"
    return f"{bits_per_sample}-bit {channel_name} {sample_rate / 1000:g} kHz"


def xa_samples_per_sector_per_channel(coding: int) -> int:
    channels, _sample_rate, bits_per_sample = xa_audio_properties(coding)
    total_samples = 4032 if bits_per_sample == 4 else 2016
    return total_samples // channels


def expected_xa_interval(coding: int, cd_speed: int) -> int:
    _channels, sample_rate, _bits = xa_audio_properties(coding)
    samples = xa_samples_per_sector_per_channel(coding)
    sectors_per_second = 75 * cd_speed
    return max(1, round((samples * sectors_per_second) / sample_rate))


def _valid_xa_parameter(value: int) -> bool:
    return (value & 0xC0) == 0 and ((value >> 4) & 0x0F) <= 3 and (value & 0x0F) <= 12


def _best_xa_parameter(portion: bytes, block: int, bits_per_sample: int) -> int:
    """Pick the best redundant XA sound-unit parameter, like robust PS1 decoders."""
    if bits_per_sample == 4:
        indices = (block, block + 4) if block < 4 else (block + 4, block + 8)
    else:
        indices = (block, block + 4, block + 8, block + 12)

    values = [portion[index] for index in indices]
    valid = [value for value in values if _valid_xa_parameter(value)]
    pool = valid or values
    counts = Counter(pool)
    # Stable tie-break: first occurrence, matching the disc order.
    return max(pool, key=lambda value: (counts[value], -pool.index(value)))


def _xa_header_layout_scores(portion: bytes) -> tuple[bool, bool]:
    if len(portion) < 16:
        return False, False
    q0, q1, q2, q3 = (
        portion[0:4],
        portion[4:8],
        portion[8:12],
        portion[12:16],
    )
    four_bit_layout = q0 == q1 and q2 == q3
    eight_bit_layout = q0 == q1 == q2 == q3
    return four_bit_layout, eight_bit_layout


def detect_xa_bit_depth_hint(
    data: bytes,
    sector_size: int,
    audio_indices: tuple[int, ...],
) -> tuple[int | None, float]:
    """
    Detect 4-bit versus 8-bit XA from the redundant parameter layout.

    4-bit groups store two duplicated quartets:
      0,1,2,3, 0,1,2,3, 4,5,6,7, 4,5,6,7
    8-bit groups duplicate the same quartet four times.
    """
    checked = 0
    all_four_equal = 0
    split_quartets = 0
    structurally_valid = 0

    for sector_index in audio_indices[:128]:
        start = sector_index * sector_size
        sector = data[start:start + sector_size]
        payload = audio_payload_from_sector(sector, sector_size)
        for offset in range(0, min(len(payload), 2304), 128):
            portion = payload[offset:offset + 128]
            if len(portion) < 128:
                break
            q0, q1, q2, q3 = (
                portion[0:4],
                portion[4:8],
                portion[8:12],
                portion[12:16],
            )
            checked += 1
            if q0 == q1 and q2 == q3:
                structurally_valid += 1
                if q0 == q2:
                    all_four_equal += 1
                else:
                    split_quartets += 1

    if checked < 8 or structurally_valid / checked < 0.70:
        return None, 0.0

    # Any meaningful number of distinct duplicated halves proves 4-bit layout.
    split_ratio = split_quartets / max(1, structurally_valid)
    equal_ratio = all_four_equal / max(1, structurally_valid)
    if split_ratio >= 0.12:
        return 4, min(0.99, 0.70 + split_ratio * 0.29)
    if equal_ratio >= 0.90:
        return 8, min(0.94, 0.65 + equal_ratio * 0.29)
    return None, 0.45


def xa_payload_header_validity(
    data: bytes,
    sector_size: int,
    audio_indices: tuple[int, ...],
) -> float:
    checked = 0
    structural = 0
    parameter_valid = 0
    parameter_total = 0

    for sector_index in audio_indices[:96]:
        start = sector_index * sector_size
        sector = data[start:start + sector_size]
        payload = audio_payload_from_sector(sector, sector_size)
        for offset in range(0, min(len(payload), 2304), 128):
            portion = payload[offset:offset + 128]
            if len(portion) < 128:
                break
            checked += 1
            four_layout, eight_layout = _xa_header_layout_scores(portion)
            if four_layout or eight_layout:
                structural += 1
            for header in portion[:16]:
                parameter_total += 1
                if _valid_xa_parameter(header):
                    parameter_valid += 1

    if not checked:
        return 0.0
    copy_score = structural / checked
    value_score = parameter_valid / max(1, parameter_total)
    return copy_score * 0.70 + value_score * 0.30


def _xa_raw_values(portion: bytes, block: int, bits_per_sample: int) -> list[int]:
    if bits_per_sample == 4:
        byte_index = block // 2
        high_nibble = block & 1
        values: list[int] = []
        for sample in range(28):
            value = portion[16 + byte_index + sample * 4]
            if high_nibble:
                value >>= 4
            values.append(_signed_nibble(value))
        return values

    return [
        _signed_byte(portion[16 + block + sample * 4])
        for sample in range(28)
    ]


def xa_candidate_signal_score(
    data: bytes,
    sector_size: int,
    audio_indices: tuple[int, ...],
    coding: int,
) -> float:
    """
    Rank mono/stereo interpretations by continuity between XA sound units.

    The correct channel layout normally makes unit boundaries behave like normal
    adjacent samples. A wrong mono/stereo interpretation joins unrelated units.
    Lower is better.
    """
    if not audio_indices:
        return 5.0

    channels, _sample_rate, bits_per_sample = xa_audio_properties(coding)
    unit_count = 8 if bits_per_sample == 4 else 4
    state = [[0, 0] for _ in range(channels)]
    previous_last: list[int | None] = [None] * channels
    boundary_differences: list[int] = []
    interior_differences: list[int] = []
    clipped = 0
    sample_count = 0

    for sector_index in audio_indices[:64]:
        start = sector_index * sector_size
        sector = data[start:start + sector_size]
        payload = audio_payload_from_sector(sector, sector_size)
        portions = min(18, len(payload) // 128)

        for portion_index in range(portions):
            portion = payload[portion_index * 128:(portion_index + 1) * 128]
            for block in range(unit_count):
                channel = (block & 1) if channels == 2 else 0
                raw_values = _xa_raw_values(portion, block, bits_per_sample)
                decoded, state[channel][0], state[channel][1] = _decode_xa_block(
                    raw_values,
                    _best_xa_parameter(portion, block, bits_per_sample),
                    bits_per_sample,
                    state[channel][0],
                    state[channel][1],
                )

                if previous_last[channel] is not None:
                    boundary_differences.append(
                        abs(decoded[0] - previous_last[channel])
                    )
                interior_differences.extend(
                    abs(decoded[index] - decoded[index - 1])
                    for index in range(1, len(decoded))
                )
                previous_last[channel] = decoded[-1]
                clipped += sum(abs(sample) >= 32760 for sample in decoded)
                sample_count += len(decoded)

    if not boundary_differences or not interior_differences:
        return 5.0

    def percentile(values: list[int], fraction: float) -> float:
        ordered = sorted(values)
        index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * fraction)))
        return float(ordered[index])

    boundary_p50 = percentile(boundary_differences, 0.50)
    boundary_p90 = percentile(boundary_differences, 0.90)
    interior_p50 = max(1.0, percentile(interior_differences, 0.50))
    interior_p90 = max(1.0, percentile(interior_differences, 0.90))
    clip_ratio = clipped / max(1, sample_count)

    return (
        (boundary_p50 / interior_p50) * 0.65
        + (boundary_p90 / interior_p90) * 0.35
        + clip_ratio * 12.0
    )


def choose_xa_coding_and_speed(
    data: bytes,
    sector_size: int,
    frames: list[FrameInfo],
    active_sector_count: int,
    audio_indices: tuple[int, ...],
    interleave_interval: int | None,
    explicit_coding: int | None,
    bit_depth_hint: int | None,
    override_coding: int | None,
    speed_override: int | None = None,
) -> tuple[int, int, float, str, str, float, float]:
    if override_coding is not None:
        codings = (override_coding & 0x15,)
        coding_source = "override"
    elif explicit_coding is not None:
        codings = (explicit_coding & 0x15,)
        coding_source = "header"
    else:
        codings = XA_CODING_VALUES
        coding_source = "inferred"

    if not audio_indices:
        # Video-only stream. Disc speed is not encoded, so follow the dominant
        # PS1 movie convention and select 2x while reporting low confidence.
        cd_speed = speed_override or 2
        fps, timing_score, timing_source, timing_confidence = detect_frame_rate(
            frames, active_sector_count, cd_speed
        )
        return 0x00, cd_speed, fps, "none", timing_source, timing_confidence * 0.55, 0.0

    speeds = (speed_override,) if speed_override else (1, 2)
    if coding_source in ("header", "override") and interleave_interval and not speed_override:
        matches = tuple(speed for speed in speeds
                        if expected_xa_interval(codings[0], speed) == interleave_interval)
        if matches:
            speeds = matches
    candidates: list[tuple[float, int, int, float, str, float, float]] = []
    for coding in codings:
        _channels, _sample_rate, bits = xa_audio_properties(coding)
        signal_score = (
            0.0
            if coding_source == "header"
            else xa_candidate_signal_score(data, sector_size, audio_indices, coding)
        )

        for speed in speeds:
            fps, timing_score, timing_source, timing_confidence = detect_frame_rate(
                frames, active_sector_count, speed
            )

            interval_error = 0.0
            if interleave_interval is not None:
                interval_error = abs(expected_xa_interval(coding, speed) - interleave_interval)

            score = (interval_error * 15.0) + (timing_score * 0.8) + (signal_score * 2.2)

            if bit_depth_hint is not None and bits != bit_depth_hint:
                score += 7.0

            if coding_source == "inferred":
                # Nearly all sector-based PS1 movies use double-speed reads.
                # This only resolves cases whose sector timing is mathematically
                # indistinguishable at 1x and 2x.
                if speed == 1:
                    score += 0.55
                if bits == 8:
                    score += 0.05

            candidates.append(
                (
                    score,
                    coding,
                    speed,
                    fps,
                    timing_source,
                    timing_confidence,
                    signal_score,
                )
            )

    candidates.sort(key=lambda row: row[0])
    best = candidates[0]
    second_score = candidates[1][0] if len(candidates) > 1 else best[0] + 4.0
    separation = max(0.0, second_score - best[0])
    interval_exact = (
        interleave_interval is None
        or expected_xa_interval(best[1], best[2]) == interleave_interval
    )

    if coding_source == "header":
        audio_confidence = 0.99
    else:
        audio_confidence = 0.48 + min(0.36, separation / 8.0)
        if interval_exact:
            audio_confidence += 0.08
        if bit_depth_hint is not None:
            audio_confidence += 0.05
        audio_confidence = min(0.94, audio_confidence)

    timing_confidence = best[5]
    if coding_source != "header" and best[2] == 2:
        # Disc speed was selected using a documented platform prior, not a bit
        # stored in 2048-byte extractions. Keep confidence honest.
        timing_confidence = min(timing_confidence, 0.88)

    return (
        best[1],
        best[2],
        best[3],
        coding_source,
        best[4],
        timing_confidence,
        audio_confidence,
    )

def audio_payload_from_sector(sector: bytes, sector_size: int) -> bytes:
    if sector_size in (2352, 2336):
        offset = 24 if sector_size == 2352 else 8
        mode = sector[offset - 6]
        # Form 1 contains only 2048 user bytes. Its EDC/ECC tail is not audio,
        # even for games which put XA ADPCM into those sectors.
        size = 2304 if mode & 0x20 else 2048
        return sector[offset:offset + size]
    if sector_size == 2048:
        return sector[:2048]
    raise STRPreviewError("unsupported_sector_size", sector_size=sector_size)


def analyze_stream(
    path: str | Path,
    audio_override: int | None = None,
    audio_track: tuple | None = None,
    speed_override: int | None = None,
) -> StreamInfo:
    source = Path(path)
    data = source.read_bytes()
    stream_offset, stream_end = cdxa_range(data)
    if stream_offset:
        data = data[stream_offset:stream_end]
    sector_size = detect_sector_size(data)
    sector_count = len(data) // sector_size

    seen_kinds = set()
    frame_parts: dict[int, list[tuple[int, int, int, int, int, int, int]]] = {}
    video_sector_indices: list[int] = []
    explicit_audio_groups: Counter[tuple[int, int, int]] = Counter()
    explicit_audio_by_group: dict[tuple[int, int, int], list[int]] = {}
    nonvideo_indices: list[int] = []

    for sector_index in range(sector_count):
        start = sector_index * sector_size
        sector = data[start:start + sector_size]
        subheader = sector_subheader(sector, sector_size)

        if subheader is not None:
            file_no, channel_no, submode, coding = subheader
            if (submode & 0x04) and (submode & 0x20) and channel_no < 0x20:
                key = (file_no, channel_no, coding & 0x55)
                explicit_audio_groups[key] += 1
                explicit_audio_by_group.setdefault(key, []).append(sector_index)
                nonvideo_indices.append(sector_index)
                continue

        payload = payload_from_sector(sector, sector_size)
        if not sony_header(payload):
            kind = variant_kind(sector[{2048:0,2336:8,2352:24}[sector_size]:],sector_size)
            if kind:
                seen_kinds.add(kind)
            nonvideo_indices.append(sector_index)
            continue

        (
            status,
            stream_type,
            chunk_index,
            chunk_count,
            frame_number,
            _frame_size_longwords,
            width,
            height,
            _code_count,
            _marker_3800,
            quant_scale,
            bitstream_version,
        ) = struct.unpack_from("<HHHHIIHHHHHH", payload, 0)

        if chunk_count <= 0 or chunk_index >= chunk_count:
            nonvideo_indices.append(sector_index)
            continue

        if chunk_index==0 and not bs_header(payload[20:28]):
            header = payload[32:40]
            if not bs_header(header):
                header = payload[72:80]
            if bs_header(header):
                quant_scale,bitstream_version = struct.unpack_from("<HH",header,4)
        video_sector_indices.append(sector_index)
        frame_parts.setdefault(frame_number, []).append(
            (
                sector_index,
                chunk_index,
                chunk_count,
                width,
                height,
                bitstream_version,
                quant_scale,
            )
        )

    proprietary_video = not frame_parts and bool(seen_kinds)
    if frame_parts and seen_kinds.intersection({"FF8 SMJ","FF9 STR/MBG","Ace Combat 3 SPB"}):
        raise ValueError("This file contains mixed video layouts; extract the individual movies first")
    frames = []
    if proprietary_video:
        for frame in read_special(data,sector_size):
            locations=[part[0] for part in frame.parts.values()]
            index,start,_=frame.parts[0]
            quant,version=struct.unpack_from("<HH",data,start+4)
            frames.append(FrameInfo(frame.number,min(locations),max(locations),frame.count,
                                    frame.width,frame.height,version,quant,True))
            video_sector_indices.extend(locations)
        if not frames:
            raise ValueError("Recognized container requires a separate decoder: "+", ".join(sorted(seen_kinds)))
    else:
        video_sector_indices.clear()
        for key,frame in preview_frames(data,sector_size):
            locations=[(pos-OFFSETS[sector_size])//sector_size for pos in frame.chunks.values()]
            width,height=struct.unpack("<HH",frame.dimensions)
            at=frame.chunks[0]+32
            header=frame.metadata
            if not bs_header(header):
                header=data[at:at+8]
                if not bs_header(header) and bs_header(data[at+40:at+48]):
                    header=data[at+40:at+48]
            quant,version=struct.unpack_from("<HH",header,4) if bs_header(header) else (0,0)
            frames.append(FrameInfo(key[1],min(locations),max(locations),frame.count,width,height,version,quant,True))
            video_sector_indices.extend(locations)
    if not frames and not explicit_audio_groups:
        raise STRPreviewError("no_valid_frames")

    dimensions = Counter((frame.width, frame.height) for frame in frames)
    width, height = dimensions.most_common(1)[0][0] if frames else (0, 0)
    bitstream_version = Counter(frame.bitstream_version for frame in frames).most_common(1)
    bitstream_version = bitstream_version[0][0] if bitstream_version else 0

    last_video_sector = max(video_sector_indices, default=sector_count - 1)
    active_sector_count = last_video_sector + 1

    explicit_coding: int | None = None
    audio_file_number = 0
    audio_channel_number = 1

    if explicit_audio_groups:
        selected_group = (audio_track if audio_track in explicit_audio_groups else
                          explicit_audio_groups.most_common(1)[0][0])
        audio_file_number, audio_channel_number, explicit_coding = selected_group
        audio_sector_indices = tuple(explicit_audio_by_group[selected_group])
        interleave_interval = measured_xa_interval(audio_sector_indices)
        interleave_remainder = (
            audio_sector_indices[0] % interleave_interval
            if audio_sector_indices and interleave_interval
            else None
        )
        bit_depth_hint = None
    else:
        interleave_interval, interleave_remainder, audio_sector_indices = find_interleave(
            data, sector_size, nonvideo_indices, last_video_sector,
        )
        validity = xa_payload_header_validity(data, sector_size, audio_sector_indices)
        if validity < 0.72:
            audio_sector_indices = ()
            interleave_interval = None
            interleave_remainder = None
            bit_depth_hint = None
        else:
            bit_depth_hint, _hint_confidence = detect_xa_bit_depth_hint(
                data,
                sector_size,
                audio_sector_indices,
            )

    (
        audio_coding,
        cd_speed,
        fps,
        coding_source,
        timing_source,
        timing_confidence,
        audio_confidence,
    ) = (choose_xa_coding_and_speed(
        data=data,
        sector_size=sector_size,
        frames=frames,
        active_sector_count=active_sector_count,
        audio_indices=tuple(audio_sector_indices),
        interleave_interval=interleave_interval,
        explicit_coding=explicit_coding,
        bit_depth_hint=bit_depth_hint,
        override_coding=audio_override,
        speed_override=speed_override,
    ) if frames else ((audio_override if audio_override is not None else explicit_coding) & 0x15,
                      2, 0.0, "header", "audio", 1.0, 0.99))

    return StreamInfo(
        source=source,
        file_size=len(data),
        sector_size=sector_size,
        sector_count=sector_count,
        active_sector_count=active_sector_count,
        width=width,
        height=height,
        bitstream_version=bitstream_version,
        frame_count=len(frames),
        fps=fps,
        cd_speed=cd_speed,
        interleave_interval=interleave_interval,
        interleave_remainder=interleave_remainder,
        video_sector_indices=tuple(video_sector_indices),
        audio_sector_indices=tuple(audio_sector_indices),
        audio_coding=audio_coding,
        audio_file_number=audio_file_number,
        audio_channel_number=audio_channel_number,
        audio_coding_source=coding_source,
        timing_source=timing_source,
        timing_confidence=timing_confidence,
        audio_confidence=audio_confidence,
        frames=tuple(frames),
        proprietary_video=proprietary_video,
        stream_offset=stream_offset,
        audio_tracks=tuple(sorted(explicit_audio_groups)),
    )

def make_mode2_sector(
    payload: bytes,
    lba: int,
    subheader: bytes,
) -> bytes:
    sector = bytearray(2352)
    sector[:12] = SYNC
    sector[12:15] = msf_bytes(lba)
    sector[15] = 2
    sector[16:20] = subheader
    sector[20:24] = subheader
    sector[24:24 + min(len(payload), 2324)] = payload[:2324]
    return bytes(sector)


def build_playback_wrapper(info: StreamInfo, output_path: str | Path) -> Path:
    output = Path(output_path)
    video_set = set(info.video_sector_indices)
    audio_set = set(info.audio_sector_indices)

    with info.source.open("rb") as source, output.open("wb") as target:
        source.seek(info.stream_offset)
        for sector_index in range(info.sector_count):
            sector = source.read(info.sector_size)
            if len(sector) != info.sector_size:
                raise STRPreviewError("unexpected_eof")

            if info.sector_size == 2352:
                target.write(sector)
                continue

            if info.sector_size == 2336:
                raw = bytearray(2352)
                raw[:12] = SYNC
                raw[12:15] = msf_bytes(sector_index)
                raw[15] = 2
                raw[16:] = sector
                target.write(raw)
                continue

            payload = sector
            if sector_index in video_set:
                subheader = bytes((0, 0, 0x48, 0))
            elif sector_index in audio_set:
                subheader = bytes((0, 1, 0x64, info.audio_coding))
            else:
                subheader = bytes((0, 0, 0x20, 0))

            target.write(make_mode2_sector(payload, sector_index, subheader))

    return output

def _clamp16(value: int) -> int:
    return max(-32768, min(32767, value))


def _signed_nibble(value: int) -> int:
    value &= 0x0F
    return value - 16 if value & 0x08 else value


def _signed_byte(value: int) -> int:
    return value - 256 if value & 0x80 else value


def _decode_xa_block(
    raw_values: list[int],
    header: int,
    bits_per_sample: int,
    old: int,
    older: int,
) -> tuple[list[int], int, int]:
    shift = header & 0x0F
    if shift >= 13:
        shift = 9
    filter_index = (header >> 4) & 0x03
    pos = XA_POS_FILTER[filter_index]
    neg = XA_NEG_FILTER[filter_index]
    base_shift = 12 if bits_per_sample == 4 else 8

    output: list[int] = []
    for raw in raw_values:
        sample = raw << base_shift
        sample >>= shift
        sample += ((old * pos) + (older * neg) + 32) >> 6
        sample = _clamp16(sample)
        output.append(sample)
        older, old = old, sample
    return output, old, older


def decode_xa_to_wav(
    info: StreamInfo,
    output_path: str | Path,
    *,
    cancelled=None,
) -> bool:
    if not info.audio_sector_indices:
        return False

    channels, sample_rate, _ = xa_audio_properties(info.audio_coding)
    output = Path(output_path)
    missing_groups = 0
    state = [[0, 0] for _ in range(channels)]

    try:
        with info.source.open("rb") as source, wave.open(str(output), "wb") as wav_file:
            wav_file.setnchannels(channels)
            wav_file.setsampwidth(2)
            wav_file.setframerate(sample_rate)

            for sector_index in info.audio_sector_indices:
                if cancelled is not None and cancelled():
                    return False
                source.seek(info.stream_offset + sector_index * info.sector_size)
                sector = source.read(info.sector_size)
                if len(sector) != info.sector_size:
                    raise STRPreviewError("unexpected_eof")
                payload = audio_payload_from_sector(sector, info.sector_size)
                portions = min(18, len(payload) // 128)
                missing_groups += 18 - portions
                pcm = array.array("h")

                for portion_index in range(portions):
                    start = portion_index * 128
                    portion = payload[start:start + 128]
                    pcm.extend(decode_sound_group(portion, info.audio_coding, state))

                if sys.byteorder != "little":
                    pcm.byteswap()
                wav_file.writeframesraw(pcm.tobytes())

        if (missing_groups and info.frame_count and info.interleave_interval ==
                expected_xa_interval(info.audio_coding, info.cd_speed)):
            with wave.open(str(output), "rb") as decoded:
                samples = array.array("h", decoded.readframes(decoded.getnframes()))
                params = decoded.getparams()
            if sys.byteorder != "little":
                samples.byteswap()
            target_frames = len(info.audio_sector_indices) * xa_samples_per_sector_per_channel(info.audio_coding)
            samples = restore_duration(samples, channels, sample_rate, target_frames)
            if sys.byteorder != "little":
                samples.byteswap()
            with wave.open(str(output), "wb") as decoded:
                decoded.setparams(params)
                decoded.writeframes(samples.tobytes())
        return output.is_file() and output.stat().st_size > 44
    except Exception:
        output.unlink(missing_ok=True)
        raise


def format_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    minutes = int(seconds // 60)
    rest = seconds - (minutes * 60)
    return f"{minutes:02d}:{rest:05.2f}"


def extract_container_movie(path, movie, target):
    if isinstance(movie, ArchiveMovie):
        extract_archive_movie(path, movie, target)
    else:
        extract_movie(path, movie, target)


def dropped_movies(paths):
    """Expand folders deterministically, keeping direct file drops in drop order."""
    movies = []
    supported = {".str", ".strv", ".bin", ".iso", ".dat", ".mbg", ".spb", ".mov", ".iki", ".ik2", ".ixa", ".xa", ".xas", ".zip", ".pak"}
    for path in map(Path, paths):
        if path.is_dir():
            movies.extend(sorted(
                (child for child in path.rglob("*")
                 if child.is_file() and child.suffix.casefold() in supported),
                key=lambda child: (str(child).casefold(), str(child)),
            ))
        elif path.is_file() and path.suffix.casefold() in supported:
            movies.append(path)
    return tuple(dict.fromkeys(path.resolve() for path in movies))


class STRPreviewApp(TkinterDnD.Tk):
    LANGUAGE_NAMES = {"ar": "العربية", "en": "English"}

    def __init__(
        self,
        initial_file: str | None = None,
        initial_language: str = "en",
    ) -> None:
        super().__init__()
        self.language = initial_language if initial_language in ("ar", "en") else "en"
        self.geometry("900x650")
        self.minsize(720, 520)
        self.configure(bg="#0B1220")

        self.script_dir = Path(__file__).resolve().parent
        icon = self.script_dir / "studio.ico"
        if os.name == "nt" and icon.exists():
            self.iconbitmap(default=str(icon))

        self.temp_dir: tempfile.TemporaryDirectory[str] | None = None
        self.info: StreamInfo | None = None
        self.rgb_path: Path | None = None
        self.rgb_file = None
        self.rgb_map: mmap.mmap | None = None
        self.wav_path: Path | None = None
        self.muted = False
        self.xa_override: int | None = None
        self.cd_speed_override = None
        self.audio_track = None
        self.audio_duration = 0.0
        self.audio_position = 0.0
        self.audio_start_position = 0.0
        self.playback_repaired_frames = 0
        self.current_frame = 0
        self.current_image: Image.Image | None = None
        self.current_photo = None
        self.playing = False
        self.play_start_time = 0.0
        self.play_start_frame = 0
        self.decode_token = 0
        self.dragging_timeline = False
        self.resize_job = None
        self.current_file_name: str | None = None
        self.canvas_message_key = "open_hint"
        self.status_key = "native_ready"
        self.status_params: dict[str, object] = {}
        self.worker_results: queue.Queue = queue.Queue()
        self.drop_queue = deque()
        self.autoplay_token = None
        self.disc_path = None
        self.disc_scenes = ()

        self._configure_styles()
        self._build_ui()
        self.canvas.bind("<Button-1>", self.on_preview_click, add="+")
        self.register_drop_targets(self)
        self.apply_language()
        self.protocol("WM_DELETE_WINDOW", self.close_app)
        self.after(20, self.playback_tick)
        self.after(50, self.process_worker_results)

        if initial_file:
            self.after(100, lambda: self.open_dropped_paths((initial_file,)))

    def register_drop_targets(self, widget):
        widget.drop_target_register(DND_FILES)
        widget.dnd_bind("<<Drop>>", self.on_drop)
        for child in widget.winfo_children():
            self.register_drop_targets(child)

    def on_drop(self, event):
        self.open_dropped_paths(self.tk.splitlist(event.data))
        return event.action

    def on_preview_click(self, _event):
        if self.playing:
            self.pause()
        elif self.rgb_map is not None or self.wav_path is not None:
            self.play()
        elif self.autoplay_token is None:
            self.open_file()

    def open_dropped_paths(self, paths):
        movies = dropped_movies(paths)
        if not movies:
            self.bell()
            return
        self.drop_queue = deque(movies[1:])
        self.load_path(movies[0], autoplay=True)

    def tr(self, key: str, **params) -> str:
        if key == "native_ready":
            return "محرك STR الداخلي جاهز" if self.language == "ar" else "Built-in STR engine ready"
        table = TRANSLATIONS.get(self.language, TRANSLATIONS["en"])
        template = table.get(key, TRANSLATIONS["en"].get(key, key))
        return template.format(**params)

    def set_status(self, key: str, **params) -> None:
        self.status_key = key
        self.status_params = params
        self.status_var.set(self.tr(key, **params))

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        self.option_add("*Font", ("Segoe UI", 10))
        self.option_add("*TCombobox*Listbox.font", ("Segoe UI", 10))

        style.configure("App.TFrame", background="#0B1220")
        style.configure("Header.TFrame", background="#111C31")
        style.configure("Card.TFrame", background="#131E33")
        style.configure("Surface.TFrame", background="#17243B")

        style.configure(
            "HeaderTitle.TLabel",
            background="#111C31", foreground="#F8FAFC",
            font=("Segoe UI Semibold", 18),
        )
        style.configure(
            "HeaderSubtitle.TLabel",
            background="#111C31", foreground="#94A3B8",
            font=("Segoe UI", 9),
        )
        style.configure(
            "Section.TLabel",
            background="#131E33", foreground="#E2E8F0",
            font=("Segoe UI Semibold", 11),
        )
        style.configure(
            "Caption.TLabel",
            background="#131E33", foreground="#94A3B8",
            font=("Segoe UI", 9),
        )
        style.configure(
            "Body.TLabel",
            background="#131E33", foreground="#E2E8F0",
            font=("Segoe UI", 10),
        )
        style.configure(
            "Status.TLabel",
            background="#131E33", foreground="#CBD5E1",
            font=("Segoe UI", 9),
        )
        style.configure(
            "Info.TLabel",
            background="#131E33", foreground="#94A3B8",
            font=("Segoe UI", 9),
        )

        style.configure(
            "Primary.TButton",
            background="#2563EB", foreground="#FFFFFF",
            borderwidth=0, focusthickness=0, padding=(12, 7),
            font=("Segoe UI Semibold", 9),
        )
        style.map(
            "Primary.TButton",
            background=[("active", "#3B82F6"), ("pressed", "#1D4ED8")],
        )
        style.configure(
            "Accent.TButton",
            background="#0F766E", foreground="#FFFFFF",
            borderwidth=0, focusthickness=0, padding=(12, 7),
            font=("Segoe UI Semibold", 9),
        )
        style.map(
            "Accent.TButton",
            background=[("active", "#0D9488"), ("pressed", "#115E59")],
        )
        style.configure(
            "Secondary.TButton",
            background="#26364F", foreground="#E2E8F0",
            borderwidth=0, focusthickness=0, padding=(10, 7),
            font=("Segoe UI", 9),
        )
        style.map(
            "Secondary.TButton",
            background=[("active", "#334A68"), ("pressed", "#1E293B")],
        )
        style.configure(
            "Warning.TButton",
            background="#9A6700", foreground="#FFFFFF",
            borderwidth=0, focusthickness=0, padding=(10, 7),
            font=("Segoe UI Semibold", 9),
        )
        style.map(
            "Warning.TButton",
            background=[("active", "#B7791F"), ("pressed", "#7C4A03")],
        )
        style.configure(
            "Transport.TButton",
            background="#22314A", foreground="#F8FAFC",
            borderwidth=0, focusthickness=0, padding=(10, 7),
            font=("Segoe UI Semibold", 10),
        )
        style.map(
            "Transport.TButton",
            background=[("active", "#334A68"), ("pressed", "#17243B")],
        )
        style.configure(
            "Dark.TCombobox",
            fieldbackground="#0F172A", background="#26364F",
            foreground="#E2E8F0", arrowcolor="#CBD5E1",
            bordercolor="#334155", lightcolor="#334155", darkcolor="#334155",
            padding=5,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", "#0F172A"), ("disabled", "#172033")],
            foreground=[("readonly", "#E2E8F0"), ("disabled", "#64748B")],
        )
        style.configure(
            "Modern.Horizontal.TScale",
            background="#131E33", troughcolor="#26364F",
            bordercolor="#131E33", lightcolor="#2563EB", darkcolor="#2563EB",
        )
        style.configure(
            "Modern.Horizontal.TProgressbar",
            background="#3B82F6", troughcolor="#26364F", borderwidth=0,
        )
        style.configure("Dark.TSeparator", background="#334155")

    def _build_ui(self) -> None:
        self.shell = ttk.Frame(self, style="App.TFrame", padding=12)
        self.shell.pack(fill="both", expand=True)

        self.header = ttk.Frame(self.shell, style="Header.TFrame", padding=(18, 14))
        self.header.pack(fill="x", pady=(0, 10))

        self.header_brand = ttk.Frame(self.header, style="Header.TFrame")
        self.header_tools = ttk.Frame(self.header, style="Header.TFrame")

        self.header_title = ttk.Label(
            self.header_brand, style="HeaderTitle.TLabel"
        )
        self.header_subtitle = ttk.Label(
            self.header_brand, style="HeaderSubtitle.TLabel"
        )
        self.header_title.pack(fill="x")
        self.header_subtitle.pack(anchor="w", pady=(2, 0))

        self.language_label = ttk.Label(
            self.header_tools, style="HeaderSubtitle.TLabel"
        )
        self.language_var = tk.StringVar(value=self.LANGUAGE_NAMES[self.language])
        self.language_box = ttk.Combobox(
            self.header_tools,
            textvariable=self.language_var,
            state="readonly",
            width=10,
            values=(self.LANGUAGE_NAMES["en"], self.LANGUAGE_NAMES["ar"]),
            style="Dark.TCombobox",
        )
        self.language_box.bind("<<ComboboxSelected>>", self.on_language_changed)

        self.toolbar = ttk.Frame(self.shell, style="Card.TFrame", padding=10)
        self.toolbar.pack(fill="x", pady=(0, 10))
        self.toolbar_actions = ttk.Frame(self.toolbar, style="Card.TFrame")
        self.toolbar_meta = ttk.Frame(self.toolbar, style="Card.TFrame")
        self.toolbar_actions.pack(fill="x")
        self.toolbar_meta.pack(fill="x", pady=(8, 0))

        self.open_button = ttk.Button(
            self.toolbar_actions, command=self.open_file, style="Primary.TButton"
        )
        self.play_button = ttk.Button(
            self.toolbar_actions, command=self.play, style="Accent.TButton"
        )
        self.pause_button = ttk.Button(
            self.toolbar_actions, command=self.pause, style="Secondary.TButton"
        )
        self.stop_button = ttk.Button(
            self.toolbar_actions, command=self.stop, style="Secondary.TButton"
        )
        self.export_button = ttk.Button(
            self.toolbar_actions, command=self.export_frame, style="Secondary.TButton"
        )
        self.audio_export_button = ttk.Button(
            self.toolbar_actions, command=self.export_audio, style="Secondary.TButton"
        )
        self.mute_button = ttk.Button(
            self.toolbar_actions, command=self.toggle_mute, style="Secondary.TButton"
        )
        self.xa_button = ttk.Button(
            self.toolbar_actions, command=self.choose_xa_mode, style="Secondary.TButton"
        )
        self.action_separator_media = ttk.Separator(
            self.toolbar_actions, orient="vertical", style="Dark.TSeparator"
        )
        self.action_separator_tools = ttk.Separator(
            self.toolbar_actions, orient="vertical", style="Dark.TSeparator"
        )

        self.file_caption = ttk.Label(self.toolbar_meta, style="Caption.TLabel")
        self.file_var = tk.StringVar()
        self.file_label = ttk.Label(
            self.toolbar_meta, textvariable=self.file_var, style="Body.TLabel"
        )

        self.preview_card = ttk.Frame(self.shell, style="Card.TFrame", padding=10)
        self.preview_card.pack(fill="both", expand=True, pady=(0, 10))
        self.preview_title = ttk.Label(
            self.preview_card, style="Section.TLabel"
        )
        self.preview_title.pack(fill="x", pady=(0, 8))

        self.canvas = tk.Canvas(
            self.preview_card,
            bg="#050A13",
            highlightthickness=1,
            highlightbackground="#2B3A55",
            relief="flat",
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.on_canvas_resize)

        self.timeline_box = ttk.Frame(
            self.preview_card, style="Card.TFrame", padding=(0, 8, 0, 0)
        )
        self.timeline_box.pack(fill="x")
        self.timeline_var = tk.DoubleVar(value=0)
        self.timeline = ttk.Scale(
            self.timeline_box,
            from_=0,
            to=1,
            variable=self.timeline_var,
            command=self.timeline_changed,
            style="Modern.Horizontal.TScale",
        )
        self.timeline.pack(fill="x")
        self.timeline.bind("<ButtonPress-1>", self.timeline_press)
        self.timeline.bind("<ButtonRelease-1>", self.timeline_release)

        self.controls_card = ttk.Frame(self.shell, style="Card.TFrame", padding=10)
        self.controls_card.pack(fill="x", pady=(0, 10))
        self.playback_title = ttk.Label(
            self.controls_card, style="Section.TLabel"
        )
        self.playback_title.pack(fill="x", pady=(0, 8))
        self.controls = ttk.Frame(self.controls_card, style="Card.TFrame")
        self.controls.pack(fill="x")

        self.first_button = ttk.Button(
            self.controls, text="|◀", width=5, command=self.first_frame,
            style="Transport.TButton",
        )
        self.previous_button = ttk.Button(
            self.controls, text="◀", width=5, command=self.previous_frame,
            style="Transport.TButton",
        )
        self.next_button = ttk.Button(
            self.controls, text="▶", width=5, command=self.next_frame,
            style="Transport.TButton",
        )

        self.fps_label = ttk.Label(self.controls, style="Caption.TLabel")
        self.fps_var = tk.StringVar(value="15")
        self.fps_box = ttk.Combobox(
            self.controls, textvariable=self.fps_var, state="disabled", width=7,
            values=(), style="Dark.TCombobox",
        )
        self.fps_box.bind("<<ComboboxSelected>>", self.on_fps_changed)

        self.zoom_label = ttk.Label(self.controls, style="Caption.TLabel")
        self.zoom_var = tk.StringVar()
        self.zoom_box = ttk.Combobox(
            self.controls, textvariable=self.zoom_var, state="readonly", width=9,
            style="Dark.TCombobox",
        )
        self.zoom_box.bind("<<ComboboxSelected>>", lambda _event: self.render_current())

        self.frame_var = tk.StringVar()
        self.frame_label = ttk.Label(
            self.controls, textvariable=self.frame_var, style="Body.TLabel"
        )
        self.time_var = tk.StringVar(value="00:00.00 / 00:00.00")
        self.time_label = ttk.Label(
            self.controls, textvariable=self.time_var, style="Body.TLabel"
        )

        self.details_card = ttk.Frame(self.shell, style="Card.TFrame", padding=10)
        self.details_card.pack(fill="x", side="bottom", before=self.controls_card)
        self.details_title = ttk.Label(
            self.details_card, style="Section.TLabel"
        )
        self.details_title.pack(fill="x", pady=(0, 6))

        self.status_box = ttk.Frame(self.details_card, style="Card.TFrame")
        self.status_box.pack(fill="x")
        self.status_var = tk.StringVar()
        self.status_label = ttk.Label(
            self.status_box, textvariable=self.status_var, style="Status.TLabel"
        )
        self.progress = ttk.Progressbar(
            self.status_box, mode="indeterminate", length=170,
            style="Modern.Horizontal.TProgressbar",
        )

        self.info_var = tk.StringVar(value="")
        self.info_label = ttk.Label(
            self.details_card,
            textvariable=self.info_var,
            style="Info.TLabel",
            padding=(0, 7, 0, 0),
        )
        self.info_label.pack(fill="x")

    def apply_language(self) -> None:
        old_zoom = self.zoom_var.get()
        fit_names = {TRANSLATIONS["ar"]["fit"], TRANSLATIONS["en"]["fit"], ""}
        zoom_code = "fit" if old_zoom in fit_names else old_zoom

        self.title(self.tr("app_title"))
        self.header_title.configure(text=self.tr("app_title"))
        self.header_subtitle.configure(text=self.tr("app_subtitle"))
        self.preview_title.configure(text=self.tr("preview_section"))
        self.playback_title.configure(text=self.tr("playback_section"))
        self.details_title.configure(text=self.tr("details_section"))
        self.file_caption.configure(text=self.tr("current_file"))

        self.open_button.configure(text=f"＋  {self.tr('open_str')}")
        self.play_button.configure(text=f"▶  {self.tr('play')}")
        self.pause_button.configure(text=f"Ⅱ  {self.tr('pause')}")
        self.stop_button.configure(text=f"■  {self.tr('stop')}")
        self.export_button.configure(text=f"▣  {self.tr('save_frame')}")
        self.audio_export_button.configure(text=f"♪  {self.tr('save_audio')}")
        self.mute_button.configure(
            text=f"◉  {self.tr('unmute') if self.muted else self.tr('mute')}"
        )
        self.xa_button.configure(text=f"≋  {self.xa_button_text()}")
        self.language_label.configure(text=self.tr("language_short"))
        self.fps_label.configure(text=self.tr("fps"))
        self.zoom_label.configure(text=self.tr("zoom"))

        self.zoom_box.configure(values=(self.tr("fit"), "1x", "2x", "3x"))
        self.zoom_var.set(self.tr("fit") if zoom_code == "fit" else zoom_code)
        self.language_var.set(self.LANGUAGE_NAMES[self.language])

        self.file_var.set(self.current_file_name or self.tr("no_file"))
        self.status_var.set(self.tr(self.status_key, **self.status_params))

        self._apply_direction()
        self.refresh_info_line()
        self.update_labels()

        if self.current_image is None:
            self.show_canvas_message(self.canvas_message_key)
        else:
            self.render_current()

    def _apply_direction(self) -> None:
        for widget in self.header.winfo_children():
            widget.pack_forget()
        for widget in self.header_tools.winfo_children():
            widget.pack_forget()
        for widget in self.toolbar_actions.winfo_children():
            widget.pack_forget()
        for widget in self.toolbar_meta.winfo_children():
            widget.pack_forget()
        for widget in self.controls.winfo_children():
            widget.pack_forget()
        for widget in self.status_box.winfo_children():
            widget.pack_forget()

        is_rtl = self.language == "ar"
        action_side = "right" if is_rtl else "left"
        edge_side = "left" if is_rtl else "right"
        anchor = "e" if is_rtl else "w"
        justify = "right" if is_rtl else "left"

        self.header_brand.pack(side=action_side, fill="x", expand=True)
        self.header_tools.pack(side=edge_side)
        self.language_label.pack(side=action_side, padx=(0, 6) if not is_rtl else (6, 0))
        self.language_box.pack(side=action_side)
        self.header_title.configure(anchor=anchor, justify=justify)
        self.header_subtitle.configure(anchor=anchor, justify=justify)
        self.header_title.pack_configure(anchor=anchor)
        self.header_subtitle.pack_configure(anchor=anchor)

        for button in (
            self.open_button, self.play_button, self.pause_button, self.stop_button
        ):
            button.pack(side=action_side, padx=2)
        self.action_separator_media.pack(
            side=action_side, fill="y", padx=7, pady=3
        )
        for button in (
            self.export_button, self.audio_export_button, self.mute_button, self.xa_button
        ):
            button.pack(side=action_side, padx=2)

        self.file_caption.pack(side=action_side, padx=(0, 8) if not is_rtl else (8, 0))
        self.file_label.pack(side=action_side, fill="x", expand=True)
        self.file_caption.configure(anchor=anchor, justify=justify)
        self.file_label.configure(anchor=anchor, justify=justify)

        for button in (self.first_button, self.previous_button, self.next_button):
            button.pack(side=action_side, padx=2)
        self.fps_label.pack(side=action_side, padx=(14, 5))
        self.fps_box.pack(side=action_side)
        self.zoom_label.pack(side=action_side, padx=(14, 5))
        self.zoom_box.pack(side=action_side)

        self.frame_label.pack(side=edge_side)
        self.time_label.pack(side=edge_side, padx=14)

        self.status_label.pack(side=action_side, fill="x", expand=True)
        self.progress.pack(side=edge_side)
        self.status_label.configure(anchor=anchor, justify=justify)
        self.info_label.configure(anchor=anchor, justify=justify)
        self.preview_title.configure(anchor=anchor, justify=justify)
        self.playback_title.configure(anchor=anchor, justify=justify)
        self.details_title.configure(anchor=anchor, justify=justify)

    def xa_button_text(self) -> str:
        if self.xa_override is None:
            return f"{self.tr('xa_mode')}: {self.tr('xa_auto')}"
        return f"{self.tr('xa_mode')}: {xa_format_label(self.xa_override, self.language)}"

    def choose_xa_mode(self) -> None:
        dialog = tk.Toplevel(self)
        dialog.title(self.tr("xa_dialog_title"))
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)

        selected = tk.IntVar(value=-1 if self.xa_override is None else self.xa_override)
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        speed = ttk.Combobox(frame, state="readonly", width=20,
                             values=("سرعة القرص تلقائية" if self.language == "ar" else "Automatic CD speed",
                                     "CD 1×", "CD 2×"))
        speed.pack(fill="x", pady=(0, 6))
        speed.current(self.cd_speed_override or 0)

        tracks = self.info.audio_tracks if self.info else ()
        track_box = None
        if len(tracks) > 1:
            automatic = "تلقائي" if self.language == "ar" else "Auto"
            names = [automatic] + [f"{file_no:02X} / {channel:02X} · {xa_format_label(coding)}"
                                   for file_no, channel, coding in tracks]
            track_box = ttk.Combobox(frame, state="readonly", values=names, width=29)
            track_box.pack(fill="x", pady=(0, 6))
            track_box.current(tracks.index(self.audio_track) + 1 if self.audio_track in tracks else 0)

        ttk.Radiobutton(
            frame,
            text=self.tr("xa_auto"),
            variable=selected,
            value=-1,
        ).pack(anchor="e" if self.language == "ar" else "w", pady=2)

        for coding in XA_CODING_VALUES:
            ttk.Radiobutton(
                frame,
                text=xa_format_label(coding, self.language),
                variable=selected,
                value=coding,
            ).pack(anchor="e" if self.language == "ar" else "w", pady=2)

        def apply_selection() -> None:
            value = selected.get()
            index = track_box.current() if track_box else 0
            self.audio_track = tracks[index - 1] if index > 0 else None
            self.xa_override = None if value < 0 else value
            self.cd_speed_override = speed.current() or None
            if hasattr(self, "xa_button"):
                self.xa_button.configure(text=self.xa_button_text())
            current_path = self.info.source if self.info else None
            dialog.destroy()
            if self.selected_disc_scene():
                self.select_scene()
            elif current_path is not None:
                self.load_path(current_path)

        ttk.Button(
            frame,
            text=self.tr("xa_apply"),
            command=apply_selection,
        ).pack(pady=(10, 0))

    def on_language_changed(self, _event=None) -> None:
        selected = self.language_var.get()
        self.language = "ar" if selected == self.LANGUAGE_NAMES["ar"] else "en"
        self.apply_language()

    def show_canvas_message(self, key: str) -> None:
        self.canvas_message_key = key
        self.canvas.delete("all")
        is_rtl = self.language == "ar"
        x = max(20, self.canvas.winfo_width() - 20) if is_rtl else 20
        self.canvas.create_text(
            x,
            20,
            anchor="ne" if is_rtl else "nw",
            text=self.tr(key),
            fill="white",
            font=("Arial", 12),
            justify="right" if is_rtl else "left",
            tags="placeholder",
        )

    def open_file(self) -> None:
        path = filedialog.askopenfilename(
            title=self.tr("open_dialog"),
            filetypes=(
                ("PlayStation media and archives", "*.str *.strv *.bin *.iso *.dat *.mbg *.spb *.mov *.iki *.ik2 *.ixa *.xa *.xas *.zip *.pak"),
                (self.tr("all_files"), "*.*"),
            ),
        )
        if path:
            self.drop_queue.clear()
            self.load_path(Path(path))

    def open_folder(self):
        folder = filedialog.askdirectory(parent=self, title=(
            "اختر مجلد الفيديوهات" if self.language == "ar" else "Choose a video folder"))
        if folder:
            self.open_dropped_paths((folder,))

    def scene_labels(self):
        arabic = self.language == "ar"
        xa = bool(self.disc_scenes and isinstance(self.disc_scenes[0], XATrack))
        if xa:
            title = "مسارات XA" if arabic else "XA tracks"
        elif self.disc_scenes and isinstance(self.disc_scenes[0], ArchiveMovie):
            title = "محتوى الأرشيف" if arabic else "Archive scenes"
        else:
            title = "مشاهد القرص" if arabic else "Disc scenes"
        self.scene_title.configure(text=title)
        self.scene_previous.configure(text="السابق" if arabic else "Previous")
        self.scene_next.configure(text="التالي" if arabic else "Next")
        self.folder_button.configure(text="فتح مجلد" if arabic else "Open folder")
        self.scene_box.configure(justify="left", style="Dark.TCombobox")
        self.scene_extract.configure(text="استخراج المشهد" if arabic else "Extract scene")
        self.scene_repack.configure(text="ريباك المشهد" if arabic else "Repack scene")
        if xa:
            self.scene_extract.configure(text="استخراج الصوت" if arabic else "Extract audio")
            self.scene_repack.configure(text="استبدال المسار" if arabic else "Replace track")
        self.scene_title.grid_configure(column=3 if arabic else 0)
        self.scene_box.grid_configure(column=2 if arabic else 1)
        self.scene_previous.grid_configure(column=1 if arabic else 2)
        self.scene_next.grid_configure(column=0 if arabic else 3)
        self.scene_panel.columnconfigure(1, weight=0 if arabic else 1)
        self.scene_panel.columnconfigure(2, weight=1 if arabic else 0)
        items = tuple(self.isolate_path(scene.name) for scene in self.disc_scenes)
        current = self.scene_box.current()
        self.scene_box["values"] = items
        if 0 <= current < len(items):
            self.scene_box.current(current)

    def isolate_path(self, name):
        return name

    def choose_disc_movie(self, path, movies):
        if not movies:
            arabic = self.language == "ar"
            messagebox.showinfo("مشاهد القرص" if arabic else "Disc scenes",
                                "لم يُعثر على فيديوهات STR داخل القرص."
                                if arabic else "No STR videos were found on this disc.")
            return
        self.disc_path, self.disc_scenes = path, movies
        self.scene_labels()
        self.scene_panel.pack(fill="x", before=self.preview_card, pady=(0,8))
        self.scene_box.current(0)
        self.select_scene()

    def select_scene(self, _event=None):
        index = self.scene_box.current()
        if self.disc_path is not None and 0 <= index < len(self.disc_scenes):
            self.scene_previous.state(["!disabled"] if index else ["disabled"])
            self.scene_next.state(["!disabled"] if index+1<len(self.disc_scenes) else ["disabled"])
            self.load_path(self.disc_path, autoplay=True, disc_movie=self.disc_scenes[index])

    def selected_disc_scene(self):
        index = self.scene_box.current()
        if self.disc_path is not None and 0 <= index < len(self.disc_scenes):
            return self.disc_path, self.disc_scenes[index]
        return None

    def extract_disc_scene(self) -> None:
        selected = self.selected_disc_scene()
        if selected is None:
            return
        path, scene = selected
        if isinstance(scene, XATrack):
            title = "استخراج مسار XA" if self.language == "ar" else "Extract XA track"
            target = filedialog.asksaveasfilename(
                parent=self, title=title, initialfile=f"{scene.name}.wav", defaultextension=".wav",
                filetypes=(("PCM WAV", "*.wav"), ("Raw XA sectors", "*.xa")))
            if target:
                def extract():
                    destination = Path(target)
                    if destination.suffix.casefold() == ".xa":
                        extract_xa(path, scene, destination)
                    else:
                        info = analyze_xa_clip(path, scene)
                        if destination.exists():
                            raise FileExistsError(destination)
                        if not decode_xa_to_wav(info, destination):
                            raise ValueError("Empty XA track")
                self.run_scene_operation(self.scene_extract, title, target, extract)
            return
        title = "استخراج المشهد" if self.language == "ar" else "Extract scene"
        name = Path(scene.name).name
        target = filedialog.asksaveasfilename(
            parent=self, title=title, initialfile=name, defaultextension=Path(name).suffix)
        if not target:
            return
        self.run_scene_operation(self.scene_extract, title, target,
                                 lambda: extract_container_movie(path, scene, Path(target)))

    def run_scene_operation(self, button, title, target, operation):
        result = queue.Queue()
        button.state(["disabled"])

        def worker():
            try:
                operation()
                result.put(None)
            except Exception as error:
                result.put(error)

        def poll():
            try:
                error = result.get_nowait()
            except queue.Empty:
                self.after(80, poll)
                return
            button.state(["!disabled"])
            if error is None:
                messagebox.showinfo(title, target, parent=self)
            else:
                messagebox.showerror(title, str(error), parent=self)

        threading.Thread(target=worker, daemon=True).start()
        self.after(80, poll)

    def step_scene(self, delta):
        index = self.scene_box.current()+delta
        if 0 <= index < len(self.disc_scenes):
            self.scene_box.current(index)
            self.select_scene()

    def load_path(self, path: Path, *, autoplay: bool = False, disc_movie=None, track_override=None) -> None:
        suffix = path.suffix.casefold()
        if disc_movie is None and suffix in (".xa", ".xas"):
            try:
                tracks = discover_xa(path)
            except (ValueError, OSError) as error:
                messagebox.showerror(self.tr("preview_error_title"), str(error), parent=self)
                return
            self.choose_disc_movie(path, tracks)
            return
        if disc_movie is None and suffix in (".bin", ".iso", ".zip", ".pak"):
            try:
                movies = discover_archive(path) if suffix in (".zip", ".pak") else discover_movies(path)
            except (ValueError, OSError) as error:
                messagebox.showerror(self.tr("preview_error_title"), str(error))
                return
            if movies is not None:
                self.choose_disc_movie(path, movies)
                return
        if disc_movie is None:
            self.disc_path, self.disc_scenes = None, ()
            self.scene_panel.pack_forget()
            if path.suffix.casefold() not in (".str", ".strv", ".dat", ".bin", ".iso", ".mbg", ".spb", ".mov", ".iki", ".ik2", ".ixa", ".xa", ".xas"):
                return
        self.pause()
        self.dragging_timeline = False
        if track_override is None:
            self.embedded_xa_tracks = ()
            self.embedded_xa_panel.grid_remove()
        self.release_decoded_file()
        self.cleanup_temp()

        self.decode_token += 1
        token = self.decode_token
        self.autoplay_token = token if autoplay else None
        self.progress.start(10)
        self.set_status("analyzing")
        self.current_file_name = disc_movie.name if disc_movie else path.name
        self.file_var.set(self.isolate_path(self.current_file_name))
        self.show_canvas_message("decoding")

        worker = threading.Thread(
            target=self.prepare_video_worker,
            args=(path, token, self.xa_override, disc_movie,
                  track_override if track_override is not None else self.audio_track, self.cd_speed_override),
            daemon=True,
        )
        worker.start()

    def select_embedded_xa(self, _event=None):
        selected = self.selected_disc_scene()
        index = self.embedded_xa_box.current()
        if selected and 0 <= index < len(self.embedded_xa_tracks):
            self.load_path(selected[0], autoplay=True, disc_movie=selected[1],
                           track_override=self.embedded_xa_tracks[index])

    def refresh_embedded_xa(self):
        scene = self.selected_disc_scene()
        info = self.info
        if (not scene or isinstance(scene[1], XATrack) or not info or info.frame_count
                or len(info.audio_clips or info.audio_tracks) < 2):
            self.embedded_xa_panel.grid_remove()
            return
        tracks = self.embedded_xa_tracks = info.audio_clips or info.audio_tracks
        labels = []
        current = 0
        for index, track in enumerate(tracks):
            if isinstance(track, XATrack):
                labels.append(f"{track.name} · {xa_format_label(track.coding, self.language)}")
                if track.indices == info.audio_sector_indices:
                    current = index
            else:
                number, channel, coding = track
                labels.append(f"{number:02X} / {channel:02X} · {xa_format_label(coding, self.language)}")
                if track == (info.audio_file_number, info.audio_channel_number, info.audio_coding):
                    current = index
        self.embedded_xa_box.configure(values=tuple(labels))
        self.embedded_xa_box.current(current)
        self.embedded_xa_label.configure(text="مسارات XA" if self.language == "ar" else "XA tracks")
        self.embedded_xa_save.configure(text="حفظ WAV" if self.language == "ar" else "Save WAV")
        self.embedded_xa_panel.grid()

    def prepare_video_worker(
        self,
        path: Path,
        token: int,
        audio_override: int | None,
        disc_movie=None,
        audio_track=None,
        speed_override=None,
    ) -> None:
        temp_dir = None
        try:
            temp_dir = tempfile.TemporaryDirectory(prefix="psx_str_preview_")
            temp_root = Path(temp_dir.name)
            early_frame = None
            if disc_movie is not None and not isinstance(disc_movie, (ArchiveMovie, XATrack)):
                try:
                    early_frame = preview_first_frame(
                        path, disc_movie.lba * disc_movie.sector_size,
                        disc_movie.sector_size, disc_movie.sectors)
                except (OSError, ValueError):
                    pass
                if early_frame is not None:
                    self.worker_results.put(("first_frame", token, *early_frame))
            if isinstance(disc_movie, XATrack):
                info = analyze_xa_clip(path, disc_movie)
            elif disc_movie is not None:
                movie_path = temp_root / "disc-video.str"
                extract_container_movie(path, disc_movie, movie_path)
                path = movie_path
            if not isinstance(disc_movie, XATrack):
                if isinstance(audio_track, XATrack):
                    clips = discover_xa(path)
                    info = replace(analyze_xa_clip(path, audio_track), audio_clips=clips)
                else:
                    info = analyze_stream(path, audio_override=audio_override, audio_track=audio_track,
                                          speed_override=speed_override)
                    if disc_movie is not None and not info.frame_count:
                        try:
                            clips = discover_xa(path)
                        except ValueError:
                            clips = ()
                        if clips:
                            chosen = next((clip for clip in clips if clip.key == audio_track), clips[0])
                            info = replace(analyze_xa_clip(path, chosen), audio_clips=clips)
            if token != self.decode_token:
                temp_dir.cleanup()
                return
            rgb_path = temp_root / "frames.rgb"
            wav_path = temp_root / "audio.wav"

            def show_first_frame(frame):
                self.worker_results.put(("first_frame", token, info.width, info.height, frame))

            repaired = 0
            if info.frame_count:
                repaired = decode_str(
                    info.source, info.sector_size, rgb_path, (info.width, info.height),
                    None if early_frame is not None else show_first_frame,
                    special=info.proprietary_video, recover_corrupt=True) or 0
            has_audio = bool(info.audio_sector_indices) and decode_xa_to_wav(
                info, wav_path, cancelled=lambda: token != self.decode_token)
            if token != self.decode_token:
                temp_dir.cleanup()
                return
            if not has_audio:
                wav_path = None

            if not info.frame_count:
                if not has_audio:
                    raise STRPreviewError("no_valid_frames")
                self.worker_results.put(("success", token, info, temp_dir, None, wav_path, 0))
                return

            frame_size = info.width * info.height * 3
            decoded_frames = rgb_path.stat().st_size // frame_size

            if decoded_frames <= 0:
                raise STRPreviewError("no_decoded_frames")

            if rgb_path.stat().st_size % frame_size or decoded_frames != info.frame_count:
                raise STRPreviewError("native_decode_failed", detail=(
                    f"Decoded {decoded_frames} frames; STR index has {info.frame_count}. "
                    "The stream may have damaged frames or unsupported multiplexing."
                ))

            self.worker_results.put(
                ("success", token, info, temp_dir, rgb_path, wav_path, repaired)
            )
        except Exception as exc:
            if temp_dir is not None:
                temp_dir.cleanup()
            self.worker_results.put(("error", token, exc))

    def process_worker_results(self) -> None:
        try:
            while True:
                result = self.worker_results.get_nowait()
                kind = result[0]
                if kind == "success":
                    _, token, info, temp_dir, rgb_path, wav_path, repaired = result
                    self.finish_prepare(info, temp_dir, rgb_path, wav_path, token, repaired)
                else:
                    _, token, error = result
                    self.prepare_failed(error, token)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(50, self.process_worker_results)

    def finish_prepare(
        self,
        info: StreamInfo,
        temp_dir: tempfile.TemporaryDirectory[str],
        rgb_path: Path | None,
        wav_path: Path | None,
        token: int,
        repaired: int = 0,
    ) -> None:
        if token != self.decode_token:
            temp_dir.cleanup()
            return

        self.temp_dir = temp_dir
        self.info = info
        self.rgb_path = rgb_path
        self.wav_path = wav_path
        self.playback_repaired_frames = repaired
        self.audio_duration = 0.0
        self.audio_position = 0.0
        self.audio_start_position = 0.0
        if wav_path:
            with wave.open(str(wav_path), "rb") as audio:
                self.audio_duration = audio.getnframes() / audio.getframerate()
        if rgb_path:
            self.rgb_file = rgb_path.open("rb")
            self.rgb_map = mmap.mmap(self.rgb_file.fileno(), 0, access=mmap.ACCESS_READ)

        self.current_frame = 0
        self.play_timeline = frame_timeline(info) if info.frame_count else ()
        self.fps_var.set(f"{info.fps:g}")
        self.timeline.configure(to=info.frame_count - 1 if info.frame_count else self.audio_duration)
        self.timeline_var.set(0)

        self.progress.stop()
        self.set_status("ready_display")
        self.refresh_info_line()
        self.refresh_embedded_xa()
        if rgb_path:
            self.show_frame(0)
        else:
            self.show_canvas_message("audio_only")
            self.frame_var.set("")
            self.time_var.set(f"00:00.00 / {format_time(self.audio_duration)}")
        if self.autoplay_token == token:
            self.autoplay_token = None
            self.play()

    def prepare_failed(self, error: Exception, token: int) -> None:
        if token != self.decode_token:
            return
        self.autoplay_token = None
        self.progress.stop()
        self.set_status("prepare_failed")
        messagebox.showerror(
            self.tr("preview_error_title"),
            format_error(error, self.language),
        )
        self.show_canvas_message("open_hint")

    def show_early_frame(self, token, width, height, pixels):
        if token == self.decode_token:
            self.current_image = Image.frombytes("RGB", (width, height), pixels)
            self.render_current()

    def refresh_info_line(self) -> None:
        if not self.info:
            self.info_var.set("")
            return
        interleave = (
            self.info.interleave_interval
            if self.info.interleave_interval is not None
            else self.tr("not_detected")
        )
        xa_name = xa_format_label(self.info.audio_coding, self.language)
        if self.info.sector_size == 2048 and self.info.audio_sector_indices:
            xa_name += (
                " + استعادة صوت 2048"
                if self.language == "ar"
                else " + 2048 audio recovery"
            )
        self.info_var.set(
            self.tr(
                "info_line",
                width=self.info.width,
                height=self.info.height,
                frames=self.info.frame_count,
                fps=self.info.fps,
                version=self.info.bitstream_version,
                sector_size=self.info.sector_size,
                speed=self.info.cd_speed,
                interleave=interleave,
                xa_format=xa_name,
                confidence=round(min(self.info.timing_confidence, self.info.audio_confidence if self.info.audio_sector_indices else self.info.timing_confidence) * 100),
                audio=self.tr("audio_available") if self.wav_path else self.tr("audio_unavailable"),
            )
        )

    def current_fps(self) -> float:
        if self.info is not None:
            return max(0.1, float(self.info.fps))
        return 15.0

    def play(self) -> None:
        if not self.info:
            return
        if not self.info.frame_count and self.wav_path:
            self.playing = True
            if self.audio_position >= self.audio_duration:
                self.set_audio_position(0)
            self.audio_start_position = self.audio_position
            self.start_audio(self.audio_position)
            self.play_start_time = time.perf_counter()
            self.set_status("playing")
            return
        if not self.rgb_map:
            return

        if self.current_frame >= self.info.frame_count - 1:
            self.current_frame = 0

        self.playing = True
        self.play_start_frame = self.current_frame
        self.play_timeline = frame_timeline(self.info)
        self.start_audio(self.play_timeline[self.current_frame])
        self.play_start_time = time.perf_counter()
        self.set_status("playing")

    def pause(self) -> None:
        self.playing = False
        self.stop_audio_process()
        if self.info:
            self.set_status("paused")

    def stop(self) -> None:
        self.playing = False
        self.stop_audio_process()
        if self.info:
            if self.info.frame_count:
                self.show_frame(0)
            else:
                self.set_audio_position(0)
            self.set_status("stopped")

    def first_frame(self) -> None:
        self.pause()
        self.show_frame(0)

    def previous_frame(self) -> None:
        self.pause()
        self.show_frame(self.current_frame - 1)

    def next_frame(self) -> None:
        self.pause()
        self.show_frame(self.current_frame + 1)

    def playback_tick(self) -> None:
        try:
            if self.playing and self.info:
                elapsed = time.perf_counter() - self.play_start_time
                if not self.info.frame_count:
                    position = self.audio_start_position + elapsed
                    if not self.dragging_timeline:
                        self.set_audio_position(position)
                    if position >= self.audio_duration and not self.dragging_timeline:
                        self.playing = False
                        self.stop_audio_process()
                        self.set_status("finished")
                    return
                clock = self.play_timeline[self.play_start_frame] + elapsed
                target = bisect_right(self.play_timeline, clock) - 1

                if clock >= self.play_timeline[-1] and not self.dragging_timeline:
                    self.playing = False
                    self.stop_audio_process()
                    self.show_frame(self.info.frame_count - 1)
                    self.set_status("finished")
                    if self.drop_queue:
                        self.load_path(self.drop_queue.popleft(), autoplay=True)
                elif target < self.info.frame_count and target != self.current_frame:
                    self.show_frame(target)
        finally:
            self.after(15, self.playback_tick)

    def show_frame(self, frame_index: int) -> None:
        if not self.info or not self.rgb_map:
            return

        frame_index = max(0, min(frame_index, self.info.frame_count - 1))
        frame_size = self.info.width * self.info.height * 3
        offset = frame_index * frame_size
        data = self.rgb_map[offset:offset + frame_size]

        if len(data) != frame_size:
            return

        self.current_frame = frame_index
        self.current_image = Image.frombytes(
            "RGB",
            (self.info.width, self.info.height),
            data,
        )

        if not self.dragging_timeline:
            self.timeline_var.set(frame_index)

        self.render_current()
        self.update_labels()

    def render_current(self) -> None:
        if not self.current_image:
            return

        source = self.current_image
        zoom = self.zoom_var.get()
        fit_values = {TRANSLATIONS["ar"]["fit"], TRANSLATIONS["en"]["fit"]}

        if zoom in fit_values:
            available_width = max(1, self.canvas.winfo_width() - 24)
            available_height = max(1, self.canvas.winfo_height() - 24)
            scale = min(
                available_width / source.width,
                available_height / source.height,
            )
        else:
            try:
                scale = float(zoom[:-1] if zoom.endswith("x") else zoom)
            except ValueError:
                scale = 1.0

        draw_width = max(1, int(source.width * scale))
        draw_height = max(1, int(source.height * scale))

        resized = source.resize((draw_width, draw_height), Image.Resampling.NEAREST)
        self.current_photo = ImageTk.PhotoImage(resized)

        self.canvas.delete("all")
        center_x = self.canvas.winfo_width() // 2
        center_y = self.canvas.winfo_height() // 2
        self.canvas.create_image(
            center_x,
            center_y,
            image=self.current_photo,
            anchor="center",
        )

    def update_labels(self) -> None:
        if not self.info:
            self.frame_var.set(self.tr("frame_counter", current=0, total=0))
            self.time_var.set("00:00.00 / 00:00.00")
            return

        if not self.info.frame_count:
            self.frame_var.set("")
            self.set_audio_position(self.audio_position)
            return
        total_duration = self.play_timeline[-1]
        current_time = self.play_timeline[self.current_frame]

        self.frame_var.set(
            self.tr(
                "frame_counter",
                current=self.current_frame + 1,
                total=self.info.frame_count,
            )
        )
        self.time_var.set(
            f"{format_time(current_time)} / {format_time(total_duration)}"
        )

    def timeline_press(self, _event) -> None:
        self.dragging_timeline = True

    def seek_frame(self, frame, *, synchronize_audio=False) -> None:
        if not self.info or self.rgb_map is None:
            return
        self.show_frame(frame)
        if self.playing:
            self.play_start_frame = self.current_frame
            if synchronize_audio:
                self.start_audio(self.play_timeline[self.current_frame])
            self.play_start_time = time.perf_counter()

    def set_audio_position(self, position):
        self.audio_position = max(0, min(position, self.audio_duration))
        if not self.dragging_timeline:
            self.timeline_var.set(self.audio_position)
        self.time_var.set(f"{format_time(self.audio_position)} / {format_time(self.audio_duration)}")

    def seek_position(self, value, synchronize_audio=False):
        if self.info and not self.info.frame_count:
            self.set_audio_position(value)
            if self.playing and synchronize_audio:
                self.audio_start_position = self.audio_position
                self.start_audio(self.audio_position)
                self.play_start_time = time.perf_counter()
        else:
            self.seek_frame(int(round(value)), synchronize_audio=synchronize_audio)

    def timeline_changed(self, value: str) -> None:
        self.seek_position(float(value), synchronize_audio=not self.dragging_timeline)

    def timeline_release(self, _event) -> None:
        self.dragging_timeline = False
        self.seek_position(self.timeline_var.get(), synchronize_audio=True)

    def on_fps_changed(self, _event) -> None:
        if self.playing and self.info.frame_count:
            self.play_start_frame = self.current_frame
            self.play_start_time = time.perf_counter()
            self.play_timeline = frame_timeline(self.info)
            self.start_audio(self.play_timeline[self.current_frame])
        self.update_labels()

    def on_canvas_resize(self, _event) -> None:
        if self.resize_job is not None:
            self.after_cancel(self.resize_job)
        if self.current_image is None:
            self.resize_job = self.after(80, lambda: self.show_canvas_message(self.canvas_message_key))
        else:
            self.resize_job = self.after(80, self.render_current)

    def stop_audio_process(self) -> None:
        winsound.PlaySound(None,0)

    def start_audio(self, start_seconds: float) -> None:
        self.stop_audio_process()
        if self.muted or not self.wav_path:
            return
        audio = self.wav_path
        try:
            if start_seconds > 0:
                audio = audio.with_name("seek.wav")
                with wave.open(str(self.wav_path),"rb") as source:
                    position = min(source.getnframes(),int(start_seconds*source.getframerate()))
                    if position == source.getnframes():
                        return
                    source.setpos(position)
                    with wave.open(str(audio),"wb") as target:
                        target.setparams(source.getparams())
                        while data := source.readframes(32768):
                            target.writeframesraw(data)
            winsound.PlaySound(str(audio),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
        except (OSError,RuntimeError,wave.Error):
            self.set_status("audio_player_missing")

    def toggle_mute(self) -> None:
        self.muted = not self.muted
        self.mute_button.configure(
            text=self.tr("unmute") if self.muted else self.tr("mute")
        )
        if self.muted:
            self.stop_audio_process()
        elif self.playing:
            self.start_audio(self.play_timeline[self.current_frame] if self.info.frame_count
                             else self.audio_position)

    def export_audio(self) -> None:
        if not self.wav_path or not self.wav_path.is_file():
            messagebox.showinfo(
                self.tr("no_audio_title"),
                self.tr("no_audio_body"),
            )
            return
        stem = self.info.source.stem if self.info else "psx_str_audio"
        target = filedialog.asksaveasfilename(
            title=self.tr("save_audio"),
            defaultextension=".wav",
            initialfile=f"{stem}_audio.wav",
            filetypes=(("WAV", "*.wav"),),
        )
        if target:
            shutil.copyfile(self.wav_path, target)
            self.set_status("saved_audio", filename=Path(target).name)

    def export_frame(self) -> None:
        if not self.current_image or not self.info:
            messagebox.showinfo(
                self.tr("no_frame_title"),
                self.tr("no_frame_body"),
            )
            return

        target = filedialog.asksaveasfilename(
            title=self.tr("save_frame_title"),
            defaultextension=".png",
            initialfile=f"{self.info.source.stem}_frame_{self.current_frame:06d}.png",
            filetypes=(("PNG", "*.png"),),
        )
        if target:
            self.current_image.save(target)
            self.set_status("saved_frame", filename=Path(target).name)

    def release_decoded_file(self) -> None:
        self.stop_audio_process()
        if self.rgb_map is not None:
            self.rgb_map.close()
            self.rgb_map = None

        if self.rgb_file is not None:
            self.rgb_file.close()
            self.rgb_file = None

        self.rgb_path = None
        self.wav_path = None
        self.info = None
        self.current_image = None
        self.current_photo = None
        self.refresh_info_line()

    def cleanup_temp(self) -> None:
        if self.temp_dir is not None:
            self.temp_dir.cleanup()
            self.temp_dir = None

    def close_app(self) -> None:
        self.decode_token += 1
        self.playing = False
        self.stop_audio_process()
        self.release_decoded_file()
        self.cleanup_temp()
        self.destroy()


# ---------------------------------------------------------------------------
# PSX STR XA conversion layer
#
# The viewer/decoder above is an independent implementation. Encoding to an
# official Sony-style STR stream uses an optional zlib-licensed encoder backend
# discovered beside this script or installed from its public release page.
# ---------------------------------------------------------------------------

STUDIO_TRANSLATIONS = {
    "ar": {
        "audio_only": "هذا الملف يحتوي على صوت فقط. اختر المسار من إعدادات الصوت في قائمة المزيد.",
        "app_title": "PSX STR XA",
        "export_video": "تصدير فيديو",
        "create_str": "STR إنشاء",
        "encoder_ready": "المشفّر جاهز",
        "encoder_missing": "STR تثبيت مشفّر",
        "export_video_title": " إلى فيديو STR تصدير",
        "create_str_title": "STR تحويل فيديو إلى",
        "source_video": "ملف الفيديو:",
        "browse": "اختيار",
        "output_structure": "STR بنية:",
        "codec": "إصدار MDEC:",
        "resolution": "الدقة:",
        "frame_rate": "معدل الإطارات:",
        "disc_speed": "سرعة القرص:",
        "audio_rate": "تردد XA:",
        "audio_bits": "عمق XA:",
        "audio_channels": "قنوات XA:",
        "file_number": "File Number:",
        "channel_number": "Channel Number:",
        "preserve_aspect": "حفظ نسبة العرض",
        "encode": "بدء التحويل",
        "cancel": "إلغاء",
        "use_loaded_profile": "نسخ إعدادات STR المفتوح",
        "input_missing": "اختر ملف فيديو أولاً.",
        "encoder_required_title": "مشفّر STR غير موجود",
        "encoder_required_body": "اضغط زر تثبيت مشفّر STR أو ضع psxavenc.exe داخل مجلد tools بجانب السكربت.",
        "installing_encoder": "جارٍ تنزيل وتثبيت نواة ترميز STR...",
        "encoder_installed": "تم تثبيت نواة ترميز STR.",
        "encoder_install_failed": "فشل تثبيت نواة الترميز.",
        "exporting_media": "جارٍ تصدير الفيديو إلى {format}...",
        "media_exported": "تم تصدير الفيديو: {filename}",
        "media_export_failed": "فشل تصدير الفيديو.",
        "encoding_str": "جارٍ ترميز الفيديو إلى STR رسمي...",
        "str_encoded": "تم إنشاء STR: {filename}",
        "str_encode_failed": "فشل إنشاء STR.",
        "validation_ok": "تم فحص الناتج: {width}×{height}، {frames} إطار، MDEC v{version}، قطاعات {sector_size} بايت.",
        "backend_download_question": "هل تريد تنزيل نواة الترميز المفتوحة تلقائيًا؟",
        "backend_not_found_asset": "لم يتم العثور على نسخة Windows مناسبة في الإصدار المنشور.",
        "backend_invalid": "تعذر تشغيل المشفّر. اختر psxavenc.exe من مجلد bin مع إبقاء ملفات DLL بجانبه.",
        "official_2352": "STRCD رسمي 2352 مع صوت XA",
        "official_2336": "STR رسمي 2336 مع صوت XA",
        "video_only_2048": "STRV 2048 فيديو فقط",
        "media_files": "ملفات الفيديو والصوت",
        "all_files": "كل الملفات",
        "format_mp4": "MP4، متوافق مع ويندوز",
        "format_avi": "AVI",
        "format_mkv": "MKV",
        "format_mov": "MOV",
        "format_webm": "WebM",
        "format_wmv": "WMV",
        "format_gif": "GIF بدون صوت",
        "format_pngseq": "مجلد صور PNG",
        "select_export_format": "اختر صيغة التصدير:",
        "select_folder": "اختيار مجلد",
        "png_exported": "تم تصدير {count} صورة PNG.",
        "invalid_number": "تحقق من القيم الرقمية المدخلة.",
        "backend_license": "نواة الترميز مبنية على مشروع psxavenc المرخص برخصة zlib. الواجهة ومنطق العمل خاصان بهذه الأداة.",
    },
    "en": {
        "app_title": "PSX STR XA",
        "export_video": "Export Video",
        "create_str": "Create STR",
        "encoder_ready": "Encoder Ready",
        "encoder_missing": "Install STR Encoder",
        "export_video_title": "Export STR to Video",
        "create_str_title": "Convert Video to STR",
        "source_video": "Source video:",
        "browse": "Browse",
        "output_structure": "STR structure:",
        "codec": "MDEC version:",
        "resolution": "Resolution:",
        "frame_rate": "Frame rate:",
        "disc_speed": "Disc speed:",
        "audio_rate": "XA sample rate:",
        "audio_bits": "XA bit depth:",
        "audio_channels": "XA channels:",
        "file_number": "File number:",
        "channel_number": "Channel number:",
        "preserve_aspect": "Preserve aspect ratio",
        "encode": "Start Encoding",
        "cancel": "Cancel",
        "use_loaded_profile": "Copy loaded STR settings",
        "input_missing": "Select a source video first.",
        "encoder_required_title": "STR Encoder Missing",
        "encoder_required_body": "Install the STR encoder or put psxavenc.exe in a tools folder beside the script.",
        "installing_encoder": "Downloading and installing the STR encoder core...",
        "encoder_installed": "The STR encoder core was installed.",
        "encoder_install_failed": "Failed to install the encoder core.",
        "exporting_media": "Exporting video to {format}...",
        "media_exported": "Video exported: {filename}",
        "media_export_failed": "Video export failed.",
        "encoding_str": "Encoding video to an official STR stream...",
        "str_encoded": "STR created: {filename}",
        "str_encode_failed": "STR encoding failed.",
        "validation_ok": "Output validated: {width}×{height}, {frames} frames, MDEC v{version}, {sector_size}-byte sectors.",
        "backend_download_question": "Download the open-source encoding core automatically?",
        "backend_not_found_asset": "No suitable Windows build was found in the published release.",
        "backend_invalid": "The encoder failed to start. Select psxavenc.exe from its bin folder and keep its DLL files beside it.",
        "official_2352": "Official STRCD 2352 with XA audio",
        "official_2336": "Official STR 2336 with XA audio",
        "video_only_2048": "STRV 2048 video only",
        "media_files": "Media files",
        "all_files": "All files",
        "format_mp4": "MP4, Windows compatible",
        "format_avi": "AVI",
        "format_mkv": "MKV",
        "format_mov": "MOV",
        "format_webm": "WebM",
        "format_wmv": "WMV",
        "format_gif": "GIF without audio",
        "format_pngseq": "PNG image folder",
        "select_export_format": "Select export format:",
        "select_folder": "Select Folder",
        "png_exported": "Exported {count} PNG images.",
        "invalid_number": "Check the numeric values.",
        "backend_license": "The encoding core is based on zlib-licensed psxavenc. The interface and workflow logic are specific to this tool.",
    },
}

for _lang, _items in STUDIO_TRANSLATIONS.items():
    TRANSLATIONS[_lang].update(_items)

EXPORT_FORMATS = {
    "mp4": {"extension": ".mp4", "label_key": "format_mp4"},
    "mov": {"extension": ".mov", "label_key": "format_mov"},
    "gif": {"extension": ".gif", "label_key": "format_gif"},
    "avi": {"extension": ".avi", "label_key": "format_avi"},
    "pngseq": {"extension": "", "label_key": "format_pngseq"},
    "bmpseq": {"extension": "", "label_key": "format_bmpseq"},
}


class STRStudioApp(STRPreviewApp):
    def __init__(self, initial_file: str | None = None, initial_language: str = "en") -> None:
        super().__init__(initial_file, initial_language)
        self.apply_language()

    def _build_ui(self) -> None:
        super()._build_ui()
        self.video_export_button = ttk.Button(
            self.toolbar_actions, command=self.export_media_dialog,
            style="Primary.TButton",
        )
        self.create_str_button = ttk.Button(
            self.toolbar_actions, command=self.create_str_dialog,
            style="Accent.TButton",
        )

    def apply_language(self) -> None:
        super().apply_language()
        self.title(self.tr("app_title"))
        self.header_title.configure(text=self.tr("app_title"))
        self.video_export_button.configure(text=f"⇩  {self.tr('export_video')}")
        self.create_str_button.configure(text=f"⇧  {self.tr('create_str')}")
        self._apply_direction()

    def _apply_direction(self) -> None:
        super()._apply_direction()
        for widget in self.toolbar_actions.winfo_children():
            widget.pack_forget()

        is_rtl = self.language == "ar"
        side = "right" if is_rtl else "left"

        for button in (
            self.open_button, self.play_button, self.pause_button, self.stop_button
        ):
            button.pack(side=side, padx=2)

        self.action_separator_media.pack(side=side, fill="y", padx=7, pady=3)
        self.video_export_button.pack(side=side, padx=2)
        self.create_str_button.pack(side=side, padx=2)

        self.action_separator_tools.pack(side=side, fill="y", padx=7, pady=3)
        for button in (
            self.export_button, self.audio_export_button, self.mute_button, self.xa_button
        ):
            button.pack(side=side, padx=2)

    def process_worker_results(self) -> None:
        try:
            while True:
                result = self.worker_results.get_nowait()
                kind = result[0]
                if kind == "success":
                    _, token, info, temp_dir, rgb_path, wav_path, repaired = result
                    self.finish_prepare(info, temp_dir, rgb_path, wav_path, token, repaired)
                elif kind == "first_frame":
                    self.show_early_frame(*result[1:])
                elif kind == "error":
                    _, token, error = result
                    self.prepare_failed(error, token)
                elif kind == "media_done":
                    _, target = result
                    self.progress.stop()
                    self.set_status("media_exported", filename=Path(target).name)
                    messagebox.showinfo(self.tr("export_video_title"), self.tr("media_exported", filename=Path(target).name))
                elif kind == "media_error":
                    _, error = result
                    self.progress.stop()
                    self.set_status("media_export_failed")
                    messagebox.showerror(self.tr("export_video_title"), str(error))
                elif kind == "png_done":
                    _, count, folder = result
                    self.progress.stop()
                    messagebox.showinfo(self.tr("export_video_title"), self.tr("png_exported", count=count))
                elif kind == "str_done":
                    _, target, validated = result
                    self.progress.stop()
                    self.set_status("str_encoded", filename=Path(target).name)
                    message = self.tr("str_encoded", filename=Path(target).name)
                    if validated is not None:
                        message += "\n\n" + self.tr(
                            "validation_ok",
                            width=validated.width,
                            height=validated.height,
                            frames=validated.frame_count,
                            version=validated.bitstream_version,
                            sector_size=validated.sector_size,
                        )
                    messagebox.showinfo(self.tr("create_str_title"), message)
                elif kind == "str_error":
                    _, error = result
                    self.progress.stop()
                    self.set_status("str_encode_failed")
                    messagebox.showerror(self.tr("create_str_title"), str(error))
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(50, self.process_worker_results)

    def export_media_dialog(self) -> None:
        if not self.info or not self.rgb_path:
            messagebox.showinfo(self.tr("no_frame_title"), self.tr("no_frame_body"))
            return
        dialog = tk.Toplevel(self)
        dialog.title(self.tr("export_video_title"))
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        frame = ttk.Frame(dialog, padding=14)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=self.tr("select_export_format")).grid(row=0, column=0, sticky="e" if self.language == "ar" else "w", pady=(0, 8))
        label_to_key = {self.tr(item["label_key"]): key for key, item in EXPORT_FORMATS.items()}
        format_var = tk.StringVar(value=next(iter(label_to_key)))
        box = ttk.Combobox(frame, state="readonly", width=34, textvariable=format_var, values=tuple(label_to_key))
        box.grid(row=1, column=0, columnspan=2, sticky="ew")

        def start_export() -> None:
            format_key = label_to_key[format_var.get()]
            dialog.destroy()
            self.start_media_export(format_key)

        ttk.Button(frame, text=self.tr("export_video"), command=start_export).grid(row=2, column=0, pady=(12, 0), padx=4)
        ttk.Button(frame, text=self.tr("cancel"), command=dialog.destroy).grid(row=2, column=1, pady=(12, 0), padx=4)

    def start_media_export(self, format_key: str) -> None:
        if not self.info or not self.rgb_path:
            return
        if format_key in ("pngseq", "bmpseq"):
            folder = filedialog.askdirectory(title=self.tr("select_folder"))
            if not folder:
                return
            self.progress.start(10)
            extension = "png" if format_key == "pngseq" else "bmp"
            self.set_status("exporting_media", format=extension.upper())
            threading.Thread(target=self._export_frames_worker, args=(Path(folder), extension), daemon=True).start()
            return
        item = EXPORT_FORMATS[format_key]
        target = filedialog.asksaveasfilename(
            title=self.tr("export_video_title"),
            defaultextension=item["extension"],
            initialfile=f"{Path(self.current_file_name or self.info.source.name).stem}{item['extension']}",
            filetypes=((self.tr(item["label_key"]), f"*{item['extension']}"), (self.tr("all_files"), "*.*")),
        )
        if not target:
            return
        self.progress.start(10)
        self.set_status("exporting_media", format=format_key.upper())
        threading.Thread(target=self._export_media_worker, args=(format_key, Path(target)), daemon=True).start()

    def _export_media_worker(self, format_key: str, target: Path) -> None:
        try:
            info,path,audio = self.info,self.rgb_path,self.wav_path
            assert info is not None and path is not None
            if format_key == "gif":
                write_gif(target, path, info.width, info.height, info.frame_count, info.fps)
            elif format_key == "mp4":
                write_mp4(target, path, info.width, info.height, info.frame_count, info.fps)
            elif format_key == "mov":
                write_mov(target, path, info.width, info.height, info.frame_count, info.fps)
            else:
                write_avi(target,path,audio,info.width,info.height,info.frame_count,info.fps)
            self.worker_results.put(("media_done", target))
        except Exception as exc:
            self.worker_results.put(("media_error", exc))

    def _export_frames_worker(self, folder: Path, extension: str) -> None:
        try:
            info, path = self.info, self.rgb_path
            assert info is not None and path is not None
            folder.mkdir(parents=True, exist_ok=True)
            count = 0
            size = info.width*info.height*3
            with path.open("rb") as stream:
                while pixels := stream.read(size):
                    if len(pixels)!=size:
                        raise ValueError("Incomplete RGB frame")
                    count += 1
                    Image.frombytes("RGB",(info.width,info.height),pixels).save(
                        folder/f"{Path(self.current_file_name or info.source.name).stem}_{count:06d}.{extension}")
            self.worker_results.put(("png_done", count, folder))
        except Exception as exc:
            self.worker_results.put(("media_error", exc))

    def repack_str_dialog(self, frame_folder=None, audio_only=False) -> None:
        ar = self.language == "ar"
        title = "إعادة تركيب STR" if ar else "Repack STR"
        selected = self.selected_disc_scene()
        original = None
        if audio_only:
            title = "ريباك الصوت" if ar else "Repack audio"
        if selected and isinstance(selected[1], XATrack):
            path, track = selected
            title = "استبدال مسار XA" if ar else "Replace XA track"
            donor = filedialog.askopenfilename(parent=self, title=title, filetypes=(("WAV / XA / XAS", "*.wav *.xa *.xas"),))
            if donor:
                target = filedialog.asksaveasfilename(
                    parent=self, title=title, defaultextension=path.suffix,
                    initialfile=f"{path.stem}-repacked{path.suffix}")
                if target:
                    self.run_scene_operation(self.audio_repack_button if audio_only else self.scene_repack, title, target,
                        lambda: repack_audio_file(path, Path(donor), Path(target), track))
            return
        if selected is None:
            original = str(self.info.source) if self.info else filedialog.askopenfilename(
                parent=self, title="اختر الفيديو الأصلي" if ar else "Original STR")
            if not original:
                return
        name = Path(selected[1].name if selected else original)
        if frame_folder is None:
            donor = filedialog.askopenfilename(
                parent=self, title="اختر الملف البديل" if ar else "Choose replacement file",
                filetypes=(("WAV / XA / XAS", "*.wav *.xa *.xas"),) if audio_only else
                          (("STR / MP4 / AVI / MOV / GIF / PNG / BMP", "*.str *.strv *.mp4 *.avi *.mov *.gif *.png *.bmp"),))
            if not donor:
                return
            donor_path = Path(donor)
        else:
            donor_path = Path(frame_folder)
        donor_suffix = donor_path.suffix.casefold()
        frame_index = self.current_frame if self.info else 0
        archive_suffix = (selected[0].suffix if selected and isinstance(selected[1], ArchiveMovie) else None)
        suffix = archive_suffix or name.suffix or ".str"
        output_stem = selected[0].stem if archive_suffix else name.stem
        types = [(("أرشيف اللعبة" if ar else "Game archive"), f"*{archive_suffix}")] if archive_suffix else []
        types.append(("STR", f"*{name.suffix or '.str'}"))
        target = filedialog.asksaveasfilename(
            parent=self, title=title, defaultextension=suffix,
            initialfile=output_stem + "-repacked" + suffix, filetypes=types)
        if not target:
            return

        audio_track = self.audio_track
        embedded_index = self.embedded_xa_box.current()
        if 0 <= embedded_index < len(self.embedded_xa_tracks):
            audio_track = self.embedded_xa_tracks[embedded_index]
        elif self.info and self.info.audio_clips:
            audio_track = next((clip for clip in self.info.audio_clips
                                if clip.indices == self.info.audio_sector_indices), audio_track)
        elif self.info and self.info.audio_sector_indices:
            audio_track = (self.info.audio_file_number, self.info.audio_channel_number, self.info.audio_coding)

        def repack(source, destination):
            if frame_folder is not None or donor_suffix in (".avi", ".gif", ".mov", ".mp4"):
                repack_native_video(source, donor_path, destination)
            elif donor_suffix in (".png", ".bmp"):
                replace_frame_file(source, donor_path, destination, frame_index)
            elif audio_only or donor_suffix == ".wav":
                repack_audio_file(source, donor_path, destination, audio_track)
            else:
                repack_file(source, donor_path, destination)

        def operation():
            destination = Path(target)
            if selected is None:
                repack(Path(original), destination)
                return
            with tempfile.TemporaryDirectory(prefix="psx_str_repack_") as folder:
                source = Path(folder) / ("original" + (name.suffix or ".str"))
                extract_container_movie(*selected, source)
                if archive_suffix and destination.suffix.casefold() == archive_suffix.casefold():
                    edited = Path(folder) / "repacked.str"
                    repack(source, edited)
                    rebuild_archive(*selected, edited, destination)
                else:
                    repack(source, destination)

        button = self.audio_repack_button if audio_only else (
            self.scene_repack if selected else self.repack_button)
        self.run_scene_operation(button, title, target, operation)

    def repack_frame_folder(self):
        title = "اختر مجلد الإطارات البديلة" if self.language == "ar" else "Choose replacement frames folder"
        folder = filedialog.askdirectory(parent=self, title=title)
        if folder:
            self.repack_str_dialog(frame_folder=folder)

    def create_str_dialog(self) -> None:
        ar = self.language=="ar"
        title = "إنشاء فيديو STR" if ar else "Create STR video"
        folder = filedialog.askdirectory(parent=self,title="مجلد إطارات PNG" if ar else "PNG frames folder")
        if not folder:
            return
        dialog = tk.Toplevel(self)
        dialog.title(title)
        dialog.transient(self)
        dialog.grab_set()
        form = ttk.Frame(dialog,padding=16)
        form.pack(fill="both",expand=True)
        fps = tk.StringVar(value=f"{self.info.fps:g}" if self.info else "15")
        version = tk.StringVar(value="2")
        sector = tk.StringVar(value="2352")
        speed = tk.StringVar(value="2")
        bits = tk.StringVar(value="4")
        audio = tk.StringVar()
        fields = [
            ("معدل الإطارات" if ar else "Frame rate",fps,()),
            ("إصدار MDEC" if ar else "MDEC version",version,("2","3")),
            ("حجم القطاع" if ar else "Sector size",sector,("2352","2336","2048")),
            ("سرعة القرص" if ar else "CD speed",speed,("2","1")),
            ("عمق صوت XA" if ar else "XA bit depth",bits,("4","8")),
        ]
        for row,(label,value,options) in enumerate(fields):
            ttk.Label(form,text=label).grid(row=row,column=0,sticky="e",padx=5,pady=3)
            widget = ttk.Combobox(form,textvariable=value,values=options,state="readonly") if options else ttk.Entry(form,textvariable=value)
            widget.grid(row=row,column=1,sticky="ew",padx=5)
        def choose_audio():
            selected=filedialog.askopenfilename(parent=dialog,filetypes=[("PCM WAV","*.wav")])
            if selected:
                audio.set(selected)
        ttk.Button(form,text="صوت WAV اختياري" if ar else "Optional WAV audio",
                   command=choose_audio).grid(row=5,column=0,padx=5,pady=6)
        ttk.Entry(form,textvariable=audio,width=30).grid(row=5,column=1,sticky="ew",padx=5)
        def submit():
            target = filedialog.asksaveasfilename(parent=dialog,defaultextension=".str",
                                                  initialfile=Path(folder).name+".str")
            if not target:
                return
            options = (Path(folder),Path(target),fps.get(),int(version.get()),int(sector.get()),
                       Path(audio.get()) if audio.get() else None,int(bits.get()),int(speed.get()))
            dialog.destroy()
            self.progress.start(10)
            self.set_status("encoding_str")
            threading.Thread(target=self._native_create_worker,args=(options,),daemon=True).start()
        ttk.Button(form,text="إنشاء" if ar else "Create",command=submit).grid(row=6,column=1,sticky="e",pady=6)

    def _native_create_worker(self, options):
        try:
            create_str(*options)
            target=options[1]
            self.worker_results.put(("str_done",target,analyze_stream(target)))
        except Exception as error:
            self.worker_results.put(("str_error",error))


_GUIDED_TRANSLATIONS = {
    "en": {
        "format_bmpseq": "BMP frames folder",
        "audio_only": "XA audio only. Use More → Audio settings to select a track.",
        "app_title": "PSX STR XA",
        "app_subtitle": "Preview, export and create PlayStation STR videos",
        "workspace": "Workspace",
        "start_here": "Start here",
        "step_open_title": "Open a video",
        "step_open_desc": "Preview a video or browse the scenes on a disc image.",
        "step_export_title": "Export video",
        "step_export_desc": "Export AVI video or a sequence of PNG frames.",
        "step_create_title": "Create a video",
        "step_create_desc": "Build a STR from PNG frames and optional WAV audio.",
        "quick_tools": "Quick tools",
        "advanced_tools": "Advanced",
        "current_file": "Current file",
        "nothing_open": "No file selected",
        "preview": "Video preview",
        "detected_settings": "Detected settings",
        "resolution_chip": "Resolution",
        "fps_chip": "Frame rate",
        "mdec_chip": "MDEC",
        "audio_chip": "Audio",
        "sector_chip": "Sectors",
        "playback": "Playback",
        "zoom_short": "Zoom",
        "status": "Status",


        "encoder_ready_short": "STR encoder ready",
        "encoder_missing_short": "STR encoder not installed",
        "open_help": "Choose a .STR, .STRV, .BIN or .DAT file",
        "export_help": "Open a STR file first, then choose an output format",
        "create_help": "Choose MP4, AVI, MKV, MOV, WebM or another video",
        "save_frame_short": "Save frame",
        "save_audio_short": "Save audio",
        "xa_settings_short": "XA settings",
        "install_encoder_short": "Install encoder",
        "first_frame_short": "First",
        "previous_frame_short": "Previous",
        "next_frame_short": "Next",
        "mute_short": "Mute",
        "unmute_short": "Sound",
        "language_short": "Language",
        "auto_detected": "Auto detected",
        "developer_rights": "Development : SKZEZO",
    },
    "ar": {
        "format_bmpseq": "مجلد إطارات BMP",
        "audio_only": "هذا الملف يحتوي على صوت فقط. اختر المسار من إعدادات الصوت في قائمة المزيد.",
        "app_title": "PSX STR XA",
        "app_subtitle": "استعراض وتصدير وإنشاء فيديوهات PlayStation STR",
        "workspace": "مساحة العمل",
        "start_here": "ابدأ من هنا",
        "step_open_title": "فتح فيديو",
        "step_open_desc": "عاين فيديو أو استعرض مشاهد قرص اللعبة.",
        "step_export_title": "تصدير الفيديو",
        "step_export_desc": "صدّر الفيديو أو احفظ إطاراته كصور.",
        "step_create_title": "إنشاء فيديو",
        "step_create_desc": "أنشئ فيديو من مجلد صور وأضف ملف صوت اختياريًا.",
        "quick_tools": "أدوات سريعة",
        "advanced_tools": "إعدادات متقدمة",
        "current_file": "الملف الحالي",
        "nothing_open": "لم يتم اختيار ملف",
        "preview": "معاينة الفيديو",
        "detected_settings": "الإعدادات المكتشفة",
        "resolution_chip": "الدقة",
        "fps_chip": "الفريمات",
        "mdec_chip": "MDEC",
        "audio_chip": "الصوت",
        "sector_chip": "القطاعات",
        "playback": "التحكم بالتشغيل",
        "zoom_short": "التكبير",
        "status": "الحالة",


        "encoder_ready_short": "مشفّر STR جاهز",
        "encoder_missing_short": "مشفّر STR غير مثبت",
        "open_help": "اختر ملف STR أو STRV أو BIN أو DAT",
        "export_help": "افتح ملف STR أولًا ثم اختر صيغة التصدير",
        "create_help": "اختر MP4 أو AVI أو MKV أو MOV أو WebM أو غيرها",
        "save_frame_short": "حفظ فريم",
        "save_audio_short": "حفظ الصوت",
        "xa_settings_short": "إعدادات XA",
        "install_encoder_short": "تثبيت المشفّر",
        "first_frame_short": "الأول",
        "previous_frame_short": "السابق",
        "next_frame_short": "التالي",
        "mute_short": "كتم",
        "unmute_short": "الصوت",
        "language_short": "اللغة",
        "auto_detected": "مكتشف تلقائيًا",
        "developer_rights": "SKZEZO : تطوير",
    },
}
for _language, _values in _GUIDED_TRANSLATIONS.items():
    TRANSLATIONS[_language].update(_values)


class STRStudioGuidedApp(STRStudioApp):
    """Task-oriented interface that keeps the v1.0 media engine unchanged."""

    def __init__(self, initial_file: str | None = None, initial_language: str = "en") -> None:
        super().__init__(initial_file, initial_language)
        self.geometry("1040x700")
        self.minsize(840, 590)

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        self.option_add("*Font", ("Segoe UI", 10))
        self.option_add("*TCombobox*Listbox.font", ("Segoe UI", 10))

        colors = {
            "root": "#080D18",
            "header": "#0D1526",
            "sidebar": "#0D1628",
            "card": "#121D31",
            "surface": "#17243B",
            "surface2": "#1C2B45",
            "text": "#F8FAFC",
            "muted": "#93A4BD",
            "line": "#263754",
            "blue": "#2F6FED",
            "blue_hover": "#4382F4",
            "green": "#139B72",
            "green_hover": "#18AF82",
            "purple": "#7A52E8",
            "purple_hover": "#8B67EC",
            "amber": "#B87512",
            "amber_hover": "#CD8A22",
        }
        self._ui_colors = colors
        self.configure(bg=colors["root"])

        style.configure("Root.TFrame", background=colors["root"])
        style.configure("Header.TFrame", background=colors["header"])
        style.configure("Sidebar.TFrame", background=colors["sidebar"])
        style.configure("Card.TFrame", background=colors["card"])
        style.configure("Surface.TFrame", background=colors["surface"])
        style.configure("Chip.TFrame", background=colors["surface2"])

        style.configure(
            "Brand.TLabel", background=colors["header"], foreground=colors["text"],
            font=("Segoe UI Semibold", 19),
        )
        style.configure(
            "Subtitle.TLabel", background=colors["header"], foreground=colors["muted"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "PanelTitle.TLabel", background=colors["sidebar"], foreground=colors["text"],
            font=("Segoe UI Semibold", 12),
        )
        style.configure(
            "CardTitle.TLabel", background=colors["card"], foreground=colors["text"],
            font=("Segoe UI Semibold", 11),
        )
        style.configure(
            "CardText.TLabel", background=colors["card"], foreground=colors["muted"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "Small.TLabel", background=colors["sidebar"], foreground=colors["muted"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "File.TLabel", background=colors["surface"], foreground=colors["text"],
            font=("Segoe UI Semibold", 9),
        )
        style.configure(
            "Status.TLabel", background=colors["card"], foreground="#CED8E7",
            font=("Segoe UI", 9),
        )
        style.configure(
            "Details.TLabel", background=colors["card"], foreground=colors["muted"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "ChipTitle.TLabel", background=colors["surface2"], foreground=colors["muted"],
            font=("Segoe UI", 8),
        )
        style.configure(
            "ChipValue.TLabel", background=colors["surface2"], foreground=colors["text"],
            font=("Segoe UI Semibold", 10),
        )
        style.configure(
            "Footer.TLabel", background=colors["root"], foreground="#71839E",
            font=("Segoe UI Semibold", 9),
        )

        def button_style(name: str, background: str, active: str, font=("Segoe UI Semibold", 10), padding=(12, 9)) -> None:
            style.configure(
                name, background=background, foreground="#FFFFFF", borderwidth=0,
                focusthickness=0, padding=padding, font=font,
            )
            style.map(name, background=[("active", active), ("pressed", background)])

        button_style("Open.Hero.TButton", colors["blue"], colors["blue_hover"], padding=(14, 11))
        button_style("Export.Hero.TButton", colors["green"], colors["green_hover"], padding=(14, 11))
        button_style("Create.Hero.TButton", colors["purple"], colors["purple_hover"], padding=(14, 11))
        button_style("Encoder.TButton", colors["amber"], colors["amber_hover"], font=("Segoe UI Semibold", 9), padding=(10, 8))
        button_style("Play.TButton", colors["blue"], colors["blue_hover"], padding=(15, 8))

        style.configure(
            "Quiet.TButton", background=colors["surface"], foreground="#DDE6F3",
            borderwidth=0, focusthickness=0, padding=(10, 8), font=("Segoe UI", 9),
        )
        style.map(
            "Quiet.TButton",
            background=[("active", colors["surface2"]), ("pressed", "#101B2F")],
        )
        style.configure(
            "Icon.TButton", background=colors["surface"], foreground="#F5F8FC",
            borderwidth=0, focusthickness=0, padding=(10, 7),
            font=("Segoe UI Semibold", 10),
        )
        style.map(
            "Icon.TButton",
            background=[("active", colors["surface2"]), ("pressed", "#101B2F")],
        )
        style.configure(
            "Dark.TCombobox", fieldbackground="#101A2C", background=colors["surface"],
            foreground=colors["text"], arrowcolor="#C8D3E2", bordercolor=colors["line"],
            lightcolor=colors["line"], darkcolor=colors["line"], padding=6,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", "#101A2C"), ("disabled", "#131C2E")],
            foreground=[("readonly", colors["text"]), ("disabled", colors["muted"])],
        )
        style.configure(
            "Timeline.Horizontal.TScale", background=colors["blue"],
            troughcolor=colors["line"], bordercolor=colors["card"],
            sliderlength=20, sliderthickness=18,
            lightcolor=colors["blue"], darkcolor=colors["blue"],
        )
        style.configure(
            "Work.Horizontal.TProgressbar", background=colors["blue"],
            troughcolor=colors["surface"], borderwidth=0,
        )

    def _build_ui(self) -> None:
        colors = self._ui_colors
        self.root_shell = ttk.Frame(self, style="Root.TFrame", padding=12)
        self.root_shell.pack(fill="both", expand=True)

        # Header
        self.header = ttk.Frame(self.root_shell, style="Header.TFrame", padding=(18, 13))
        self.header.pack(fill="x", pady=(0, 10))
        self.header_brand = ttk.Frame(self.header, style="Header.TFrame")
        self.header_tools = ttk.Frame(self.header, style="Header.TFrame")

        self.header_text = ttk.Frame(self.header_brand, style="Header.TFrame")
        self.header_title = ttk.Label(self.header_text, style="Brand.TLabel")
        self.header_subtitle = ttk.Label(self.header_text, style="Subtitle.TLabel")
        self.header_title.pack(fill="x")
        self.header_subtitle.pack(fill="x", pady=(1, 0))

        self.language_label = ttk.Label(self.header_tools, style="Subtitle.TLabel")
        self.language_var = tk.StringVar(value=self.LANGUAGE_NAMES[self.language])
        self.language_box = ttk.Combobox(
            self.header_tools, textvariable=self.language_var, state="readonly", width=10,
            values=(self.LANGUAGE_NAMES["en"], self.LANGUAGE_NAMES["ar"]),
            style="Dark.TCombobox",
        )
        self.language_box.bind("<<ComboboxSelected>>", self.on_language_changed)

        # Body with task sidebar and workspace.
        self.body = ttk.Frame(self.root_shell, style="Root.TFrame")
        self.body.pack(fill="both", expand=True)
        self.sidebar = ttk.Frame(self.body, style="Sidebar.TFrame", padding=12, width=225)
        self.sidebar.pack_propagate(False)
        self.workspace = ttk.Frame(self.body, style="Root.TFrame")

        self.start_title = ttk.Label(self.sidebar, style="PanelTitle.TLabel")
        self.start_title.pack(fill="x", pady=(0, 9))

        actions = (
            ("open_button", self.open_file, "Open.Hero.TButton"),
            ("video_export_button", self.export_media_dialog, "Export.Hero.TButton"),
            ("repack_button", self.repack_str_dialog, "Create.Hero.TButton"),
            ("audio_repack_button", lambda: self.repack_str_dialog(audio_only=True), "Export.Hero.TButton"),
        )
        for name, command, style in actions:
            button = ttk.Button(self.sidebar, command=command, style=style)
            button.pack(fill="x", pady=(0, 6))
            setattr(self, name, button)

        self.tools_button = tk.Menubutton(self.sidebar, bg=colors["surface"], fg=colors["text"],
                                          activebackground=colors["surface2"], activeforeground=colors["text"],
                                          relief="flat", padx=8, pady=6)
        self.tools_button.pack(fill="x", pady=(4, 0))
        self.tools_menu = tk.Menu(self.tools_button, tearoff=False)
        self.tools_button.configure(menu=self.tools_menu)

        # State handles used by the media engine.
        self.folder_button = ttk.Button(self.sidebar)

        self.file_panel = ttk.Frame(self.sidebar, style="Surface.TFrame", padding=11)
        self.file_panel.pack(fill="x", side="bottom", pady=(12, 0))
        self.file_caption = ttk.Label(self.file_panel, style="Small.TLabel")
        self.file_var = tk.StringVar()
        self.file_label = ttk.Label(
            self.file_panel, textvariable=self.file_var, style="File.TLabel",
            wraplength=178,
        )
        self.file_caption.pack(fill="x")
        self.file_label.pack(fill="x", pady=(4, 9))
        # Workspace preview card.
        self.scene_panel = ttk.Frame(self.workspace, style="Card.TFrame", padding=8)
        self.scene_title = ttk.Label(self.scene_panel, style="CardText.TLabel")
        self.scene_box = ttk.Combobox(self.scene_panel, state="readonly", width=17)
        self.scene_box.bind("<<ComboboxSelected>>", self.select_scene)
        self.scene_previous = ttk.Button(self.scene_panel, command=lambda: self.step_scene(-1))
        self.scene_next = ttk.Button(self.scene_panel, command=lambda: self.step_scene(1))
        self.scene_panel.columnconfigure(1, weight=1)
        self.scene_title.grid(row=0, column=0, padx=4)
        self.scene_box.grid(row=0, column=1, padx=4, sticky="ew")
        self.scene_previous.grid(row=0, column=2, padx=2)
        self.scene_next.grid(row=0, column=3, padx=2)
        self.scene_extract = ttk.Button(self.scene_panel, style="Export.Hero.TButton",
                                        command=self.extract_disc_scene)
        self.scene_repack = ttk.Button(self.scene_panel, style="Create.Hero.TButton",
                                       command=self.repack_str_dialog)
        self.scene_extract.grid(row=1, column=0, columnspan=2, padx=4, pady=(6, 0), sticky="ew")
        self.scene_repack.grid(row=1, column=2, columnspan=2, padx=4, pady=(6, 0), sticky="ew")
        self.embedded_xa_tracks = ()
        self.embedded_xa_panel = ttk.Frame(self.scene_panel, style="Card.TFrame")
        self.embedded_xa_panel.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        self.embedded_xa_label = ttk.Label(self.embedded_xa_panel, style="CardText.TLabel")
        self.embedded_xa_label.pack(side="left", padx=4)
        self.embedded_xa_box = ttk.Combobox(self.embedded_xa_panel, state="readonly", width=21,
                                           style="Dark.TCombobox")
        self.embedded_xa_box.pack(side="left", fill="x", expand=True)
        self.embedded_xa_box.bind("<<ComboboxSelected>>", self.select_embedded_xa)
        self.embedded_xa_save = ttk.Button(self.embedded_xa_panel, command=self.export_audio)
        self.embedded_xa_save.pack(side="right", padx=4)
        self.embedded_xa_panel.grid_remove()
        self.preview_card = ttk.Frame(self.workspace, style="Card.TFrame", padding=11)
        self.preview_card.pack(fill="both", expand=True, pady=(0, 9))
        self.preview_header = ttk.Frame(self.preview_card, style="Card.TFrame")
        self.preview_header.pack(fill="x", pady=(0, 8))
        self.preview_title = ttk.Label(self.preview_header, style="CardTitle.TLabel")
        self.preview_title.pack(side="left")
        self.auto_badge = tk.Label(
            self.preview_header, bg="#15375D", fg="#A9D2FF",
            font=("Segoe UI Semibold", 8), padx=8, pady=3,
        )
        self.auto_badge.pack(side="right")

        self.chips = ttk.Frame(self.preview_card, style="Card.TFrame")
        self.chips.pack(fill="x", pady=(0, 8))
        self.resolution_chip = self._make_chip(self.chips)
        self.fps_chip = self._make_chip(self.chips)
        self.mdec_chip = self._make_chip(self.chips)
        self.audio_chip = self._make_chip(self.chips)
        self.sector_chip = self._make_chip(self.chips)

        self.canvas = tk.Canvas(
            self.preview_card, bg="#02060D", highlightthickness=1,
            highlightbackground=colors["line"], relief="flat",
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.on_canvas_resize)

        # Playback strip.
        self.controls_card = ttk.Frame(self.workspace, style="Card.TFrame", padding=(11, 9))
        self.controls_card.pack(fill="x", side="bottom", before=self.preview_card, pady=(0, 9))
        self.timeline_box = ttk.Frame(self.controls_card, style="Card.TFrame", padding=(0, 0, 0, 8))
        self.timeline_box.pack(fill="x")
        self.timeline_var = tk.DoubleVar(value=0)
        self.timeline = ttk.Scale(
            self.timeline_box, from_=0, to=1, variable=self.timeline_var,
            command=self.timeline_changed, style="Timeline.Horizontal.TScale",
        )
        self.timeline.pack(fill="x")
        self.timeline.bind("<ButtonPress-1>", self.scrub_timeline)
        self.timeline.bind("<B1-Motion>", self.scrub_timeline)
        self.timeline.bind("<ButtonRelease-1>", self.timeline_release)

        self.controls = ttk.Frame(self.controls_card, style="Card.TFrame")
        self.controls.pack(fill="x")

        self.play_button = ttk.Button(self.controls, command=lambda: self.pause() if self.playing else self.play(),
                                      style="Play.TButton")
        self.stop_button = ttk.Button(self.controls, command=self.stop, style="Icon.TButton")
        self.mute_button = ttk.Button(self.controls, command=self.toggle_mute, style="Quiet.TButton")

        self.zoom_label = ttk.Label(self.controls, style="CardText.TLabel")
        self.zoom_var = tk.StringVar()
        self.zoom_box = ttk.Combobox(
            self.controls, textvariable=self.zoom_var, state="readonly", width=8,
            style="Dark.TCombobox",
        )
        self.zoom_box.bind("<<ComboboxSelected>>", lambda _event: self.render_current())

        self.fps_var = tk.StringVar(value="15")
        self.fps_box = ttk.Combobox(
            self.controls, textvariable=self.fps_var, state="disabled", width=6,
            values=(), style="Dark.TCombobox",
        )
        self.fps_label = ttk.Label(self.controls, style="CardText.TLabel")
        self.fps_box.bind("<<ComboboxSelected>>", self.on_fps_changed)

        self.playback_info = ttk.Frame(self.controls_card, style="Card.TFrame")
        self.playback_info.pack(fill="x", pady=(5, 0))
        self.frame_var = tk.StringVar()
        self.frame_label = ttk.Label(self.playback_info, textvariable=self.frame_var, style="File.TLabel")
        self.time_var = tk.StringVar(value="00:00.00 / 00:00.00")
        self.time_label = ttk.Label(self.playback_info, textvariable=self.time_var, style="File.TLabel")

        # Status and detailed information.
        self.details_card = ttk.Frame(self.workspace, style="Card.TFrame", padding=(11, 9))
        self.details_card.pack(fill="x", side="bottom", before=self.controls_card)
        self.status_row = ttk.Frame(self.details_card, style="Card.TFrame")
        self.status_row.pack(fill="x")
        self.details_title = ttk.Label(self.status_row, style="CardTitle.TLabel")
        self.status_var = tk.StringVar()
        self.status_label = ttk.Label(self.status_row, textvariable=self.status_var, style="Status.TLabel")
        self.progress = ttk.Progressbar(
            self.status_row, mode="indeterminate", length=150,
            style="Work.Horizontal.TProgressbar",
        )
        self.info_var = tk.StringVar(value="")
        self.info_label = ttk.Label(
            self.details_card, textvariable=self.info_var, style="Details.TLabel",
            wraplength=720, padding=(0, 6, 0, 0),
        )
        self.info_label.pack(fill="x")
        self.info_label.bind("<Configure>", lambda event:
                             self.info_label.configure(wraplength=max(1, event.width - 4)))

        # Visible development-rights footer.
        self.footer_frame = ttk.Frame(self.root_shell, style="Root.TFrame")
        self.footer_frame.pack(fill="x", pady=(8, 0))
        self.developer_rights_label = ttk.Label(
            self.footer_frame,
            style="Footer.TLabel",
        )
        self.developer_rights_label.pack(anchor="center")

    def _make_chip(self, parent):
        frame = ttk.Frame(parent, style="Chip.TFrame", padding=(9, 6))
        frame.pack(side="left", fill="x", expand=True, padx=(0, 6))
        title = ttk.Label(frame, style="ChipTitle.TLabel")
        value_var = tk.StringVar(value="—")
        value = ttk.Label(frame, textvariable=value_var, style="ChipValue.TLabel")
        title.pack(anchor="w")
        value.pack(anchor="w", pady=(1, 0))
        return {"frame": frame, "title": title, "var": value_var, "value": value}

    def apply_language(self) -> None:
        old_zoom = self.zoom_var.get() if hasattr(self, "zoom_var") else ""
        fit_names = {TRANSLATIONS["ar"]["fit"], TRANSLATIONS["en"]["fit"], ""}
        zoom_code = "fit" if old_zoom in fit_names else old_zoom

        self.title(self.tr("app_title"))
        self.header_title.configure(text=self.tr("app_title"))
        self.header_subtitle.configure(text=self.tr("app_subtitle"))
        self.language_label.configure(text=self.tr("language_short"))
        self.language_var.set(self.LANGUAGE_NAMES[self.language])
        self.start_title.configure(text="الفيديو" if self.language == "ar" else "Video")
        self.file_caption.configure(text=self.tr("current_file"))
        self.file_var.set(self.isolate_path(self.current_file_name) if self.current_file_name else self.tr("nothing_open"))

        self.scene_labels()
        arabic = self.language == "ar"
        self.open_button.configure(text="فتح ملف" if arabic else "Open file")
        self.video_export_button.configure(text="تصدير الفيديو" if arabic else "Export video")
        self.repack_button.configure(text="ريباك الفيديو" if arabic else "Repack video")
        self.audio_repack_button.configure(text="ريباك الصوت" if arabic else "Repack audio")
        self.tools_button.configure(text="المزيد" if arabic else "More")
        self.tools_menu.delete(0, "end")
        for arabic_label, english_label, command in (
            ("فتح مجلد", "Open folder", self.open_folder),
            ("إنشاء فيديو", "Create video", self.create_str_dialog),
            ("ريباك من مجلد صور", "Repack from frames folder", self.repack_frame_folder),
            ("حفظ إطار", "Save frame", self.export_frame),
            ("حفظ الصوت", "Save audio", self.export_audio),
            ("إعدادات الصوت", "Audio settings", self.choose_xa_mode),
        ):
            self.tools_menu.add_command(label=arabic_label if arabic else english_label, command=command)

        self.preview_title.configure(text=self.tr("preview"))
        self.auto_badge.configure(text=self.tr("auto_detected"))
        chip_titles = (
            (self.resolution_chip, "resolution_chip"),
            (self.fps_chip, "fps_chip"),
            (self.mdec_chip, "mdec_chip"),
            (self.audio_chip, "audio_chip"),
            (self.sector_chip, "sector_chip"),
        )
        for chip, key in chip_titles:
            chip["title"].configure(text=self.tr(key))

        self.play_button.configure(text="تشغيل أو إيقاف مؤقت" if arabic else "Play or pause")
        self.stop_button.configure(text=self.tr("stop"))
        self.mute_button.configure(text=self.tr("unmute") if self.muted else self.tr("mute"))
        self.zoom_label.configure(text=self.tr("zoom_short"))
        self.fps_label.configure(text=self.tr("fps"))
        self.zoom_box.configure(values=(self.tr("fit"), "1x", "2x", "3x"))
        self.zoom_var.set(self.tr("fit") if zoom_code == "fit" else zoom_code)

        self.details_title.configure(text=self.tr("status"))
        self.developer_rights_label.configure(text=self.tr("developer_rights"))
        self.status_var.set(self.tr(self.status_key, **self.status_params))
        self._apply_direction()
        self.refresh_info_line()
        self.update_labels()
        if self.current_image is None:
            self.show_canvas_message(self.canvas_message_key)
        else:
            self.render_current()

    def scrub_timeline(self, event):
        if not self.info:
            return "break"
        limit = float(self.timeline.cget("to"))
        if limit <= 0:
            return "break"
        left = self.timeline.coords(0)[0]
        right = self.timeline.coords(limit)[0]
        if right <= left:
            return "break"
        self.timeline.focus_set()
        self.dragging_timeline = True
        position = limit * max(0.0, min(1.0, (event.x - left) / (right - left)))
        self.timeline_var.set(position)
        self.seek_position(position)
        return "break"

    def _apply_direction(self) -> None:
        is_rtl = self.language == "ar"
        anchor = "e" if is_rtl else "w"
        justify = "right" if is_rtl else "left"

        for widget in self.header.winfo_children():
            widget.pack_forget()
        for widget in self.header_brand.winfo_children():
            widget.pack_forget()
        for widget in self.header_tools.winfo_children():
            widget.pack_forget()
        for widget in self.body.winfo_children():
            widget.pack_forget()
        for widget in self.controls.winfo_children():
            widget.pack_forget()
        for widget in self.status_row.winfo_children():
            widget.pack_forget()
        for widget in self.preview_header.winfo_children():
            widget.pack_forget()

        main_side = "right" if is_rtl else "left"
        opposite = "left" if is_rtl else "right"

        self.header_brand.pack(side=main_side, fill="x", expand=True)
        self.header_tools.pack(side=opposite)
        self.header_text.pack(side=main_side, fill="x", expand=True)
        self.language_label.pack(side=main_side, padx=(0, 6) if not is_rtl else (6, 0))
        self.language_box.pack(side=main_side)

        self.sidebar.pack(side=main_side, fill="y", padx=(0, 10) if not is_rtl else (10, 0))
        self.workspace.pack(side=opposite, fill="both", expand=True)

        self.preview_title.pack(side=main_side)
        self.auto_badge.pack(side=opposite)

        for widget in (self.play_button, self.stop_button, self.mute_button):
            widget.pack(side=main_side, padx=2)
        self.zoom_box.pack_forget()
        self.zoom_label.pack_forget()
        self.time_label.pack_forget()
        self.frame_label.pack_forget()
        self.time_label.pack(side=opposite)
        self.frame_label.pack(side=main_side)

        self.details_title.pack(side=main_side)
        self.status_label.pack(side=main_side, fill="x", expand=True, padx=(10, 0) if not is_rtl else (0, 10))
        self.progress.pack(side=opposite)

        widgets_to_align = [
            self.header_title, self.header_subtitle, self.start_title,
            self.file_caption, self.file_label, self.preview_title,
            self.details_title, self.status_label, self.info_label,
            self.developer_rights_label,
        ]
        for chip in (self.resolution_chip, self.fps_chip, self.mdec_chip, self.audio_chip, self.sector_chip):
            widgets_to_align.extend((chip["title"], chip["value"]))

        for widget in widgets_to_align:
            try:
                widget.configure(anchor=anchor, justify=justify)
            except tk.TclError:
                pass

        self.developer_rights_label.configure(anchor="center", justify="center")
        self.developer_rights_label.pack_configure(anchor="center")

    def refresh_info_line(self) -> None:
        if not self.info:
            self.info_var.set("")
            for chip in (self.resolution_chip, self.fps_chip, self.mdec_chip, self.audio_chip, self.sector_chip):
                chip["var"].set("—")
            return

        super().refresh_info_line()
        self.resolution_chip["var"].set(f"{self.info.width} × {self.info.height}")
        self.fps_chip["var"].set(f"{self.info.fps:g} FPS")
        self.mdec_chip["var"].set(f"Version {self.info.bitstream_version}")
        self.sector_chip["var"].set(f"{self.info.sector_size} B")
        if self.wav_path:
            channels, rate, bits = xa_audio_properties(self.info.audio_coding)
            if self.language == "ar":
                mode = "ستيريو" if channels == 2 else "أحادي"
                audio_text = f"{mode} · {rate / 1000:g} كيلوهرتز · {bits} بت"
            else:
                audio_text = xa_format_label(self.info.audio_coding)
        else:
            audio_text = self.tr("audio_unavailable")
        self.audio_chip["var"].set(audio_text)
        ar = self.language == "ar"
        info = self.info
        if not info.frame_count:
            self.info_var.set(self.tr("audio_only"))
            return
        audio = ("متاح" if ar else "Available") if self.wav_path else ("غير متاح" if ar else "Unavailable")
        summary = (f"الإطارات {info.frame_count:,}   |   المعدل {info.fps:g} إطار/ث   |   الصوت {audio}"
                   if ar else f"{info.frame_count:,} frames   |   {info.fps:g} FPS   |   Audio {audio}")
        if self.playback_repaired_frames:
            count = self.playback_repaired_frames
            summary += (f"\nإطارات عُوّضت في المعاينة: {count}" if ar else f"\nFrames concealed in preview: {count}")
        summary += f"   |   CD {info.cd_speed}×"
        self.info_var.set(summary)

    def on_language_changed(self, _event=None) -> None:
        selected = self.language_var.get()
        self.language = "ar" if selected == self.LANGUAGE_NAMES["ar"] else "en"
        self.apply_language()


def self_test(path: Path, output_png: Path, language: str = "en") -> None:
    info = analyze_stream(path)

    with tempfile.TemporaryDirectory(prefix="psx_str_test_") as temp:
        temp_root = Path(temp)
        wrapped = temp_root / "test.str"
        raw_rgb = temp_root / "test.rgb"

        decode_str(path,info.sector_size,raw_rgb,(info.width,info.height),special=info.proprietary_video)
        audio_test = temp_root / "audio.wav"
        audio_ok = decode_xa_to_wav(info, audio_test)

        frame_size = info.width * info.height * 3
        with raw_rgb.open("rb") as source:
            first_frame = source.read(frame_size)

        if len(first_frame) != frame_size:
            raise STRPreviewError("first_frame_failed")

        image = Image.frombytes("RGB", (info.width, info.height), first_frame)
        image.save(output_png)

    if language == "ar":
        print(f"الملف: {path.name}")
        print(f"الدقة: {info.width}x{info.height}")
        print(f"الإطارات: {info.frame_count}")
        print(f"إصدار MDEC: {info.bitstream_version}")
        print(f"FPS تلقائي: {info.fps:g}")
        print(f"سرعة القرص: {info.cd_speed}x")
        print(f"XA: {xa_format_label(info.audio_coding, 'ar')}")
        print(f"ثقة التوقيت: {info.timing_confidence * 100:.1f}%")
        print(f"ثقة الصوت: {info.audio_confidence * 100:.1f}%")
        print(f"تم حفظ الإطار الأول: {output_png}")
        print(f"الصوت: {'نعم' if audio_ok else 'لا'}")
    else:
        print(f"File: {path.name}")
        print(f"Resolution: {info.width}x{info.height}")
        print(f"Frames: {info.frame_count}")
        print(f"MDEC version: {info.bitstream_version}")
        print(f"Auto FPS: {info.fps:g}")
        print(f"Disc speed: {info.cd_speed}x")
        print(f"XA: {xa_format_label(info.audio_coding, 'en')}")
        print(f"Timing confidence: {info.timing_confidence * 100:.1f}%")
        print(f"Audio confidence: {info.audio_confidence * 100:.1f}%")
        print(f"Saved first frame: {output_png}")
        print(f"Audio: {'yes' if audio_ok else 'no'}")


def frame_timeline(info: StreamInfo) -> tuple[float, ...]:
    return sector_timeline(tuple(frame.first_sector for frame in info.frames),
                           info.frame_count, info.fps, info.cd_speed,
                           info.timing_source == "average-duration")


def repack_file(original: Path, donor: Path, target: Path) -> None:
    source = original.read_bytes()
    replacement = donor.read_bytes()
    start,end = cdxa_range(source)
    donor_start,donor_end = cdxa_range(replacement)
    if start or donor_start:
        raise ValueError('RIFF/CDXA streams are currently preview-only')
    data = repack_bytes(source,replacement,detect_sector_size(source),
                        detect_sector_size(replacement),fix_sector)
    # Never overwrite an input or existing output.
    with target.open("xb") as output:
        try:
            output.write(data)
        except OSError:
            output.close()
            target.unlink()
            raise


def repack_native_video(original, donor, target):
    info = analyze_stream(original)
    if info.proprietary_video or not info.frame_count:
        raise ValueError("The source must contain standard MDEC video")
    if any((frame.width, frame.height) != (info.width, info.height) for frame in info.frames):
        raise ValueError("The original STR changes resolution mid-stream")
    with tempfile.TemporaryDirectory(prefix="psx_str_media_") as folder:
        raw = Path(folder) / "replacement.rgb"
        if donor.is_dir():
            images = sorted(path for path in donor.iterdir()
                            if path.is_file() and path.suffix.casefold() in {".png", ".bmp"})
            if len(images) != info.frame_count:
                raise ValueError("The image count must match the original STR frame count")
            with raw.open("xb") as output:
                for path in images:
                    with Image.open(path) as image:
                        if image.size != (info.width, info.height):
                            raise ValueError(f"Image dimensions differ: {path.name}")
                        output.write(image.convert("RGB").tobytes())
        elif donor.suffix.casefold() == ".gif":
            read_gif_rgb(donor, raw, info.width, info.height, info.frame_count)
        elif donor.suffix.casefold() == ".mp4":
            read_mp4_rgb(donor, raw, info.width, info.height, info.frame_count)
        elif donor.suffix.casefold() == ".mov":
            read_mov_rgb(donor, raw, info.width, info.height, info.frame_count)
        else:
            read_avi_rgb(donor, raw, info.width, info.height, info.frame_count)
        data = original.read_bytes()
        start, end = cdxa_range(data)
        video = repack_rgb(data[start:end], info.sector_size, raw)
        write_repacked(target, data[:start], video, data[end:])


def replace_xa_sectors(data, info, wav_path):
    if not info.audio_sector_indices or info.sector_size not in (2048, 2336, 2352):
        raise ValueError("The original has no supported CD-XA audio sectors")
    channels, rate, bits = xa_audio_properties(info.audio_coding)
    sector_size = info.sector_size
    offsets = tuple(index * sector_size for index in info.audio_sector_indices)
    groups = tuple(len(audio_payload_from_sector(data[at:at + sector_size], sector_size)) // 128
                   for at in offsets)
    frames_per_group = 28 * (32 // bits) // channels
    with tempfile.TemporaryDirectory(prefix="psx_xa_pcm_") as folder:
        normalized = Path(folder) / "normalized.wav"
        normalize_pcm_wav(wav_path, normalized, channels, rate)
        with wave.open(str(normalized), "rb") as wav:
            if wav.getnframes() > sum(groups) * frames_per_group:
                raise ValueError("Replacement audio exceeds the original XA track capacity")
            encoder = XAAudio(wav, bits, info.cd_speed)
            for offset, count in zip(offsets, groups):
                audio = encoder.sector(count)
                if sector_size == 2048:
                    data[offset:offset + len(audio)] = audio
                else:
                    prefix = b"" if sector_size == 2352 else bytes(16)
                    sector = bytearray(prefix + data[offset:offset + sector_size])
                    sector[24:24 + len(audio)] = audio
                    fix_sector(sector)
                    data[offset:offset + sector_size] = sector[len(prefix):]


def analyze_xa_clip(path, track):
    size = path.stat().st_size
    return StreamInfo(
        source=path, file_size=size, sector_size=track.sector_size,
        sector_count=track.indices[-1] + 1, active_sector_count=track.indices[-1] + 1,
        width=0, height=0, bitstream_version=0, frame_count=0, fps=0.0,
        cd_speed=2, interleave_interval=measured_xa_interval(track.indices),
        interleave_remainder=None, video_sector_indices=(),
        audio_sector_indices=track.indices, audio_coding=track.coding,
        audio_file_number=track.file_number, audio_channel_number=track.channel,
        audio_coding_source="header", timing_source="audio", timing_confidence=1.0,
        audio_confidence=1.0, frames=(), stream_offset=track.stream_offset)


def repack_audio_file(original, donor, target, audio_track=None):
    if donor.suffix.casefold() == ".wav":
        repack_wav_file(original, donor, target, audio_track)
        return
    if donor.suffix.casefold() not in (".xa", ".xas"):
        raise ValueError("Choose WAV, XA or XAS audio")
    tracks = discover_xa(donor)
    key = audio_track.key if isinstance(audio_track, XATrack) else audio_track
    matches = [item for item in tracks if item.key == key]
    if len(tracks) == 1:
        track = tracks[0]
    elif len(matches) == 1:
        track = matches[0]
    else:
        raise ValueError("The replacement bank has multiple clips. Extract the desired clip first.")
    with tempfile.TemporaryDirectory(prefix="psx_xa_donor_") as folder:
        decoded = Path(folder) / "donor.wav"
        info = analyze_xa_clip(donor, track)
        if not decode_xa_to_wav(info, decoded):
            raise ValueError("The replacement XA track is empty")
        repack_wav_file(original, decoded, target, audio_track)


def repack_wav_file(original, wav_path, target, audio_track=None):
    info = (analyze_xa_clip(original, audio_track) if isinstance(audio_track, XATrack)
            else analyze_stream(original, audio_track=audio_track))
    if audio_track and not isinstance(audio_track, XATrack) and audio_track not in info.audio_tracks:
        actual = (info.audio_file_number, info.audio_channel_number, info.audio_coding)
        if actual != audio_track:
            raise ValueError("The original XA track selection changed")
    data = original.read_bytes()
    start, end = cdxa_range(data)
    sectors = bytearray(data[start:end])
    replace_xa_sectors(sectors, info, wav_path)
    write_repacked(target, data[:start], sectors, data[end:])


def write_repacked(target, *parts):
    with target.open("xb") as output:
        try:
            for part in parts:
                output.write(part)
        except OSError:
            output.close()
            target.unlink()
            raise


def replace_frame_file(original, image, target, index):
    base = original.read_bytes()
    with Image.open(image) as source:
        rgb = source.convert("RGB")
        patched = replace_image(base,detect_sector_size(base),index,rgb.tobytes(),rgb.width,rgb.height)
    with target.open("xb") as output:
        output.write(patched)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Bilingual PSX STR XA for previewing, exporting and encoding PlayStation STR streams."
    )
    parser.add_argument("file", nargs="?", help="STR file opened when the GUI starts")
    parser.add_argument(
        "--lang",
        choices=("ar", "en"),
        default="en",
        help="Interface language: en or ar",
    )
    parser.add_argument(
        "--self-test",
        metavar="STR",
        help="Decode the file and save the first frame without opening the GUI",
    )
    parser.add_argument(
        "--output",
        default="str_first_frame.png",
        help="PNG output path used with --self-test",
    )
    parser.add_argument("--repack", nargs=3, metavar=("ORIGINAL", "DONOR", "OUTPUT"),
                        help="Replace MDEC video while preserving original sector timing and XA audio")
    parser.add_argument("--replace-frame", nargs=4, metavar=("STR","PNG","INDEX","OUTPUT"))
    parser.add_argument("--create-str", nargs=2, metavar=("PNG_FOLDER","OUTPUT"))
    parser.add_argument("--fps", default="15")
    parser.add_argument("--mdec-version", type=int, choices=(2,3), default=2)
    parser.add_argument("--sector-size", type=int, choices=(2048,2336,2352), default=2352)
    parser.add_argument("--wav", type=Path)
    parser.add_argument("--xa-bits", type=int, choices=(4,8), default=4)
    parser.add_argument("--cd-speed", type=int, choices=(1,2), default=2)
    args = parser.parse_args()
    if args.create_str:
        create_str(*map(Path,args.create_str),args.fps,args.mdec_version,args.sector_size,
                   args.wav,args.xa_bits,args.cd_speed)
        return
    if args.replace_frame:
        original, image, index, output = args.replace_frame
        replace_frame_file(Path(original),Path(image),Path(output),int(index))
        return
    if args.repack:
        repack_file(*(Path(item) for item in args.repack))
        return

    if args.self_test:
        self_test(Path(args.self_test), Path(args.output), args.lang)
        return

    app = STRStudioGuidedApp(args.file, args.lang)
    app.mainloop()


if __name__ == "__main__":
    main()


