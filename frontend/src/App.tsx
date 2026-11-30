// 页面框架：项目名称位置 + 问题标题 + 播放器。
// 第 3 步会在播放器下方填充知识展示区。
import { APP_NAME } from './config'
import Player from './components/player/Player'
import KnowledgePanel from './components/knowledge/KnowledgePanel'
import scriptData from './mock/script.json'
import type { Depth, Script } from './types/ui'

const title = (scriptData as unknown as Record<Depth, Script>).beginner.title

export default function App() {
  return (
    <main className="app-shell">
      <header className="app-header">
        <span className="app-name">{APP_NAME}</span>
        <span className="demo-flag">演示数据</span>
      </header>

      <h1 className="question">{title}</h1>

      <Player />

      <KnowledgePanel />
    </main>
  )
}
