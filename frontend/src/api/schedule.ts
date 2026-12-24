/** 学習スケジュールの API と型。サーバーの app/schemas/schedule.py と対応する。 */
import { api, json } from './client'
import { postSSE } from './sse'
import type { SelfRating } from './types'

export type TaskKind = 'learn' | 'practice' | 'review' | 'final'
export type TaskStatus = 'todo' | 'done' | 'skipped'

export const TASK_KIND_LABEL: Record<TaskKind, string> = {
  learn: '学習',
  practice: '演習',
  review: '復習',
  final: '直前復習',
}

export interface PlanTask {
  id: number
  exam_id: number
  date: string // YYYY-MM-DD
  order: number
  subject_id: number
  scope_item_id: number | null
  unit_id: number | null
  kind: TaskKind
  title: string
  detail: string
  detail_source: 'template' | 'ai'
  planned_minutes: number
  actual_minutes: number
  status: TaskStatus
  carried_over: boolean
}

export interface TodayTask extends PlanTask {
  exam_name: string
}

export interface ExamProgress {
  planned_minutes: number
  done_minutes: number
  behind_count: number
  behind_minutes: number
  template_days: number
}

export interface ExamSummary {
  id: number
  name: string
  exam_date: string
  daily_minutes: number
  days_left: number
  progress: ExamProgress
}

export interface ExamDetail extends ExamSummary {
  warnings: string[]
  planned_at: string | null
  subjects: {
    id: number
    subject_id: number
    self_rating: SelfRating
    items: { id: number; title: string; unit_id: number | null }[]
  }[]
  tasks: PlanTask[]
}

export interface ExamCreateBody {
  name: string
  exam_date: string
  daily_minutes: number
  subjects: { subject_id: number; self_rating: SelfRating; scope_text: string }[]
}

export type DetailEvent =
  | { event: 'start'; data: { total: number; model: string } }
  | { event: 'day'; data: { date: string; ok: boolean; tasks: PlanTask[] } }
  | { event: 'error'; data: { message: string } }
  | { event: 'done'; data: { written_days: number; remaining_days: number } }

export const scheduleApi = {
  listExams: () => api<ExamSummary[]>('/exams'),
  getExam: (id: number) => api<ExamDetail>(`/exams/${id}`),
  createExam: (body: ExamCreateBody) => api<ExamDetail>('/exams', { method: 'POST', body: json(body) }),
  updateExam: (id: number, body: Partial<Pick<ExamDetail, 'name' | 'exam_date' | 'daily_minutes'>>) =>
    api<ExamDetail>(`/exams/${id}`, { method: 'PATCH', body: json(body) }),
  removeExam: (id: number) => api<void>(`/exams/${id}`, { method: 'DELETE' }),
  replan: (id: number) => api<ExamDetail>(`/exams/${id}/replan`, { method: 'POST' }),
  todayTasks: () => api<TodayTask[]>('/plan-tasks'),
  updateTask: (id: number, body: { status?: TaskStatus; actual_minutes?: number }) =>
    api<PlanTask>(`/plan-tasks/${id}`, { method: 'PATCH', body: json(body) }),
}

/** AI に今日から days 日分の学習内容を書かせる。1日書けるごとに onEvent が呼ばれる。 */
export function streamDetails(
  examId: number,
  days: number,
  onEvent: (e: DetailEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  return postSSE(`/exams/${examId}/details?days=${days}`, undefined, (e) => onEvent(e as DetailEvent), signal)
}

/** "2026-12-03" → Date（ローカル時刻の0時）。new Date("2026-12-03") は UTC 扱いになるので使わない */
export function parseDate(s: string): Date {
  const [y, m, d] = s.split('-').map(Number)
  return new Date(y, m - 1, d)
}

export function toDateString(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export function formatDay(s: string): string {
  return parseDate(s).toLocaleDateString('ja-JP', { month: 'numeric', day: 'numeric', weekday: 'short' })
}

export function formatMinutes(min: number): string {
  const h = Math.floor(min / 60)
  const m = min % 60
  if (h && m) return `${h}時間${m}分`
  return h ? `${h}時間` : `${m}分`
}
