import type { Scene } from '../../types/ui'

/** 同步只需要这几列，便于脱离 React 单独测试。 */
export type SyncScene = Pick<Scene, 'start_ms' | 'end_ms' | 'audio_url'>

/** 时间轴以毫秒为准，换算成秒只发生在设置 audio.currentTime 的那一刻。 */
export const MS_PER_SECOND = 1000

/**
 * 全局播放位置 → 当前帧内的音频时间。
 *
 * 不能用 elapsedMs / 1000：那是整份脚本的时间，第二帧开始就会跳到音频末尾。
 */
export function sceneAudioSeconds(elapsedMs: number, scene: SyncScene): number {
  const window = Math.max(0, scene.end_ms - scene.start_ms)
  const offsetMs = Math.min(Math.max(elapsedMs - scene.start_ms, 0), window)
  return offsetMs / MS_PER_SECOND
}

/**
 * 当前帧的音频进度 → 全局播放位置。
 * 有音频时以真实 audio.currentTime 为同步基准，字幕/时间轴都跟着它走。
 */
export function elapsedFromAudio(scene: SyncScene, audioSeconds: number): number {
  const window = Math.max(0, scene.end_ms - scene.start_ms)
  const offsetMs = Math.min(Math.max(audioSeconds * MS_PER_SECOND, 0), window)
  return scene.start_ms + offsetMs
}

/** 只有带可播放地址、且时间窗有效的帧才进入音频同步。 */
export function canSyncAudio(scene: SyncScene | undefined): boolean {
  if (!scene) return false
  return Boolean(scene.audio_url) && scene.end_ms > scene.start_ms
}

/** 用户跳转是否落在当前帧内；跨帧交给帧切换逻辑重新定位音频。 */
export function isSeekInScene(ms: number, scene: SyncScene): boolean {
  return ms >= scene.start_ms && ms < scene.end_ms
}

/* ── B-M2-1a 音频异常四态 ─────────────────────────────── */

/** 有音频地址的帧才进入这四态；无音频帧用 null 表示，不显示音频提示。 */
export type AudioStatus = 'loading' | 'playing' | 'failed' | 'unsupported'

export const AUDIO_STATUS_LABEL: Record<AudioStatus, string> = {
  loading: '音频加载中',
  playing: '',
  failed: '本段音频加载失败',
  unsupported: '浏览器不支持该音频格式',
}

/** 只有加载失败值得重试；格式不支持点了也没用。 */
export function canRetryAudio(status: AudioStatus | null): boolean {
  return status === 'failed'
}

/** 无音频地址的帧不进入音频状态机。 */
export function audioStatusFor(
  scene: SyncScene | undefined,
  phase: AudioStatus,
): AudioStatus | null {
  return canSyncAudio(scene) ? phase : null
}

/** 浏览器大多不支持的容器；C 的 URL 是 .mp3，不会命中。 */
const KNOWN_UNSUPPORTED_EXT = /\.(flac|aiff?|wma|opus|m4a|aac|webm|oga)(\?|$)/i

/**
 * MediaError → failed / unsupported。
 *
 * 浏览器对 404、CORS、格式不支持常常都报 code=4，无法可靠区分。
 * 保守策略：解码错误(3) 或明确的不支持扩展名 → unsupported（不重试）；
 * 其余（含 404 的 .mp3、网络错误 2）→ failed（可重试）。
 * 无论哪一种，状态机都不阻塞播放，按旁白时长继续走。
 */
export function classifyAudioError(
  code: number | undefined,
  url: string | null | undefined,
): Extract<AudioStatus, 'failed' | 'unsupported'> {
  if (code === 3) return 'unsupported'
  if (code === 4 && typeof url === 'string' && KNOWN_UNSUPPORTED_EXT.test(url)) {
    return 'unsupported'
  }
  return 'failed'
}
