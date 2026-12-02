"""音频存储：把供应商产出变成平台自己的稳定 URL。

## 为什么要这一层

供应商（CosyVoice / 火山 / OpenAI）返回的可能是二进制，也可能是几小时后失效的临时 URL。
**这些都不能直接给前端**——换供应商、URL 过期、跨域，任何一个都会让播放器挂掉。

所以 C 统一转存到自己的目录，前端永远只访问 `/media/audio/{audio_id}`。

## 接口按最坏情况设计

不管供应商给 bytes 还是 URL，都要走这一个入口。
这样将来换供应商时，B 的播放器和这里的存储代码都不用改。

## 三个硬规则

1. **`audio_id` 用内容哈希**，同样文本+音色只存一份（去重 + 幂等）
2. **单段 ≤ 5 MB**，超出直接拒，不截断（截断的音频听起来像故障）
3. **转存失败抛异常**，不返回"存好了但 URL 为空"——那会让前端拿到坏数据
"""

from __future__ import annotations

import hashlib
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

# 音频根目录（main.py 会挂到 /media/audio）
AUDIO_ROOT = Path(__file__).parent.parent.parent / "data" / "audio"

MAX_AUDIO_BYTES = 5 * 1024 * 1024      # 5 MB
DOWNLOAD_TIMEOUT_S = 30


class AudioStoreError(Exception):
    """存储失败。B 接到这个应该走重试或标记该帧失败。"""


@dataclass
class SynthesizedAudio:
    """B 的 adapter 解析后的统一结果。

    `audio_bytes` 和 `source_url` 至少有一个非空。
    """

    audio_bytes: bytes | None = None
    source_url: str | None = None
    audio_format: str = "mp3"
    duration_ms: int | None = None
    provider: str = ""
    provider_audio_id: str | None = None

    def validate(self) -> None:
        if not self.audio_bytes and not self.source_url:
            raise AudioStoreError("SynthesizedAudio 既没有 bytes 也没有 URL，无法存储")
        if self.audio_format not in ("mp3", "wav", "ogg", "m4a"):
            raise AudioStoreError(f"不支持的音频格式：{self.audio_format}")


@dataclass
class StoredAudio:
    """C 的存储结果。前端只认这个。"""

    audio_id: str
    audio_url: str
    audio_format: str
    duration_ms: int | None


class AudioStorage(Protocol):
    def store(self, audio: SynthesizedAudio, *, text: str = "", voice: str = "") -> StoredAudio: ...
    def get_url(self, audio_id: str, fmt: str = "mp3") -> str: ...
    def exists(self, audio_id: str) -> bool: ...


def make_audio_id(text: str, voice: str, fmt: str) -> str:
    """内容哈希。和 B 的 tts_cache_key 用同一规则，保证两边算出来一致。

    同样的文本 + 音色 + 格式 → 永远同一个 ID → 只存一份。
    """
    raw = f"{text}|{voice}|{fmt}"
    return "tts_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


class LocalAudioStorage:
    """本地磁盘存储。生产可换 COS，接口不变。

    URL 由这里生成，调用方（包括 B）**不要自己拼路径**。
    """

    def __init__(self, root: Path | None = None, url_prefix: str = "/media/audio") -> None:
        self.root = root or AUDIO_ROOT
        self.root.mkdir(parents=True, exist_ok=True)
        self.url_prefix = url_prefix.rstrip("/")

    # ---------- 对外 ----------

    def store(self, audio: SynthesizedAudio, *, text: str = "", voice: str = "") -> StoredAudio:
        audio.validate()

        audio_id = make_audio_id(text, voice, audio.audio_format)
        target = self.root / f"{audio_id}.{audio.audio_format}"

        # 幂等：已存在就直接复用，不重复下载/写入
        if target.exists() and target.stat().st_size > 0:
            return StoredAudio(
                audio_id=audio_id,
                audio_url=self.get_url(audio_id, audio.audio_format),
                audio_format=audio.audio_format,
                duration_ms=audio.duration_ms,
            )

        data = audio.audio_bytes if audio.audio_bytes else self._download(audio.source_url)
        if not data:
            raise AudioStoreError(f"音频内容为空（provider={audio.provider}）")
        if len(data) > MAX_AUDIO_BYTES:
            raise AudioStoreError(
                f"音频 {len(data)/1024/1024:.1f} MB 超过上限 5 MB，拒绝存储"
            )

        # 先写临时文件再改命，避免写到一半被读到
        tmp = target.with_suffix(target.suffix + ".part")
        try:
            tmp.write_bytes(data)
            tmp.replace(target)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            raise AudioStoreError(f"写入失败：{exc}") from exc

        return StoredAudio(
            audio_id=audio_id,
            audio_url=self.get_url(audio_id, audio.audio_format),
            audio_format=audio.audio_format,
            duration_ms=audio.duration_ms,
        )

    def get_url(self, audio_id: str, fmt: str = "mp3") -> str:
        """生成可访问 URL。

        **必须带扩展名** —— StaticFiles 按扩展名推断 Content-Type，
        不带的话浏览器拿到的是 application/octet-stream，Range 也不生效。
        """
        return f"{self.url_prefix}/{audio_id}.{fmt}"

    def exists(self, audio_id: str) -> bool:
        return any((self.root / f"{audio_id}.{ext}").exists()
                   for ext in ("mp3", "wav", "ogg", "m4a"))

    def path_of(self, audio_id: str) -> Path | None:
        """测试和排查用。"""
        for ext in ("mp3", "wav", "ogg", "m4a"):
            p = self.root / f"{audio_id}.{ext}"
            if p.exists():
                return p
        return None

    # ---------- 内部 ----------

    def _download(self, url: str | None) -> bytes | None:
        """从供应商临时 URL 拉取。

        失败抛异常而不是返回 None —— 返回 None 会让上层以为"音频是空的"，
        错误信息就丢了。
        """
        if not url:
            return None
        try:
            with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_S) as resp:
                return resp.read(MAX_AUDIO_BYTES + 1)   # 多读 1 字节用于判断超限
        except Exception as exc:                        # noqa: BLE001
            raise AudioStoreError(f"从供应商 URL 下载失败：{type(exc).__name__} {exc}") from exc


# 默认实例
audio_storage = LocalAudioStorage()
