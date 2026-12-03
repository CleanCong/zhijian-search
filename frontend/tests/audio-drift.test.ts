/**
 * B-M2-1c 长音频时间轴漂移测试
 *
 * 任务书口径：用 Mock 音频（end_ms 是我们设的真值），只测「播放器换算算法的累计漂移」。
 *   30 秒处偏差 < 200ms；60 秒处偏差 < 500ms。
 * 这不是 1d 的真实对齐精度（≤100ms，测供应商+算法），两者不可混。
 *
 * 被测对象是 audioSync.ts 的帧内偏移换算对：
 *   elapsedFromAudio(scene, audioSeconds)  ← 音频进度 → 全局位置（播放时每帧调用）
 *   sceneAudioSeconds(elapsedMs, scene)    ← 全局位置 → 帧内偏移（切帧/拖动时调用）
 * 测试用一个「模拟音频时钟」按固定 tick 推进 audio.currentTime，
 * 逐 tick 调用产品代码换算全局位置，检查 30s / 60s 检查点的累计偏差。
 *
 * 运行：npm run test:drift
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  canSyncAudio,
  elapsedFromAudio,
  sceneAudioSeconds,
} from '../src/components/player/audioSync'
import type { SyncScene } from '../src/components/player/audioSync'

/** ~25fps，模拟 requestAnimationFrame 的采样间隔。 */
const TICK_MS = 40
/** 任务书验收阈值。 */
const LIMIT_30S_MS = 200
const LIMIT_60S_MS = 500

function longScene(durationMs: number): SyncScene {
  return { start_ms: 0, end_ms: durationMs, audio_url: '/media/audio/long_mock.mp3' }
}

test('1c 前置：长音频 Mock 帧可进入音频同步', () => {
  assert.equal(canSyncAudio(longScene(60000)), true)
})

test('1c 单帧 60s：audio.currentTime 驱动的时间轴在 30s/60s 不漂', () => {
  const scene = longScene(60000)
  const limits = new Map<number, number>([
    [30000, LIMIT_30S_MS],
    [60000, LIMIT_60S_MS],
  ])

  // 浮点累加，模拟浏览器 audio.currentTime 的浮点秒（不是整数毫秒）。
  let audioSeconds = 0
  const readings: { at: number; observed: number; drift: number }[] = []

  for (let tick = 1; tick <= 1500; tick++) {
    audioSeconds += TICK_MS / 1000
    const observed = elapsedFromAudio(scene, audioSeconds)
    const at = tick * TICK_MS
    if (limits.has(at)) {
      const drift = Math.abs(observed - at)
      readings.push({ at, observed, drift })
      assert.ok(
        drift < limits.get(at)!,
        `${at}ms 处累计漂移 ${drift.toFixed(6)}ms 超出阈值 ${limits.get(at)}ms`,
      )
    }
  }

  assert.equal(readings.length, 2)
  console.log('  实测（单帧 60s）:', JSON.stringify(readings))
})

test('1c 多帧 60s：连续切帧后全局位置仍准确，不随帧数累积', () => {
  // 12 帧 × 5s = 60s，模拟真实长音频被切成多帧的情况。
  const scenes: SyncScene[] = Array.from({ length: 12 }, (_, i) => ({
    start_ms: i * 5000,
    end_ms: (i + 1) * 5000,
    audio_url: `/media/audio/seg_${i}.mp3`,
  }))
  const limits = new Map<number, number>([
    [30000, LIMIT_30S_MS],
    [60000, LIMIT_60S_MS],
  ])

  let elapsedMs = 0
  let sceneIdx = 0
  let audioSeconds = 0
  const readings: { at: number; observed: number; drift: number; frame: number }[] = []

  for (let tick = 1; tick <= 1500; tick++) {
    const scene = scenes[sceneIdx]
    audioSeconds += TICK_MS / 1000
    elapsedMs = elapsedFromAudio(scene, audioSeconds)

    // 帧末切帧（对应 handleAudioEnded）：下一帧音频从头播、全局位置落到其起点。
    if (elapsedMs >= scene.end_ms && sceneIdx < scenes.length - 1) {
      sceneIdx++
      audioSeconds = 0
      elapsedMs = scenes[sceneIdx].start_ms
    }

    const at = tick * TICK_MS
    if (limits.has(at)) {
      const drift = Math.abs(elapsedMs - at)
      readings.push({ at, observed: elapsedMs, drift, frame: sceneIdx })
      assert.ok(
        drift < limits.get(at)!,
        `${at}ms 处累计漂移 ${drift.toFixed(6)}ms 超出阈值 ${limits.get(at)}ms`,
      )
    }
  }

  assert.equal(readings.length, 2)
  console.log('  实测（多帧 60s）:', JSON.stringify(readings))
})

test('1c 长音频任意采样点：全局↔帧内偏移往返不丢毫秒', () => {
  const scenes: SyncScene[] = Array.from({ length: 12 }, (_, i) => ({
    start_ms: i * 5000,
    end_ms: (i + 1) * 5000,
    audio_url: `/media/audio/seg_${i}.mp3`,
  }))
  // 用非整除步长扫过整段，覆盖任意时刻的采样点，验证不随长度累积误差。
  for (let g = 0; g < 60000; g += 137) {
    const scene = scenes.find((s) => g >= s.start_ms && g < s.end_ms)!
    const within = sceneAudioSeconds(g, scene)
    assert.equal(elapsedFromAudio(scene, within), g)
  }
})

test('1c 防退化：把全局时间误当帧内偏移会在第二帧起严重错位', () => {
  const later: SyncScene = {
    start_ms: 30000,
    end_ms: 60000,
    audio_url: '/media/audio/seg_6.mp3',
  }
  // 正确：全局 32s → 帧内 2s → 还原回 32s。
  assert.equal(sceneAudioSeconds(32000, later), 2)
  assert.equal(elapsedFromAudio(later, 2), 32000)
  // 错误示范：把全局 32s 当帧内秒，会被夹到帧末，字幕跳到 60s（错 28 秒）。
  const wrong = elapsedFromAudio(later, 32)
  assert.equal(wrong, later.end_ms)
  assert.ok(Math.abs(wrong - 32000) > LIMIT_60S_MS)
})
