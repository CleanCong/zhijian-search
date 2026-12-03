"""音频时长探测。

## 为什么必须自己算

实测两家供应商都不返回 duration：

```
qwen3-tts-flash     响应里只有 usage.characters
cosyvoice-v3.5      响应里只有 output.audio.url
```

所以时长只能从音频数据本身推。

## 两个坑

**坑一：流式 WAV 的头是假的**

供应商边生成边写，`nframes` 字段留了占位值 `0x3FFFFFFF`。
用 `wave` 模块读会得到 44739 秒（12 小时）。

    必须按文件大小算，不能信头里的长度。

**坑二：MP3 比特率表按版本分**

24kHz 属于 MPEG2，不是 MPEG1。用错表会得到 2 倍误差：

    MPEG1 index 14 → 320 kbps
    MPEG2 index 14 → 160 kbps

同一段音频，用错表算出来的时长差一倍。

## 只支持的格式

WAV 和 MP3。其他格式返回 None，由调用方决定怎么处理
（不要猜一个数出来，猜错了比没有更糟）。
"""

from __future__ import annotations

import struct

# MP3 比特率表（kbps），按 MPEG 版本和层区分
# 索引 0 = free，15 = bad，都不可用
_BITRATES = {
    # (version_bits, layer_bits) -> 14 个可用档位
    (3, 1): [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],  # MPEG1 L3
    (2, 1): [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],      # MPEG2 L3
    (0, 1): [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],      # MPEG2.5 L3
}

_SAMPLE_RATES = {
    3: [44100, 48000, 32000],   # MPEG1
    2: [22050, 24000, 16000],   # MPEG2
    0: [11025, 12000, 8000],    # MPEG2.5
}

# 每帧采样数（Layer III）
_FRAME_SAMPLES = {3: 1152, 2: 576, 0: 576}


def probe_duration_ms(data: bytes) -> int | None:
    """返回音频真实时长（毫秒）。识别不了返回 None。"""
    if not data:
        return None

    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return _wav_duration_ms(data)
    if data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return _mp3_duration_ms(data)
    return None


def probe_format(data: bytes) -> str | None:
    """按魔数判断真实格式。**不信供应商报的字段。**"""
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data[:3] == b"ID3":
        return "mp3"
    if len(data) > 1 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0:
        return "mp3"
    if data[:4] == b"OggS":
        return "opus"
    if data[:4] == b"fLaC":
        return "flac"
    return None


def _wav_duration_ms(data: bytes) -> int | None:
    """按文件大小算，不信 header 里的 nframes。

    WAV 的 fmt chunk 可能在任意偏移（有的文件前面有 LIST/INFO），
    所以要遍历 chunk 而不是硬编码偏移量。
    """
    try:
        pos = 12
        sample_rate = channels = bits = None
        data_size = None

        while pos + 8 <= len(data):
            chunk_id = data[pos:pos + 4]
            chunk_size = struct.unpack("<I", data[pos + 4:pos + 8])[0]

            if chunk_id == b"fmt ":
                fmt = data[pos + 8:pos + 8 + chunk_size]
                channels = struct.unpack("<H", fmt[2:4])[0]
                sample_rate = struct.unpack("<I", fmt[4:8])[0]
                bits = struct.unpack("<H", fmt[14:16])[0]
            elif chunk_id == b"data":
                # 流式文件的 chunk_size 可能是 0 或占位值，用剩余长度兜底
                declared = chunk_size
                actual = len(data) - (pos + 8)
                data_size = actual if declared in (0, 0xFFFFFFFF) or declared > actual else declared
                break

            pos += 8 + chunk_size
            if chunk_size % 2:
                pos += 1      # RIFF 要求 chunk 2 字节对齐

        if not (sample_rate and channels and bits) or not data_size:
            return None

        bytes_per_sec = sample_rate * channels * (bits // 8)
        if bytes_per_sec <= 0:
            return None
        return int(data_size / bytes_per_sec * 1000)
    except (struct.error, IndexError, ZeroDivisionError):
        return None


def _mp3_duration_ms(data: bytes) -> int | None:
    """找第一个有效帧，按帧累加。

    CBR 可以直接按码率算，但 VBR 必须逐帧累加。
    逐帧累加对两种都成立，只是慢一点 —— 音频不大，值得。
    """
    pos = 0
    if data[:3] == b"ID3":
        if len(data) < 10:
            return None
        # ID3v2 header：10 字节，size 是 4 个 7bit 字节（syncsafe）
        size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) \
             | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        pos = 10 + size
        if pos >= len(data):
            return None

    total_ms = 0.0
    frames = 0

    while pos + 4 <= len(data):
        if data[pos] != 0xFF or (data[pos + 1] & 0xE0) != 0xE0:
            pos += 1
            continue

        b1, b2 = data[pos + 1], data[pos + 2]
        version = (b1 >> 3) & 0x3
        layer = (b1 >> 1) & 0x3
        br_index = (b2 >> 4) & 0xF
        sr_index = (b2 >> 2) & 0x3

        if version == 1 or layer != 1:      # 保留版本 / 非 Layer III
            pos += 1
            continue
        if br_index in (0, 15) or sr_index == 3:
            pos += 1
            continue

        table = _BITRATES.get((version, layer))
        if not table:
            return None
        bitrate = table[br_index] * 1000
        sample_rate = _SAMPLE_RATES[version][sr_index]
        if not bitrate or not sample_rate:
            pos += 1
            continue

        total_ms += _FRAME_SAMPLES[version] / sample_rate * 1000
        frames += 1

        # 按帧长跳，比逐字节扫快得多
        padding = (b2 >> 1) & 0x1
        frame_len = int(_FRAME_SAMPLES[version] / 8 * bitrate / sample_rate) + padding
        if frame_len <= 4:
            pos += 1
        else:
            pos += frame_len

    if frames == 0:
        return None
    return int(total_ms)
