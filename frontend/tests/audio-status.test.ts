/**
 * B-M2-1a 音频异常四态：分类规则与显隐条件。
 * 运行：npm run test:audio-status
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  AUDIO_STATUS_LABEL,
  audioStatusFor,
  canRetryAudio,
  classifyAudioError,
} from '../src/components/player/audioSync'
import type { SyncScene } from '../src/components/player/audioSync'

const withAudio: SyncScene = {
  start_ms: 0,
  end_ms: 5200,
  audio_url: '/media/audio/tts_first.mp3',
}
const noAudio: SyncScene = { start_ms: 0, end_ms: 5200, audio_url: null }

test('四态文案：loading / failed / unsupported 都有明确提示，playing 不提示', () => {
  assert.match(AUDIO_STATUS_LABEL.loading, /加载中/)
  assert.match(AUDIO_STATUS_LABEL.failed, /失败/)
  assert.match(AUDIO_STATUS_LABEL.unsupported, /不支持/)
  assert.equal(AUDIO_STATUS_LABEL.playing, '')
})

test('audioStatusFor：无音频帧不进入状态机', () => {
  assert.equal(audioStatusFor(noAudio, 'failed'), null)
  assert.equal(audioStatusFor(undefined, 'unsupported'), null)
  assert.equal(audioStatusFor(withAudio, 'loading'), 'loading')
  assert.equal(audioStatusFor(withAudio, 'playing'), 'playing')
})

test('classifyAudioError：404 / 网络错误归 failed，可重试', () => {
  assert.equal(classifyAudioError(4, '/media/audio/tts_first.mp3'), 'failed')
  assert.equal(classifyAudioError(2, '/media/audio/tts_first.mp3'), 'failed')
  assert.equal(classifyAudioError(undefined, '/media/audio/tts_first.mp3'), 'failed')
})

test('classifyAudioError：解码错误与明确不支持的格式归 unsupported', () => {
  assert.equal(classifyAudioError(3, '/media/audio/tts_first.mp3'), 'unsupported')
  assert.equal(classifyAudioError(4, '/media/audio/tts_first.flac'), 'unsupported')
  assert.equal(classifyAudioError(4, '/media/audio/tts_first.aac?x=1'), 'unsupported')
})

test('canRetryAudio：只有 failed 可重试，unsupported 不重试', () => {
  assert.equal(canRetryAudio('failed'), true)
  assert.equal(canRetryAudio('unsupported'), false)
  assert.equal(canRetryAudio('loading'), false)
  assert.equal(canRetryAudio('playing'), false)
  assert.equal(canRetryAudio(null), false)
})

test('关键回归：404 的 mp3 不能判成「格式不支持」，必须给出可重试文案', () => {
  const status = classifyAudioError(4, '/media/audio/missing.mp3')
  assert.equal(status, 'failed')
  assert.ok(AUDIO_STATUS_LABEL[status].length > 0)
  assert.equal(canRetryAudio(status), true)
})

test('404 帧不永久卡死：failed 可重试，换到下一帧回到 loading 重新尝试', () => {
  const failed = classifyAudioError(4, '/media/audio/missing.mp3')
  // failed 态仍属可显示状态（不白屏），且可重试。
  assert.equal(audioStatusFor(withAudio, failed), 'failed')
  assert.equal(canRetryAudio(failed), true)
  // 换帧后状态机回到 loading，给新音频一次机会——不会永久停在 failed。
  assert.equal(audioStatusFor(withAudio, 'loading'), 'loading')
  // unsupported 帧没有重试按钮，但同样走计时器，不阻塞切下一帧。
  assert.equal(audioStatusFor(withAudio, 'unsupported'), 'unsupported')
  assert.equal(canRetryAudio('unsupported'), false)
})
