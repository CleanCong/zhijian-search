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
