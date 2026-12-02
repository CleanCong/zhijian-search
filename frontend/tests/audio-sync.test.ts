/**
 * 播放器真实音频同步：帧内偏移，而不是全局时间。
 * 运行：npm run test:audio
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  canSyncAudio,
  elapsedFromAudio,
  isSeekInScene,
  sceneAudioSeconds,
} from '../src/components/player/audioSync'
import type { SyncScene } from '../src/components/player/audioSync'

const second: SyncScene = {
  start_ms: 5200,
  end_ms: 10000,
  audio_url: '/media/audio/tts_second',
}

test('sceneAudioSeconds：用帧内偏移，不能把全局时间当音频时间', () => {
  assert.equal(sceneAudioSeconds(7000, second), 1.8)
  assert.notEqual(sceneAudioSeconds(7000, second), 7)
})

test('sceneAudioSeconds：帧外位置被夹到 0 或帧末', () => {
  assert.equal(sceneAudioSeconds(1000, second), 0)
  assert.equal(sceneAudioSeconds(15000, second), 4.8)
})

test('elapsedFromAudio：真实音频进度还原成全局播放位置', () => {
  assert.equal(elapsedFromAudio(second, 1.8), 7000)
  assert.equal(elapsedFromAudio(second, 0), 5200)
})

test('elapsedFromAudio：音频比时间窗长/短都不会越帧', () => {
  assert.equal(elapsedFromAudio(second, 99), 10000)
  assert.equal(elapsedFromAudio(second, -3), 5200)
})

test('往返换算不丢毫秒', () => {
  for (const ms of [5200, 6100, 7777, 9999]) {
    assert.equal(elapsedFromAudio(second, sceneAudioSeconds(ms, second)), ms)
  }
})

test('canSyncAudio：只有带地址且时间窗有效的帧才同步', () => {
  assert.equal(canSyncAudio(second), true)
  assert.equal(canSyncAudio({ ...second, audio_url: null }), false)
  assert.equal(canSyncAudio({ ...second, start_ms: 100, end_ms: 100 }), false)
  assert.equal(canSyncAudio(undefined), false)
})

test('isSeekInScene：跨帧跳转交给切帧逻辑', () => {
  assert.equal(isSeekInScene(7000, second), true)
  assert.equal(isSeekInScene(5200, second), true)
  assert.equal(isSeekInScene(10000, second), false)
  assert.equal(isSeekInScene(4000, second), false)
})

test('第一帧的起点是 0，偏移等于全局时间', () => {
  const first: SyncScene = { start_ms: 0, end_ms: 5200, audio_url: '/media/audio/tts_first' }
  assert.equal(sceneAudioSeconds(3000, first), 3)
  assert.equal(elapsedFromAudio(first, 3), 3000)
})
