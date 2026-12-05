import { usePlayer } from './usePlayer'
import { AUDIO_STATUS_LABEL, canRetryAudio } from './audioSync'
import { track } from '../../analytics/events'
import type { Depth, Script } from '../../types/ui'

const DEPTHS: { key: Depth; label: string }[] = [
  { key: 'beginner', label: '入门' },
  { key: 'advanced', label: '进阶' },
  { key: 'professional', label: '专业' },
]

const VISUAL_LABELS: Record<string, string> = {
  illustration: '示意',
  diagram: '图解',
  comparison: '对照',
}

function formatTime(ms: number) {
  const seconds = Math.floor(ms / 1000)
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`
}

export default function Player({
  scripts,
}: {
  /** 真实任务的脚本。不传则播演示数据 */
  scripts?: Record<Depth, Script>
}) {
  const player = usePlayer('beginner', scripts)
  const scene = player.currentScene
  const status = player.audioStatus
  const showRetry = canRetryAudio(status)

  const togglePlay = () => {
    // 只在「暂停 → 播放」记一次；切帧、切深度、重试都不算打开讲解。
    if (!player.playing) {
      track('explanation_opened', {
        scene_index: player.currentIndex,
        depth: player.depth,
      })
    }
    player.togglePlay()
  }

  return (
    <section className="player" aria-label="讲解播放器">
      <div className="player-head">
        <div className="depth-switch" role="group" aria-label="讲解深度">
          {DEPTHS.map((item) => (
            <button
              key={item.key}
              type="button"
              className={`depth-item${player.depth === item.key ? ' is-active' : ''}`}
              aria-pressed={player.depth === item.key}
              onClick={() => player.changeDepth(item.key)}
            >
              {item.label}
            </button>
          ))}
        </div>
        <span className="time-readout">
          {formatTime(player.elapsedMs)} / {formatTime(player.totalDurationMs)}
        </span>
      </div>

      <div className="stage">
        <div className="stage-visual">
          <span className="stage-index">{String(player.currentIndex + 1).padStart(2, '0')}</span>
          <span className="stage-kind">
            {VISUAL_LABELS[scene.visual.type] ?? scene.visual.type}
          </span>
          <span className="stage-note">{scene.visual.description}</span>
        </div>
        <p className="subtitle" aria-live="polite">
          {scene.subtitle}
        </p>
        {/* 只用后端返回的 audio_url，不拼本地路径；无音频时不挂载元素。 */}
        {scene.audio_url && (
          <audio
            key={player.audioNonce}
            ref={player.audioRef}
            src={scene.audio_url}
            preload="metadata"
            onCanPlay={player.handleAudioReady}
            onError={(event) => player.reportAudioError(event.currentTarget.error?.code)}
            onEnded={player.handleAudioEnded}
          />
        )}
        {status && status !== 'playing' && (
          <p className="audio-status" data-status={status} role="status">
            <span>{AUDIO_STATUS_LABEL[status]}</span>
            {showRetry && (
              <button type="button" className="audio-retry" onClick={player.retryAudio}>
                重试
              </button>
            )}
          </p>
        )}
      </div>

      <div className="timeline" role="group" aria-label="分帧时间轴">
        {player.scenes.map((item, index) => {
          const width = ((item.end_ms - item.start_ms) / player.totalDurationMs) * 100
          const state =
            index < player.currentIndex
              ? 'is-past'
              : index === player.currentIndex
                ? 'is-current'
                : 'is-future'
          return (
            <button
              key={item.scene_id}
              type="button"
              className={`timeline-seg ${state}`}
              style={{ width: `${width}%` }}
              onClick={() => player.seek(item.start_ms)}
              aria-label={`跳到第 ${index + 1} 帧`}
              title={item.subtitle}
            >
              <span>{index + 1}</span>
            </button>
          )
        })}
      </div>

      <div className="player-controls">
        <button type="button" className="play-button" onClick={togglePlay}>
          {player.playing ? '暂停' : '播放'}
        </button>
        <span className="frame-count">
          第 {player.currentIndex + 1} / {player.scenes.length} 帧
        </span>
        <span className="narration">{scene.narration}</span>
      </div>
    </section>
  )
}
