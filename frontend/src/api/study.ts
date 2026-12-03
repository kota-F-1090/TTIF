/** 勉強の記録（タイマー）と集計の API。サーバーの app/schemas/study.py と対応する。 */
import { api, json } from './client'
import type { PlanTask } from './schedule'

export interface StudySession {
  id: number
  subject_id: number | null
  plan_task_id: number | null
  started_at: string
  ended_at: string
  study_date: string
  planned_seconds: number
  actual_seconds: number
  note: string
}

export interface SessionCreateBody {
  subject_id: number | null
  plan_task_id: number | null
  started_at: string // ISO（タイムゾーン付き）
  ended_at: string
  planned_seconds: number
  actual_seconds: number
  complete_task: boolean
  note?: string
}

export interface SubjectMinutes {
  subject_id: number | null
  minutes: number
}

export interface DayStat {
  date: string
  total_minutes: number
  subjects: SubjectMinutes[]
}

export interface WeekStat {
  week_start: string
  total_minutes: number
  subjects: SubjectMinutes[]
}

export interface SubjectStat extends SubjectMinutes {
  sessions: number
}

export interface StudySummary {
  today_minutes: number
  week_minutes: number
  streak_days: number
  total_minutes: number
  session_count: number
  today_subjects: SubjectMinutes[]
}

export const studyApi = {
  saveSession: (body: SessionCreateBody) =>
    api<{ session: StudySession; task: PlanTask | null }>('/study-sessions', {
      method: 'POST',
      body: json(body),
    }),
  recentSessions: (limit = 20) => api<StudySession[]>(`/study-sessions?limit=${limit}`),
  removeSession: (id: number) => api<void>(`/study-sessions/${id}`, { method: 'DELETE' }),
  summary: () => api<StudySummary>('/stats/summary'),
  daily: (days = 14) => api<DayStat[]>(`/stats/daily?days=${days}`),
  weekly: (weeks = 8) => api<WeekStat[]>(`/stats/weekly?weeks=${weeks}`),
  bySubject: (days = 30) => api<SubjectStat[]>(`/stats/subjects?days=${days}`),
}

/** 秒 → "25:00" / "1:05:00" */
export function formatClock(totalSeconds: number): string {
  const sec = Math.max(0, Math.floor(totalSeconds))
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  const s = sec % 60
  const pad = (n: number) => String(n).padStart(2, '0')
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`
}
