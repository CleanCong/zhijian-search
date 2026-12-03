import { useEffect, useMemo, useRef, useState } from 'react'
import scriptData from '../../mock/script.json'
import type { Depth, Scene, Script } from '../../types/ui'
import { normalizeScriptMap } from '../../types/ui'
import {
  audioStatusFor,
  canSyncAudio,
  classifyAudioError,
  elapsedFromAudio,
  isSeekInScene,
  sceneAudioSeconds,
  type AudioStatus,
} from './audioSync'

// 没有真实任务时用的演示脚本
const mockScripts = normalizeScriptMap(scriptData)

/**
 * 播放器状态：时间轴完全以后端给的毫秒数为准，
 * 帧判定只读场景的 start_ms / end_ms，前端不自己推算分段。
 *
 * 有音频的帧：以真实 audio.currentTime 为同步基准，计时器停摆；
 * 无音频的帧：维持原计时器，界面照常可播。
 */
export function usePlayer(
  initialDepth: Depth = 'beginner',
  /**
   * 真实任务的脚本。不传则用 Mock —— 保证页面在没接任务时也能开。
   * 三档深度都要有，缺的档位由调用方补齐（后端 switchDepth 只返回当前档）。
   */
  sourceScripts?: Record<Depth, Script>,
) {
  const scripts = sourceScripts ?? mockScripts
  const [depth, setDepth] = useState<Depth>(initialDepth)
  const [playing, setPlaying] = useState(false)
  const [elapsedMs, setElapsedMs] = useState(0)
  // B-M2-1a：四态替换原来的布尔 audioFailed。
  const [audioPhase, setAudioPhase] = useState<AudioStatus>('loading')
  const [audioNonce, setAudioNonce] = useState(0)
  const [seekRequest, setSeekRequest] = useState<{ ms: number; token: number } | null>(null)

  const audioRef = useRef<HTMLAudioElement | null>(null)
  const elapsedRef = useRef(elapsedMs)
  const seekTokenRef = useRef(0)
  elapsedRef.current = elapsedMs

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
  // 只有真正能播（ready）才让音频驱动时间轴；loading/failed/unsupported 一律走计时器，不阻塞播放。
  const useAudioClock = canSyncAudio(currentScene) && audioPhase === 'playing'
  const audioStatus = audioStatusFor(currentScene, audioPhase)

  // 无音频帧：沿用计时器。起点只在播放开始/切帧时读取，不随进度重建。
  useEffect(() => {
    if (!playing || useAudioClock) return

    const startedAt = performance.now() - elapsedRef.current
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
  }, [playing, useAudioClock, totalDurationMs])

  // 有音频帧：真实音频进度驱动全局位置，字幕与时间轴跟着它走。
  useEffect(() => {
    if (!playing || !useAudioClock) return

    let frame = 0
    const tick = () => {
      const audio = audioRef.current
      if (audio) {
        const next = elapsedFromAudio(currentScene, audio.currentTime)
        setElapsedMs(next)
        if (next >= totalDurationMs) setPlaying(false)
      }
      frame = window.requestAnimationFrame(tick)
    }
    frame = window.requestAnimationFrame(tick)
    return () => window.cancelAnimationFrame(frame)
  }, [playing, useAudioClock, currentScene, totalDurationMs])

  // 播放/暂停与切帧：src 变化时重新触发 play，否则浏览器会停在新帧开头。
  useEffect(() => {
    const audio = audioRef.current
    if (!audio) return
    if (playing && useAudioClock) {
      void audio.play().catch(() => setAudioPhase('failed'))
    } else {
      audio.pause()
    }
  }, [playing, useAudioClock, currentScene?.audio_url])

  // 换帧或换深度时重置为 loading，给新音频一次机会。
  useEffect(() => {
    setAudioPhase('loading')
  }, [currentScene?.scene_id, currentScene?.audio_url, depth])

  // 切帧后把音频定位到「全局位置 - 本帧起点」，不是全局位置本身。
  useEffect(() => {
    if (!useAudioClock) return
    const audio = audioRef.current
    if (!audio) return
    const target = sceneAudioSeconds(elapsedRef.current, currentScene)
    if (Math.abs(audio.currentTime - target) > 0.05) audio.currentTime = target
  }, [currentScene?.scene_id, currentScene?.audio_url, useAudioClock])

  // 用户主动跳转：只处理落在当前帧内的情况，跨帧由上面的切帧逻辑接管。
  useEffect(() => {
    if (!seekRequest) return
    const audio = audioRef.current
    if (audio && useAudioClock && isSeekInScene(seekRequest.ms, currentScene)) {
      audio.currentTime = sceneAudioSeconds(seekRequest.ms, currentScene)
    }
    setSeekRequest(null)
  }, [seekRequest, useAudioClock, currentScene])

  const requestSeek = (ms: number) => {
    seekTokenRef.current += 1
    setSeekRequest({ ms, token: seekTokenRef.current })
  }

  const seek = (ms: number) => {
    const target = Math.max(0, Math.min(ms, totalDurationMs))
    elapsedRef.current = target
    setElapsedMs(target)
    requestSeek(target)
  }

  const togglePlay = () => {
    if (elapsedMs >= totalDurationMs) {
      elapsedRef.current = 0
      setElapsedMs(0)
      requestSeek(0)
    }
    setPlaying((prev) => !prev)
  }

  const changeDepth = (next: Depth) => {
    setDepth(next)
    elapsedRef.current = 0
    setElapsedMs(0)
    setPlaying(false)
    setAudioPhase('loading')
    setSeekRequest(null)
  }

  const handleAudioEnded = () => {
    if (!currentScene) return
    elapsedRef.current = currentScene.end_ms
    setElapsedMs(currentScene.end_ms)
    if (currentScene.end_ms >= totalDurationMs) setPlaying(false)
  }

  /** audio canplay 事件：音频就绪，切到 playing 时钟。 */
  const handleAudioReady = () => setAudioPhase('playing')

  /** audio error 事件：按 MediaError.code 分类 failed / unsupported。 */
  const reportAudioError = (code?: number) => {
    setAudioPhase(classifyAudioError(code, currentScene?.audio_url))
  }

  /** failed 态重试：只换 nonce 触发 audio 元素重新挂载，绝不改后端给的 URL。 */
  const retryAudio = () => {
    setAudioNonce((n) => n + 1)
    setAudioPhase('loading')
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
    audioRef,
    audioStatus,
    audioNonce,
    useAudioClock,
    handleAudioEnded,
    handleAudioReady,
    reportAudioError,
    retryAudio,
  }
}
