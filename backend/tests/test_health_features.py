"""健康检查里的功能开关。

B 靠 health.features.dialogue 决定要不要放出追问入口，
所以这个值必须是真实状态，不能硬编码 ——
TTS 之前硬编码 False 就出过「服务明明开着、前端却报没开」的问题。
"""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

import main  # noqa: E402
from api.routes.health import _dialogue_enabled  # noqa: E402

P = "/api/v1"


def test_dialogue_off_by_default(monkeypatch):
    """默认关闭：检索未接入时前端不该放出追问入口"""
    monkeypatch.delenv("DIALOGUE_ENABLED", raising=False)
    assert _dialogue_enabled() is False


@pytest.mark.parametrize("raw", ["1", "true", "TRUE", "yes", " Yes "])
def test_dialogue_on_accepts_common_truthy(monkeypatch, raw):
    monkeypatch.setenv("DIALOGUE_ENABLED", raw)
    assert _dialogue_enabled() is True


@pytest.mark.parametrize("raw", ["0", "false", "", "no", "off"])
def test_dialogue_off_accepts_common_falsy(monkeypatch, raw):
    monkeypatch.setenv("DIALOGUE_ENABLED", raw)
    assert _dialogue_enabled() is False


def test_health_reports_dialogue_flag(monkeypatch):
    """开关要真的透到 /health，B 读的就是这个字段"""
    monkeypatch.setenv("DIALOGUE_ENABLED", "1")
    with TestClient(main.app) as c:
        d = c.get(f"{P}/health").json()["data"]
    assert d["features"]["dialogue"] is True

    monkeypatch.delenv("DIALOGUE_ENABLED", raising=False)
    with TestClient(main.app) as c:
        d = c.get(f"{P}/health").json()["data"]
    assert d["features"]["dialogue"] is False
