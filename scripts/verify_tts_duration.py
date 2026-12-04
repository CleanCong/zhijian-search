"""真实 TTS 音频的时长交叉验证。

## 为什么单独一个脚本

自动测试里的 `test_mp3_duration_matches_mutagen` 用的是构造的 MP3，
只能证明「解析逻辑对合成数据有效」。

真实供应商音频会有 ID3 标签、可能的编码器差异、CBR/VBR 差别 ——
这些只有真的调一次才能验证。

所以这里做两件事：
    1. 调真实 API 生成音频
    2. 用 mutagen（独立实现）和我们的解析器对比

## 为什么不放进 pytest

需要网络和 API key，放进 CI 会让测试不稳定。
要跑：`python scripts/verify_tts_duration.py`

## 判定标准

差异 ≤ 20ms。超过说明解析有问题，或者供应商返回了非常规编码。
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

TOLERANCE_MS = 20

CASES = [
    (
        "短句",
        "机翼之所以能产生升力，是因为空气流过上下表面的速度不同。",
    ),
    (
        "中段",
        "机翼之所以能产生升力，是因为空气流过上下表面的速度不同。"
        "上表面流速快、压强低，下表面流速慢、压强高，这个压力差把飞机托了起来。"
        "这就是伯努利原理在飞行中最常见的应用，但需要注意它并不是完整的解释。",
    ),
    (
        "长文",
        "你有没有想过，为什么飞机那么重，却能飞起来？这个问题的答案，藏在空气流动的方式里。"
        "当机翼划过空气时，空气被分成上下两股。上表面的空气走得更快，下表面的空气走得更慢。"
        "按照伯努利原理，流速快的地方压强低，流速慢的地方压强高。于是机翼下方的高压，就把飞机往上推。"
        "但这只是故事的一半。牛顿第三定律同样在起作用：机翼把空气往下压，空气就把机翼往上推。"
        "真实的升力，是这两者共同作用的结果。这也解释了为什么飞机起飞时需要那么长的跑道——"
        "速度不够，压力差和气流偏转都不足以托起机身。",
    ),
]


def load_env() -> None:
    env = Path(__file__).resolve().parent.parent / "backend" / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def main() -> int:
    load_env()

    try:
        from mutagen.mp3 import MP3
    except ImportError:
        print("需要 mutagen：python -m pip install mutagen")
        return 1

    from generation.providers import TTSOptions, get_provider, probe_duration_ms

    provider = get_provider()
    if not provider.is_configured():
        print("供应商未配置，检查 backend/.env 里的 DASHSCOPE_API_KEY")
        return 1

    voice = os.environ.get("TTS_VOICE_ID", "")
    if not voice:
        print("缺 TTS_VOICE_ID，检查 backend/.env")
        return 1

    print(f"供应商 {provider.name}  音色 {voice[:42]}…")
    print()
    header = (
        f"{'长度':<6}{'字数':>5}{'字节':>9}{'我们的解析':>12}"
        f"{'mutagen':>10}{'差异':>8}{'按大小':>10}"
    )
    print(header)
    print("-" * len(header.encode("gbk", errors="ignore")))

    failed = 0
    for label, text in CASES:
        audio = provider.synthesize(
            text, voice, TTSOptions(voice=voice, audio_format="mp3", sample_rate=24000)
        )
        data = audio.audio_bytes or b""

        ours = probe_duration_ms(data) or 0
        meta = MP3(io.BytesIO(data))
        theirs = int(meta.info.length * 1000)
        by_size = int(len(data) * 8 / (meta.info.bitrate or 160_000) * 1000)

        diff = abs(ours - theirs)
        flag = "" if diff <= TOLERANCE_MS else "  ← 超差"
        if diff > TOLERANCE_MS:
            failed += 1

        print(
            f"{label:<6}{len(text):>5}{len(data):>9}{ours:>10}ms"
            f"{theirs:>8}ms{diff:>6}ms{by_size:>8}ms{flag}"
        )

    print()
    if failed:
        print(f"{failed} 段超出 {TOLERANCE_MS}ms 容差，需要检查解析逻辑")
        return 1

    print(f"全部在 {TOLERANCE_MS}ms 容差内")
    print()
    print("说明：")
    print("  · mutagen 是独立解码实现，与我们的帧解析无共享代码")
    print("  · 「按大小」按恒定码率推算，与 ID3 头长度无关，会略大于实际时长")
    print("  · 浏览器 HTMLAudioElement.duration 的对比留给 B，在 M2-6 做")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
