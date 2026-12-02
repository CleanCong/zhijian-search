"""测试全局配置。

**必须在任何模块 import main 之前设置环境变量** ——
main.py 的静态挂载路径在导入时固定，晚设就会指向错误目录。
"""

import os
import tempfile
from pathlib import Path

# 所有测试共用一个临时音频目录。
# 不设的话默认会用 data/audio，测试会往项目目录写文件。
_TEST_AUDIO = Path(tempfile.gettempdir()) / "vibe_test_audio"
_TEST_AUDIO.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("VIBE_AUDIO_DIR", str(_TEST_AUDIO))

# 关闭 mock 延迟，否则每个用例要等 4 秒
os.environ.setdefault("MOCK_DELAY_SCALE", "0")
