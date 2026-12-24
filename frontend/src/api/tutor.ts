/**
 * AI家庭教師の API。
 * 返答はストリーミング（Server-Sent Events）で少しずつ届くので、専用の読み取り処理を持つ。
 */
import { api, json } from './client'
import { postSSE } from './sse'
import type { TutorMode } from '../features/tutor/modes'

export interface EvaluationResult {
  recorded: boolean
  note: string | null
  mastery_before: number | null
  mastery_after: number | null
  new_weak_points: string[]
  repeated_weak_points: string[]
  resolved_weak_points: string[]
}

export interface Claim {
  statement: string
  verdict: 'correct' | 'incorrect' | 'unclear'
  correction: string
}

export interface Evaluation {
  evaluable?: boolean
  score?: number
  claims?: Claim[]
  missing_points?: string[]
  confidence?: 'high' | 'medium' | 'low'
  model_note?: string | null
  result?: EvaluationResult
  error?: string
}

/** 出題モードのボタン操作：ヒント / 解答を見る / 次の問題 / 採点に異議 */
export type DrillAction = 'hint' | 'answer' | 'next' | 'dispute'
export type SendAction = 'next_hint' | 'reveal' | DrillAction

export interface DrillState {
  session_id: number
  problem_open: boolean
  hints_left: number
  has_topic: boolean
  can_dispute: boolean
  verdict?: 'correct' | 'partial' | 'incorrect' | 'dont_know' | 'off_topic' | 'unclear' | 'ungraded'
  confidence?: 'high' | 'medium' | 'low'
  problem_score?: number
  result?: EvaluationResult
}

export interface MessageMeta {
  action?: SendAction
  drill?: DrillState
  hint_stage?: number
  evaluation?: Evaluation
  interrupted?: boolean
  error?: string
}

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  mode: TutorMode
  meta: MessageMeta
  created_at: string
}

export interface ConversationSummary {
  id: number
  title: string
  mode: TutorMode
  subject_id: number | null
  unit_id: number | null
  updated_at: string
}

export interface ConversationDetail extends ConversationSummary {
  summary: string | null
  messages: ChatMessage[]
}

export interface WeakPoint {
  id: number
  subject_id: number
  unit_id: number | null
  description: string
  times_seen: number
  status: 'open' | 'resolved'
}

export interface LearnerSummary {
  subject_id: number | null
  unit_id: number | null
  mastery: number | null
  level: 'basic' | 'standard' | 'advanced'
  level_label: string
  weak_points: WeakPoint[]
}

export interface SendBody {
  content: string
  mode: TutorMode
  subject_id: number | null
  unit_id: number | null
  action?: SendAction
}

/** サーバーから届くイベントの種類 */
export type TutorEvent =
  | { event: 'user_message'; data: ChatMessage }
  | { event: 'delta'; data: { text: string } }
  | { event: 'assistant_message'; data: ChatMessage }
  | { event: 'evaluating'; data: Record<string, never> }
  | { event: 'evaluation'; data: { evaluation: Evaluation } }
  | { event: 'error'; data: { message: string; removed_message_id?: number } }
  | { event: 'done'; data: Record<string, never> }

export const tutorApi = {
  list: () => api<ConversationSummary[]>('/conversations'),
  get: (id: number) => api<ConversationDetail>(`/conversations/${id}`),
  create: (body: { mode: TutorMode; subject_id: number | null; unit_id: number | null }) =>
    api<ConversationDetail>('/conversations', { method: 'POST', body: json(body) }),
  rename: (id: number, title: string) =>
    api<ConversationSummary>(`/conversations/${id}`, { method: 'PATCH', body: json({ title }) }),
  remove: (id: number) => api<void>(`/conversations/${id}`, { method: 'DELETE' }),
  learnerSummary: (subjectId: number | null, unitId: number | null) => {
    const q = new URLSearchParams()
    if (subjectId) q.set('subject_id', String(subjectId))
    if (unitId) q.set('unit_id', String(unitId))
    return api<LearnerSummary>(`/learner/summary?${q}`)
  },
  resolveWeakPoint: (id: number) =>
    api<WeakPoint>(`/weak-points/${id}`, { method: 'PATCH', body: json({ status: 'resolved' }) }),
}

/**
 * メッセージを送り、届いたイベントを1つずつ onEvent に渡す。
 *
 * SSE の形式：
 *   event: delta
 *   data: {"text": "こんに"}
 *   （空行で1イベントの終わり）
 */
export function streamMessage(
  conversationId: number,
  body: SendBody,
  onEvent: (e: TutorEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  return postSSE(`/conversations/${conversationId}/messages`, body, (e) => onEvent(e as TutorEvent), signal)
}