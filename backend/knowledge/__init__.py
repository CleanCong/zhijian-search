"""知识构建层：把 Evidence 组装成完整 KnowledgePackage。

入口只有一个：`build_knowledge_package`。
其余模块（consensus / analogy / glossary）在 M2 补齐。
"""

from knowledge.knowledge_builder import BuildReport, build_knowledge_package

__all__ = ["build_knowledge_package", "BuildReport"]
