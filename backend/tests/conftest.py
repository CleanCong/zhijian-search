"""测试全局配置。

**必须在任何模块 import main 之前设置环境变量** ——
main.py 的静态挂载路径和数据库路径都在导入时固定，晚设就会指向错误目录。
"""

import os
import tempfile
from pathlib import Path

# 所有测试共用一个临时目录，不碰项目里的 data/ 和 _data/
_TMP_ROOT = Path(tempfile.gettempdir()) / "vibe_test"

# 测试一律不调真实模型。
#
# 不能用"清掉 DEEPSEEK_API_KEY"来实现：main.py 导入时 load_env() 会把
# backend/.env 读回环境，key 又回来了，于是单测真的在打付费接口。
# 用显式刹车，位置在 load_env 之上，谁也翻不掉。
os.environ["LLM_DISABLED"] = "1"

os.environ.setdefault("VIBE_AUDIO_DIR", str(_TMP_ROOT / "audio"))
os.environ.setdefault("VIBE_DB_PATH", str(_TMP_ROOT / "test.db"))
os.environ.setdefault("MOCK_DELAY_SCALE", "0")

Path(os.environ["VIBE_AUDIO_DIR"]).mkdir(parents=True, exist_ok=True)
Path(os.environ["VIBE_DB_PATH"]).parent.mkdir(parents=True, exist_ok=True)

# 建表 + 迁移。**不能省** —— 之前有测试在旧表结构上跑，
# _persist 一直失败（no column notes），结果所有任务都被判成 partial_failed，
# 而测试还以为是通过的。
from storage.database import init_db  # noqa: E402

init_db()
