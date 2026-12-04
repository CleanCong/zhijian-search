"""知识构建层：把 Evidence 组装成完整 KnowledgePackage。

知识包生成入口：`build_knowledge_package`。
包内追问检索入口：`retrieve_for_question`。
"""

from knowledge.knowledge_builder import BuildReport, build_knowledge_package
from knowledge.question_retriever import retrieve_for_question
from knowledge.coverage_checker import CoverageChecker, CoverageResult
from knowledge.consensus_analyzer import ConsensusAnalyzer, ConsensusResult

__all__ = [
    "build_knowledge_package",
    "retrieve_for_question",
    "BuildReport",
    "CoverageChecker",
    "CoverageResult",
    "ConsensusAnalyzer",
    "ConsensusResult",
]
