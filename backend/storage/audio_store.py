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
import os
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

# 音频根目录。**唯一来源** —— main.py 的静态挂载也用它，
# 否则存储写入和 HTTP 访问会指向不同目录（测试时踩过）。
#
# VIBE_AUDIO_DIR 用于测试和特殊部署，生产不设则用 data/audio。
AUDIO_ROOT = Path(
    os.environ.get("VIBE_AUDIO_DIR")
    or (Path(__file__).parent.parent.parent / "data" / "audio")
)

MAX_AUDIO_BYTES = 5 * 1024 * 1024      # 5 MB，超出拒绝不截断
DEFAULT_DOWNLOAD_TIMEOUT_S = 30        # 从供应商临时 URL 拉取的超时，可配置


class AudioStoreError(Exception):
    """存储失败。

    `retryable` 决定调用方要不要重试。

    分界：**重试一次会不会有不同的结果？**

        磁盘临时故障、网络抖动   → 会，可重试
        格式不支持、体积超限、内容为空 → 不会，重试一百次还是失败

    为什么必须显式定义：B 那边用 `getattr(exc, "retryable", True)` 兜底，
    没有属性就当可重试。如果不区分，一个「格式不支持」会被重试三次，
    浪费三次网络和一次任务时间，最后还是失败。
    """

    retryable: bool = True

    def __init__(self, message: str, *, retryable: bool | None = None) -> None:
        super().__init__(message)
        if retryable is not None:
            self.retryable = retryable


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
            raise AudioStoreError(
                "SynthesizedAudio 既没有 bytes 也没有 URL，无法存储",
                retryable=False,        # 供应商返回空，重试也一样
            )
        if self.audio_format not in ("mp3", "wav", "ogg", "m4a"):
            raise AudioStoreError(
                f"不支持的音频格式：{self.audio_format}",
                retryable=False,
            )


@dataclass
class StoredAudio:
    """C 的存储结果。前端只认这个。"""

    audio_id: str
    audio_url: str
    audio_format: str
    duration_ms: int | None


class AudioStorage(Protocol):
    def store(self, audio: SynthesizedAudio, *, text: str = "", voice: str = "",
              model: str = "", speed: float | None = None,
              sample_rate: int | None = None) -> StoredAudio: ...
    def get_url(self, audio_id: str, fmt: str = "mp3") -> str: ...
    def exists(self, audio_id: str) -> bool: ...


def make_audio_id(
    text: str,
    voice: str,
    fmt: str,
    *,
    provider: str = "",
    model: str = "",
    speed: float | None = None,
    sample_rate: int | None = None,
) -> str:
    """内容哈希。**所有影响音频内容的参数都要进来。**

    只哈希 text|voice|fmt 是不够的：
        同一句话、「同一音色」，换供应商或换模型版本，
        合成出来是两段不同的音频，却会撞成同一个 ID。
        结果就是新音频被当成旧缓存，用户听到的是别人的声音。

    所以默认把 provider / model / speed / sample_rate 一起算进去。
    这些参数不影响存储路径，只影响「这是不是同一段音频」。

    注意：**不要指望和 B 的 tts_cache_key 算出同一个值**。
    B 不知道 provider 和 model，C 也不该依赖 B 的缓存键。
    B 应该直接用 C 返回的 audio_url，而不是自己拼。
    """
    parts = [provider, model, text, voice, fmt]
    if speed is not None:
        parts.append(f"speed={speed}")
    if sample_rate is not None:
        parts.append(f"sr={sample_rate}")
    raw = "|".join(parts)
    return "tts_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


class LocalAudioStorage:
    """本地磁盘存储。生产可换 COS，接口不变。

    URL 由这里生成，调用方（包括 B）**不要自己拼路径**。
    """

    def __init__(
        self,
        root: Path | None = None,
        url_prefix: str = "/media/audio",
        download_timeout_s: int = DEFAULT_DOWNLOAD_TIMEOUT_S,
        max_bytes: int = MAX_AUDIO_BYTES,
    ) -> None:
        self.root = root or AUDIO_ROOT
        self.root.mkdir(parents=True, exist_ok=True)
        self.url_prefix = url_prefix.rstrip("/")
        self.download_timeout_s = download_timeout_s
        self.max_bytes = max_bytes

    # ---------- 对外 ----------

    def store(
        self,
        audio: SynthesizedAudio,
        *,
        text: str = "",
        voice: str = "",
        model: str = "",
        speed: float | None = None,
        sample_rate: int | None = None,
    ) -> StoredAudio:
        audio.validate()

        # provider 从 audio 里取（B 的 adapter 填的），
        # model/speed/sample_rate 由调用方传 —— 它们决定"是不是同一段音频"
        audio_id = make_audio_id(
            text, voice, audio.audio_format,
            provider=audio.provider, model=model,
            speed=speed, sample_rate=sample_rate,
        )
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
            raise AudioStoreError(
                f"音频内容为空（provider={audio.provider}）", retryable=False
            )
        if len(data) > self.max_bytes:
            raise AudioStoreError(
                f"音频 {len(data)/1024/1024:.1f} MB 超过上限 5 MB，拒绝存储",
                retryable=False,        # 同一个音频重试还是超限
            )

        # 先写临时文件再改命，避免写到一半被读到
        tmp = target.with_suffix(target.suffix + ".part")
        try:
            tmp.write_bytes(data)
            tmp.replace(target)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            # 磁盘满、权限、文件锁 —— 换个时候可能就好了
            raise AudioStoreError(f"写入失败：{exc}", retryable=True) from exc

        return StoredAudio(
            audio_id=audio_id,
            audio_url=self.get_url(audio_id, audio.audio_format),
            audio_format=audio.audio_format,
            duration_ms=audio.duration_ms,
        )

    def get_url(self, audio_id: str, fmt: str = "mp3") -> str:
        """生成可访问 URL。

        **必须带扩展名，但理由不是 Range。**

        隔离测试（2026-12-02）：无扩展名的文件同样返回 206 Partial Content，
        Range 是 StaticFiles 的内置能力，和扩展名无关。

        扩展名真正影响的是 Content-Type：
            无扩展名 → application/octet-stream（浏览器可能不播，当下载处理）
            有 .mp3   → audio/mpeg（可直接播）

        另一个必须对齐的点：**URL 里的名字要和磁盘上的文件名一致**。
        第一版存成 {id}.mp3 却访问 {id}，结果 404 兜底返回 JSON ——
        那才是"看起来 200 其实是错误"的根源。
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
            with urllib.request.urlopen(url, timeout=self.download_timeout_s) as resp:
                return resp.read(self.max_bytes + 1)   # 多读 1 字节用于判断超限
        except Exception as exc:                        # noqa: BLE001
            raise AudioStoreError(
                f"从供应商 URL 下载失败：{type(exc).__name__} {exc}",
                retryable=True,         # 网络抖动，换一次可能成功
            ) from exc


# 默认实例
audio_storage = LocalAudioStorage()
