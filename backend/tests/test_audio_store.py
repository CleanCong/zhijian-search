"""音频存储。

核心：不管供应商给 bytes 还是临时 URL，C 都要转存成自己的稳定地址。
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from storage.audio_store import (  # noqa: E402
    MAX_AUDIO_BYTES,
    AudioStoreError,
    LocalAudioStorage,
    SynthesizedAudio,
    make_audio_id,
)


@pytest.fixture
def store(tmp_path):
    return LocalAudioStorage(root=tmp_path)


def audio(data: bytes = b"ID3" + b"x" * 1000) -> SynthesizedAudio:
    return SynthesizedAudio(audio_bytes=data, audio_format="mp3", duration_ms=3000, provider="mock")


# ---------------- 基本存取 ----------------

def test_store_bytes(store):
    r = store.store(audio(), text="你好", voice="v1")
    assert r.audio_id.startswith("tts_")
    assert r.audio_url.endswith(".mp3")
    assert store.path_of(r.audio_id) is not None


def test_url_has_extension(store):
    """URL 必须带扩展名 —— 影响 Content-Type，不影响 Range。

    隔离测试过：无扩展名的文件同样返回 206，Range 是 StaticFiles 内置能力。
    但无扩展名时 MIME 是 application/octet-stream，浏览器可能不播。
    """
    r = store.store(audio(), text="你好", voice="v1")
    assert r.audio_url.count(".") == 1
    assert r.audio_url.split(".")[-1] == "mp3"


def test_url_prefix(store):
    r = store.store(audio(), text="q", voice="v1")
    assert r.audio_url.startswith("/media/audio/")


# ---------------- 幂等与去重 ----------------

def test_same_content_same_id(store):
    r1 = store.store(audio(), text="同样的旁白", voice="v1")
    r2 = store.store(audio(), text="同样的旁白", voice="v1")
    assert r1.audio_id == r2.audio_id
    assert r1.audio_url == r2.audio_url


def test_different_text_different_id(store):
    r1 = store.store(audio(), text="旁白 A", voice="v1")
    r2 = store.store(audio(), text="旁白 B", voice="v1")
    assert r1.audio_id != r2.audio_id


def test_different_voice_different_id(store):
    r1 = store.store(audio(), text="同一句话", voice="v1")
    r2 = store.store(audio(), text="同一句话", voice="v2")
    assert r1.audio_id != r2.audio_id


def test_idempotent_does_not_rewrite(store, tmp_path):
    """已存在时直接复用，不重复写盘（用 mtime 判断）。"""
    r = store.store(audio(), text="幂等测试", voice="v1")
    p = store.path_of(r.audio_id)
    mtime1 = p.stat().st_mtime_ns
    store.store(audio(), text="幂等测试", voice="v1")
    assert p.stat().st_mtime_ns == mtime1


# ---------------- 边界 ----------------

def test_empty_audio_rejected(store):
    with pytest.raises(AudioStoreError, match="既没有 bytes 也没有 URL"):
        store.store(SynthesizedAudio(audio_format="mp3"), text="q", voice="v1")


def test_oversize_rejected(store):
    """超过 5 MB 直接拒，不截断 —— 截断的音频听起来像故障。"""
    big = b"x" * (MAX_AUDIO_BYTES + 1)
    with pytest.raises(AudioStoreError, match="超过上限"):
        store.store(audio(big), text="q", voice="v1")


def test_unsupported_format_rejected(store):
    with pytest.raises(AudioStoreError, match="不支持的音频格式"):
        store.store(SynthesizedAudio(audio_bytes=b"x", audio_format="flac"), text="q", voice="v1")


def test_exists(store):
    r = store.store(audio(), text="q", voice="v1")
    assert store.exists(r.audio_id) is True
    assert store.exists("tts_nonexistent") is False


# ---------------- 内容哈希规则 ----------------

def test_audio_id_is_content_hash():
    """和 B 的 tts_cache_key 用同一规则，保证两边算出来一致。"""
    a = make_audio_id("你好", "v1", "mp3")
    b = make_audio_id("你好", "v1", "mp3")
    c = make_audio_id("你好", "v1", "wav")
    assert a == b
    assert a != c
    assert len(a) == len("tts_") + 16
