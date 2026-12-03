/**
 * B-M2-1b 刷新恢复：task_id 的 URL 读写。
 *
 * 抽成纯函数，脱离 React / window 也能测试。App 负责在提交成功时写入、
 * 挂载时读取；KnowledgePanel 自己也会从 URL 读（那边保持原样）。
 */

export const TASK_ID_PARAM = 'task_id'

/** 从查询串读 task_id。search 可传 location.search（含前导 ?）。 */
export function readTaskIdFromSearch(search: string): string {
  if (!search) return ''
  const raw = search.startsWith('?') ? search.slice(1) : search
  return new URLSearchParams(raw).get(TASK_ID_PARAM) ?? ''
}

/**
 * 把 task_id 写进当前 URL（replaceState，不新增历史记录）。
 * 保留其余查询参数（如 ?demo=display），只覆盖 task_id 一项。
 * 返回新的 search 字符串，便于断言。
 */
export function writeTaskIdToUrl(taskId: string, search: string): string {
  const raw = search.startsWith('?') ? search.slice(1) : search
  const params = new URLSearchParams(raw)
  if (taskId) params.set(TASK_ID_PARAM, taskId)
  else params.delete(TASK_ID_PARAM)
  const next = params.toString()
  const nextSearch = next ? `?${next}` : ''
  if (typeof window !== 'undefined') {
    const url = `${window.location.pathname}${nextSearch}${window.location.hash}`
    window.history.replaceState(window.history.state, '', url)
  }
  return nextSearch
}
