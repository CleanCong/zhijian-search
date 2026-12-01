"""内容生成层：KnowledgePackage → Script。

对外只暴露 generate_script()。三档深度从同一知识包生成，不重新检索。
生成逻辑放在后端而不是浏览器：避免 Key 暴露、可缓存、可复用。
"""

from .script_generator import generate_script, validate_script

__all__ = ["generate_script", "validate_script"]
