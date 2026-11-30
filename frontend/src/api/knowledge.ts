import { request } from './client'

export interface HealthData {
  status: string
  service: string
  version: string
  schema_version: string
  python: string
  server_time: string
  features: {
    generations: boolean
    packages: boolean
    dialogue: boolean
    tts: boolean
  }
}

/** 联调第一步：确认后端活着。 */
export function health() {
  return request<HealthData>('/health')
}

/** 取知识包。 */
export function getPackage(packageId: string) {
  return request<unknown>(`/packages/${encodeURIComponent(packageId)}`)
}

/** 取关联问题。 */
export function getRelated(packageId: string) {
  return request<unknown>(`/packages/${encodeURIComponent(packageId)}/related`)
}
