/** API ごとの呼び出し関数。画面からはここの関数を使う。 */

import { api, json } from './client'
import type { AppSettings, LLMStatus, SelfRating, Subject, SubjectColor, Unit } from './types'

export const systemApi = {
  health: () => api<{ status: string; db_path: string }>('/health'),
  llmStatus: () => api<LLMStatus>('/llm/status'),
  getSettings: () => api<AppSettings>('/settings'),
  updateSettings: (body: Partial<AppSettings>) => api<AppSettings>('/settings', { method: 'PUT', body: json(body) }),
}

export const subjectsApi = {
  list: () => api<Subject[]>('/subjects'),
  create: (body: { name: string; color: SubjectColor; self_rating?: SelfRating }) =>
    api<Subject>('/subjects', { method: 'POST', body: json(body) }),
  update: (id: number, body: Partial<Pick<Subject, 'name' | 'color' | 'self_rating'>>) =>
    api<Subject>(`/subjects/${id}`, { method: 'PATCH', body: json(body) }),
  remove: (id: number) => api<void>(`/subjects/${id}`, { method: 'DELETE' }),
  addUnit: (subjectId: number, body: { name: string; self_rating?: SelfRating }) =>
    api<Unit>(`/subjects/${subjectId}/units`, { method: 'POST', body: json(body) }),
  updateUnit: (id: number, body: Partial<Pick<Unit, 'name' | 'self_rating'>>) =>
    api<Unit>(`/units/${id}`, { method: 'PATCH', body: json(body) }),
  removeUnit: (id: number) => api<void>(`/units/${id}`, { method: 'DELETE' }),
}
