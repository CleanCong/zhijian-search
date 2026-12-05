"""生成编排：串起 检索 → 知识包 → 脚本。

mock 模式的知识包来自内置假数据，real 模式来自 A 的构建链路；
脚本统一由 B 的生成器产出，生成后走 validate_script 自检。
流程、状态机、异常处理保持原样。

跑在后台线程里，接口立即返回 task_id。
"""

from __future__ import annotations

import os
import threading
import time

from api.errors import GENERATION_FAILED
from generation import generate_script, validate_script
from services.cache_service import lookup_package, store_package
from storage.repositories import trace_repo
from services.mock_data import build_mock_package
from services.store import get_package, save_package, save_script, get_script
from services.task_service import task_service

# 每个阶段的模拟耗时（秒）。真实实现里这些时间由检索和模型调用决定。
_BASE_DELAY = {
    "retrieving": 0.8,
    "extracting": 1.0,
    "building_knowledge": 0.7,
    "generating_script": 0.7,
    "generating_audio": 0.4,
}

# 测试时设 MOCK_DELAY_SCALE=0 让流程瞬间跑完
_SCALE = float(os.environ.get("MOCK_DELAY_SCALE", "1"))
STAGE_DELAY = {k: v * _SCALE for k, v in _BASE_DELAY.items()}

# 阶段 → 落 Trace 时的细化名称（前端技术抽屉里显示更专业）
STAGE_TRACE_NAME = {
    "retrieving": "retrieval",
    "extracting": "claim_extraction",
    "building_knowledge": "knowledge_building",
    "generating_script": "script_generation",
    "generating_audio": "tts_generation",
}


def MISMATCHED_CACHE_ID(package_id: str) -> bool:
    """mock 产物的 ID 前缀。真实模式命中这类缓存必须当未命中。"""
    return package_id.startswith("kp_mock")


def _sleep(task_id: str, stage: str) -> bool:
    """模拟耗时，期间允许被取消。返回 False 表示已取消。"""
    total = STAGE_DELAY.get(stage, 0.5)
    if total <= 0:
        return not task_service.is_cancelled(task_id)
    step = 0.1
    elapsed = 0.0
    while elapsed < total:
        if task_service.is_cancelled(task_id):
            return False
        time.sleep(step)
        elapsed += step
    return True


def retrieve_evidences(query: str, allow_llm: bool = True, ledger=None):
    """真实检索：Query Planner → 多查询多渠道 → 标准化成 Evidence。

    Planner 会给每个子问题标 target_sources（该搜知乎还是全网），
    比「所有问题都搜所有渠道」省额度也更准。

    Planner 失败时退化为单查询双渠道，不让整条链路挂掉。
    ledger: 可选候选追踪记录器，用来区分「搜了但空」「渠道失败」「超预算没搜」。
    """
    from retrieval.query_planner import plan as build_plan
    from services.retrieval_service import retrieve_by_plan, retrieve_multi

    plan_obj, err = build_plan(query, allow_llm=allow_llm)
    if plan_obj is None or not getattr(plan_obj, "sub_queries", None):
        evidences, report = retrieve_multi(query, channels=("zhihu", "global"), ledger=ledger)
        if err:
            # planner 完全失败 + 退回单查询，这是真降级
            report.errors.append(f"planner 不可用，退回单查询检索：{err[:60]}")
        return evidences, report

    evidences, report = retrieve_by_plan(plan_obj, ledger=ledger)
    if err:
        # planner 的 LLM 失败但规则兜底成功 —— 计划可用，只是质量可能下降。
        # 这进 notes 不进 errors：用户拿到的仍是完整的包，
        # 不该因为 LLM 抖一次就把任务判成 partial_failed。
        report.notes.append(f"查询计划由规则生成（LLM 未返回：{err[:40]}）")
    return evidences, report


def run_generation(task_id: str, query: str, depth: str, mode: str | None = None) -> None:
    """完整生成流程。任何异常都转成 failed 状态，不向外抛。

    Args:
        mode: "mock" 用内置假数据；"real" 走真实检索 + 知识构建。
              默认读环境变量 PIPELINE_MODE，未设置则为 mock。
    """
    mode = mode or os.environ.get("PIPELINE_MODE", "mock")
    cached_pkg = None       # 缓存命中的包
    cache_hit = False
    pkg = None
    build_report = None     # 构建报告，building 阶段要用它的预算字段
    stage_detail: dict = {} # 当前阶段要写进 Trace 的信息
    ledger = None           # 候选级轨迹，仅真实模式创建
    try:
        for stage in ["retrieving", "extracting", "building_knowledge",
                      "generating_script", "generating_audio"]:
            if not task_service.enter_stage(task_id, stage):
                return                      # 已取消
            t0 = time.perf_counter()
            stage_detail = {}

            if not _sleep(task_id, stage):
                return

            # 产出数据：Mock 阶段在对应阶段生成
            # 查缓存对所有模式生效：缓存是任务级的，与检索通道无关。
            # 之前只在 real 模式查，导致 mock 模式下永远不命中，
            # 缓存语义无法在测试里验证。
            if stage == "retrieving":
                hit = lookup_package(query)
                if hit.hit and hit.package_id:
                    cached_pkg = get_package(hit.package_id)
                    # 真实模式绝不能复用 mock 包。
                    #
                    # 缓存键只看 query 与检索参数，不区分模式；而 mock 模式的包
                    # 也会写缓存（为了让两套模式行为一致）。结果：先 mock 跑过的
                    # 问题，之后真实模式提问会直接拿到 4 条假 Claim 的 kp_mock_001，
                    # 任务却标 completed —— 演示时这就是"看起来真实、内容全是假"。
                    # 实测「天空为什么是蓝色」踩到过。
                    if cached_pkg is not None and mode != "mock" and MISMATCHED_CACHE_ID(
                        cached_pkg.package_id
                    ):
                        task_service.add_note(
                            task_id, f"忽略缓存：{cached_pkg.package_id} 是 mock 包，真实模式重跑"
                        )
                        cached_pkg = None
                    if cached_pkg is not None:
                        cache_hit = True
                        task_service.set_fields(
                            task_id,
                            message="命中缓存，跳过检索与知识构建",
                        )
                        task_service.add_note(task_id, f"复用已有知识包 {hit.package_id}")
                if cache_hit:
                    stage_detail = {"cache_hit": True, "skipped": "复用已有知识包"}
                elif mode == "mock":
                    pass          # mock 模式不检索，包在 building_knowledge 阶段生成
                else:
                    from knowledge.candidate_trace import CandidateLedger

                    ledger = CandidateLedger(task_id=task_id)
                    evidences, ret_report = retrieve_evidences(query, ledger=ledger)
                    stage_detail = {
                        "evidence_count": len(evidences),
                        "raw": ret_report.raw_total,
                        "merged": ret_report.merged,
                        "calls": ret_report.calls,
                        "queries": len(ret_report.queries),
                        "channels": ret_report.channels,
                        "per_channel": ret_report.per_channel,
                        "truncated": ret_report.budget_truncated,
                        # 渠道失败必须记下来。
                        # 不记的话，"搜索失败"会被误读成"搜索无结果"，
                        # 用户看到的是"没找到相关证据"而不是"没搜到"。
                        "errors": ret_report.errors[:5],
                        "failed": bool(ret_report.errors),
                    }
                    # 结果摘要进 notes —— 这是正常信息，不是降级。
                    # 只有渠道真的失败才进 warnings（那才影响任务状态）。
                    summary = (
                        f"检索 {len(ret_report.queries)} 个查询"
                        f"×{len(ret_report.channels)} 渠道 → "
                        f"{len(evidences)} 条独立来源"
                        f"（原始 {ret_report.raw_total} 条，合并 {ret_report.merged}）"
                    )
                    task_service.add_note(task_id, summary)
                    for n in ret_report.notes:
                        task_service.add_note(task_id, n)
                    for n in ret_report.notes:
                        task_service.add_note(task_id, n)
                    if ret_report.errors:
                        # 渠道失败是真降级 —— 用户可能因此少看到一部分来源
                        task_service.add_warning(
                            task_id, f"检索有渠道失败：{ret_report.errors[0][:60]}"
                        )

            if stage == "extracting":
                if cache_hit:
                    pkg = cached_pkg
                elif mode == "real":
                    from knowledge import build_knowledge_package
                    pkg, build_report = build_knowledge_package(
                        evidences, query, depth, ledger=ledger
                    )
                    # 知识包的质量提示进 notes —— 「N 条关系未采纳」是正常复核结果
                    # 只取前 6 条 —— 逐条明细会挤掉检索摘要和 planner 说明，
                    # 那些才是任务级的关键信息
                    task_service.add_notes(task_id, pkg.warnings[:6])
                    stage_detail = {
                        "llm_calls": build_report.llm_calls,
                        "claims": build_report.claims_merged,
                        "invalid": len(build_report.errors),
                        "budget_exhausted": build_report.budget_truncated,
                    }
                else:
                    pkg = build_mock_package(query)

            if stage == "building_knowledge":
                if pkg is not None:
                    from collections import Counter
                    statuses = Counter(c.evidence_status for c in pkg.claims)
                    stage_detail = {
                        "claims": len(pkg.claims),
                        "evidence": len(pkg.evidence),
                        "relations": len(pkg.claim_evidences),
                        "controversies": len(pkg.controversies),
                        **{k: v for k, v in statuses.items()},
                    }
                    # 缓存命中时没有新的分析统计。必须标出来 ——
                    # 否则前端看到缺 analyzed 会显示「分析状态不可用」，
                    # 但实际是复用了一份早就分析好的包，不是拿不到。
                    if cache_hit:
                        stage_detail["cache_reused"] = True
                        stage_detail["note"] = (
                            "复用缓存的知识包，本次未重新分析；"
                            "分析统计见原始任务"
                        )

                    # 预算字段来自构建报告，这是「为什么这条没证据」的答案
                    if build_report is not None:
                        stage_detail.update({
                            "analyzed": build_report.relations_analyzed,
                            "deferred": build_report.relations_deferred,
                            "truncated": build_report.budget_truncated,
                            # 分析完整性：B 用来区分「查完但不足」和「没查完」
                            "per_claim_analyzed": build_report.per_claim_analyzed,
                            "per_claim_deferred": build_report.per_claim_deferred,
                            "claims_without_analysis": build_report.claims_without_analysis,
                            "not_selected_claim_ids": build_report.not_selected_claim_ids,
                            "not_selected_reasons": build_report.not_selected_reasons,
                            # 候选级原因：能回答「这条 Evidence 为什么被延后」。
                            # 截断到 30 条 —— 完整列表可能有上百条，Trace 会爆。
                            "candidate_allocations": dict(
                                list(build_report.candidate_allocations.items())[:30]
                            ),
                            "candidate_allocations_total": len(build_report.candidate_allocations),
                        })
                if not cache_hit:
                    save_package(pkg)
                    # 写缓存对所有模式生效 —— 之前只在 real 模式写，
                    # 导致 mock 模式下缓存永远不命中，两套行为不一致。
                    store_package(query, pkg.package_id)

                    # 候选级轨迹落库：A 归因漏召回的唯一数据来源。
                    # 写失败不能让任务失败 —— 它是观测设施，不是业务产物，
                    # 但要留一条 warning，避免「以为记了其实没记」。
                    if ledger is not None:
                        try:
                            from storage.repositories import candidate_repo

                            # payload 里也要带 package_id：按包查轨迹时前端拿到的
                            # 是 payload，不是表字段。之前漏设，接口返回 package_id=null。
                            ledger.package_id = pkg.package_id
                            candidate_repo.save(
                                task_id,
                                pkg.package_id,
                                ledger.to_payload(len(pkg.claims), len(pkg.evidence)),
                            )
                            stage_detail["candidates_traced"] = len(pkg.claims) * len(pkg.evidence)
                        except Exception as exc:            # noqa: BLE001
                            task_service.add_warning(
                                task_id, f"候选轨迹未写入：{type(exc).__name__}"
                            )
                task_service.set_fields(task_id, package_id=pkg.package_id)
            if stage == "generating_script":
                pkg_id = task_service.get(task_id).package_id
                pkg = get_package(pkg_id) if pkg_id else None
                if pkg is None:
                    raise RuntimeError("知识包缺失，无法生成脚本")
                script = generate_script(pkg, depth)
                validate_script(script, pkg)   # 生成后自检，不合法就让任务失败
                save_script(script)
                task_service.set_fields(task_id, script_id=script.script_id)

            if stage == "generating_audio":
                # 音频生成。TTS_ENABLED=1 时走真实 Provider → Storage 链路，
                # 否则走无音频模式（不调用任何供应商）。
                #
                # 只记录稳定的阶段信息。**不自己统计 scenes_ok / scenes_failed** ——
                # 那些属于 B 的 AudioReport 字段，等 C-M2-3 按正式契约持久化。
                script_id = task_service.get(task_id).script_id
                sc = get_script(script_id) if script_id else None
                if sc is None:
                    raise RuntimeError("脚本缺失，无法生成音频")

                tts_on = os.environ.get("TTS_ENABLED", "0").strip() in ("1", "true", "yes")
                if tts_on:
                    from services.tts_service import apply_audio
                    voice = os.environ.get("TTS_VOICE", "").strip()

                    # 未配置供应商会抛 ProviderNotConfiguredError，
                    # 让它冒到外层转成 failed —— 不静默降级成无音频。
                    audio_rep = apply_audio(sc, voice=voice, no_audio=False)
                    # 逐帧记录 —— 时间轴错位时要能分清是供应商时长、
                    # 存储还是播放器的问题，只有 status 一个字是不够的
                    stage_detail = {
                        "audio_mode": "real",
                        "status": audio_rep.status,
                        "adapter": audio_rep.adapter,
                        "succeeded": audio_rep.succeeded,
                        "cached": audio_rep.cached,
                        "skipped": audio_rep.skipped,
                        "failed": audio_rep.failed,
                        "total_duration_ms": audio_rep.total_duration_ms,
                        "scenes": [
                            {
                                "order": r.order,
                                "outcome": r.outcome,
                                "attempts": r.attempts,
                                "audio_id": r.audio_id,
                                "duration_ms": r.duration_ms,
                                # error 可能带 URL 或供应商原文，截断 + 不外泄凭证
                                "error": (r.error or "")[:200] or None,
                            }
                            for r in audio_rep.scenes
                        ],
                    }
                    if audio_rep.status != "completed":
                        # 部分/全部帧没音频 = 真降级，任务要落成 partial_failed
                        task_service.add_warning(
                            task_id, f"音频生成 {audio_rep.status}，部分帧无音频"
                        )
                    else:
                        task_service.add_note(task_id, "音频全部合成成功")
                    save_script(sc)          # 回填的 audio_url 要落库
                else:
                    from services.tts_service import apply_audio
                    apply_audio(sc, no_audio=True)
                    stage_detail = {"audio_mode": "none", "status": "no_audio"}
                    save_script(sc)

            elapsed = int((time.perf_counter() - t0) * 1000)
            task_service.finish_stage(task_id, elapsed)
            trace_repo.add(task_id, stage, "completed", elapsed, stage_detail or None)

        task = task_service.get(task_id)
        pkg_id, script_id = task.package_id, task.script_id
        task_service.complete(task_id, {
            "package_id": pkg_id,
            "script_id": script_id,
            "depth": depth,
        })
    except Exception as exc:                                  # noqa: BLE001
        task_service.fail(task_id, GENERATION_FAILED, f"{type(exc).__name__}: {exc}")


def start_generation(query: str, depth: str) -> str:
    """创建任务并丢到后台线程。返回 task_id。"""
    task = task_service.create(query, depth)
    thread = threading.Thread(
        target=run_generation, args=(task.task_id, task.query, depth),
        name=f"gen-{task.task_id}", daemon=True,
    )
    thread.start()
    return task.task_id
