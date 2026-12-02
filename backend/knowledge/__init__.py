"""知识构建层：把 Evidence 组装成完整 KnowledgePackage。

入口只有一个：`build_knowledge_package`。
"""

from knowledge.knowledge_builder import BuildReport, build_knowledge_package
from knowledge.coverage_checker import CoverageChecker, CoverageResult
from knowledge.consensus_analyzer import ConsensusAnalyzer, ConsensusResult

__all__ = [
    "build_knowledge_package",
    "BuildReport",
    "CoverageChecker",
    "CoverageResult",
    "ConsensusAnalyzer",
    "ConsensusResult",
]
