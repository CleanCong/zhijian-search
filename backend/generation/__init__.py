"""内容生成层：KnowledgePackage → Script → 可播放 Scene。

对外暴露：
- generate_script(package, depth)：单档生成
- generate_all_depths(package)：三档生成（B2-6 契约入口，单档失败隔离）
- validate_script(script, package)：合法性自检
- generate_scenes(script, package)：Script → 可播放 Scene（B2-7）
- prepare_playable_script(script, package)：规范 order + 重算时间轴（B2-7）
- AudioManager / apply_audio(script, adapter)：按 Scene 分段合成音频（B2-8）
- audio_url / duration_ms 由 C 注入的 Adapter 与 URL 解析器提供，B 不接触凭证与存储

三档深度从同一知识包生成，不重新检索。
生成逻辑放在后端而不是浏览器：避免 Key 暴露、可缓存、可复用。
"""

from .audio_manager import AudioManager, AudioReport, apply_audio
from .scene_generator import generate_scenes, prepare_playable_script
from .tts_adapter import (
    AudioResult,
    HttpTTSAdapter,
    MockTTSAdapter,
    TTSError,
    TTSAdapter,
    tts_cache_key,
)
from .script_generator import (
    generate_all_depths,
    generate_script,
    validate_script,
)

__all__ = [
    "generate_all_depths",
    "generate_script",
    "validate_script",
    "generate_scenes",
    "prepare_playable_script",
    "AudioManager",
    "AudioReport",
    "apply_audio",
    "AudioResult",
    "TTSAdapter",
    "TTSError",
    "MockTTSAdapter",
    "HttpTTSAdapter",
    "tts_cache_key",
]
