"""音频探测测试。

这些用例守的是「时长不能算错」—— B 的时间轴全靠它。
算错 100ms，五帧累积就是半秒的音画不同步。
"""

import struct

from generation.providers.audio_probe import probe_duration_ms, probe_format


def _make_wav(seconds: float, rate: int = 24000, channels: int = 1, bits: int = 16) -> bytes:
    """构造一个正常 WAV（头里的长度是真实值）。"""
    data_size = int(seconds * rate * channels * bits // 8)
    header = b"RIFF" + struct.pack("<I", 36 + data_size) + b"WAVE"
    header += b"fmt " + struct.pack("<I", 16)
    header += struct.pack("<HHIIHH", 1, channels, rate, rate * channels * bits // 8,
                          channels * bits // 8, bits)
    header += b"data" + struct.pack("<I", data_size)
    return header + b"\x00" * data_size


def _make_streaming_wav(seconds: float, rate: int = 24000) -> bytes:
    """构造流式 WAV：头里的 nframes 是占位值 0x3FFFFFFF。

    这是供应商真实返回的形状，wave 模块读它会得到 12 小时。
    """
    data_size = int(seconds * rate * 2)
    header = b"RIFF" + struct.pack("<I", 0xFFFFFFFF) + b"WAVE"
    header += b"fmt " + struct.pack("<I", 16)
    header += struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    header += b"data" + struct.pack("<I", 0xFFFFFFFF)
    return header + b"\x00" * data_size


def _make_mp3(seconds: float, rate: int = 24000, bitrate: int = 160) -> bytes:
    """构造 MPEG2 Layer III 帧（24kHz 属于 MPEG2）。

    MPEG2 每帧 576 采样，帧长 = 576/8 * bitrate / rate。
    """
    frame_samples = 576
    frame_len = int(frame_samples / 8 * bitrate * 1000 / rate)
    # MPEG2: version bits = 10, layer bits = 01
    # 比特率索引：MPEG2 表 index 14 = 160kbps
    br_index = 14 if bitrate == 160 else 10
    sr_index = {24000: 1, 22050: 0, 16000: 2}[rate]
    frame_header = bytes([
        0xFF,
        0xE0 | (0b10 << 3) | (0b01 << 1),      # sync + MPEG2 + Layer III
        (br_index << 4) | (sr_index << 2),
        0x00,
    ])
    n_frames = int(seconds * rate / frame_samples)
    return frame_header + b"\x00" * (frame_len - 4) + (frame_header + b"\x00" * (frame_len - 4)) * (n_frames - 1)


# ---------------- 格式检测 ----------------

def test_probe_format_wav():
    assert probe_format(_make_wav(1)) == "wav"


def test_probe_format_mp3():
    assert probe_format(_make_mp3(1)) == "mp3"


def test_probe_format_unknown_returns_none():
    assert probe_format(b"not audio at all") is None


# ---------------- WAV 时长 ----------------

def test_wav_duration_normal():
    """正常 WAV：头里的长度可信。"""
    d = probe_duration_ms(_make_wav(2.0))
    assert d is not None
    assert abs(d - 2000) <= 10


def test_wav_duration_streaming_header():
    """流式 WAV：头里是占位值，必须按文件大小算。

    这是真踩过的坑 —— wave 模块读这种文件会返回 44739 秒。
    """
    d = probe_duration_ms(_make_streaming_wav(3.0))
    assert d is not None
    assert abs(d - 3000) <= 50, f"流式 WAV 时长算错了：{d}ms，应约 3000ms"


def test_wav_duration_respects_sample_rate():
    """采样率变了，时长算法也要跟着变。"""
    d24 = probe_duration_ms(_make_wav(1.0, rate=24000))
    d48 = probe_duration_ms(_make_wav(1.0, rate=48000))
    assert abs(d24 - 1000) <= 10
    assert abs(d48 - 1000) <= 10


# ---------------- MP3 时长 ----------------

def test_mp3_duration_mpeg2():
    """24kHz 是 MPEG2，比特率表不能用 MPEG1 的。

    用错表会得到 2 倍时长（MPEG1 index14=320kbps，MPEG2 index14=160kbps）。
    """
    d = probe_duration_ms(_make_mp3(2.0, rate=24000, bitrate=160))
    assert d is not None
    assert abs(d - 2000) <= 100, f"MPEG2 时长算错了：{d}ms，应约 2000ms"


# ---------------- 边界 ----------------

def test_empty_returns_none():
    assert probe_duration_ms(b"") is None


def test_garbage_returns_none():
    assert probe_duration_ms(b"\x00" * 100) is None


def test_truncated_wav_returns_none():
    """只有头没有数据，算不出来就返回 None，不要猜。"""
    full = _make_wav(1.0)
    assert probe_duration_ms(full[:30]) is None
