import { useEffect, useMemo, useState } from 'react'
import scriptData from '../../mock/script.json'
import type { Depth, Scene } from '../../types/ui'
import { normalizeScriptMap } from '../../types/ui'

const scripts = normalizeScriptMap(scriptData)

/**
 * 播放器状态：时间轴完全以后端给的毫秒数为准，
 * 帧判定只读场景的 start_ms / end_ms，前端不自己推算分段。
 */
export function usePlayer(initialDepth: Depth = 'beginner') {
  const [depth, setDepth] = useState<Depth>(initialDepth)
  const [playing, setPlaying] = useState(false)
  const [elapsedMs, setElapsedMs] = useState(0)

  const script = scripts[depth]
  const scenes: Scene[] = script.scenes
  const totalDurationMs = script.total_duration_ms

  const currentIndex = useMemo(() => {
    const found = scenes.findIndex(
      (scene) => elapsedMs >= scene.start_ms && elapsedMs < scene.end_ms,
    )
    return found === -1 ? scenes.length - 1 : found
  }, [scenes, elapsedMs])

  const currentScene = scenes[currentIndex]

  useEffect(() => {
    if (!playing) return

    const startedAt = performance.now() - elapsedMs
    const timer = window.setInterval(() => {
      const next = performance.now() - startedAt
      if (next >= totalDurationMs) {
        setElapsedMs(totalDurationMs)
        setPlaying(false)
      } else {
        setElapsedMs(next)
      }
    }, 50)

    return () => window.clearInterval(timer)
    // elapsedMs 只在开始播放时作为起点读取，播放中不应重建计时器
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, totalDurationMs])

  const seek = (ms: number) => {
    setElapsedMs(Math.max(0, Math.min(ms, totalDurationMs)))
  }

  const togglePlay = () => {
    if (elapsedMs >= totalDurationMs) setElapsedMs(0)
    setPlaying((prev) => !prev)
  }

  const changeDepth = (next: Depth) => {
    setDepth(next)
    setElapsedMs(0)
    setPlaying(false)
  }

  return {
    depth,
    changeDepth,
    playing,
    togglePlay,
    elapsedMs,
    seek,
    scenes,
    currentIndex,
    currentScene,
    totalDurationMs,
    title: script.title,
  }
}
