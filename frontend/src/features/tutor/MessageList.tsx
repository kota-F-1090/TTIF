/**
 * 会話の吹き出しを並べて表示する。
 * 先生・添削モードでは「評価カード → 解説」の順に表示する（サーバーもこの順で処理している）。
 */
import { useEffect, useRef, type ReactNode } from 'react'
import type { ChatMessage, Evaluation, EvaluationResult } from '../../api/tutor'
import { SparkleIcon } from '../../components/icons'
import { EvaluatingCard, EvaluationCard } from './EvaluationCard'
import { Markdown } from './Markdown'
import { MODE_BY_ID } from './modes'
import s from './tutor.module.css'

const HINT_LABEL: Record<number, string> = { 1: 'ヒント 1', 2: 'ヒント 2', 3: 'ヒント 3', 4: '解答' }

function Typing() {
  return (
    <span className={s.typing} aria-label="考え中">
      <i />
      <i />
      <i />
    </span>
  )
}

/** 出題モードで1問終わったときの記録（理解度の変化・新しい苦手） */
function DrillResult({ result }: { result: EvaluationResult }) {
  const parts: string[] = []
  if (result.mastery_after !== null) {
    parts.push(
      result.mastery_before === null
        ? `単元の理解度 ${Math.round(result.mastery_after)}点`
        : `単元の理解度 ${Math.round(result.mastery_before)} → ${Math.round(result.mastery_after)}点`,
    )
  }
  const weak = [...result.new_weak_points, ...result.repeated_weak_points]
  if (weak.length) parts.push(`苦手に記録：${weak.join('、')}`)
  if (result.note) parts.push(result.note)
  if (!parts.length) return null
  return <span className={s.hintTag}>{parts.join(' ／ ')}</span>
}

export function MessageList({
  messages,
  streamingText,
  liveEvaluation,
  footer,
}: {
  messages: ChatMessage[]
  streamingText: string | null
  liveEvaluation: Evaluation | 'pending' | null
  footer?: ReactNode
}) {
  const endRef = useRef<HTMLDivElement>(null)

  // 新しい内容が届いたら一番下までスクロール
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' })
  }, [messages, streamingText, liveEvaluation])

  return (
    <div className={s.list}>
      {messages.map((m, i) => {
        const showMode = m.role === 'user' && (i === 0 || messages[i - 1]?.mode !== m.mode)
        return m.role === 'user' ? (
          <div key={m.id} className={s.userRow}>
            {showMode && <span className={s.modeTag}>{MODE_BY_ID[m.mode].label}モード</span>}
            <div className={`${s.bubble} ${s.userBubble} ${m.id < 0 ? s.pending : ''}`}>{m.content}</div>
          </div>
        ) : (
          <div key={m.id} className={s.aiRow}>
            <div className={s.avatar} aria-hidden="true">
              <SparkleIcon size={16} />
            </div>
            <div className={s.aiBody}>
              {m.meta.evaluation && <EvaluationCard evaluation={m.meta.evaluation} />}
              {m.meta.hint_stage && <span className={s.hintTag}>{HINT_LABEL[m.meta.hint_stage]}</span>}
              {m.meta.drill?.result && <DrillResult result={m.meta.drill.result} />}
              <div className={`${s.bubble} ${s.aiBubble}`}>
                <Markdown>{m.content}</Markdown>
                {m.meta.interrupted && <p className={s.inlineNote}>（途中で停止しました）</p>}
                {m.meta.error && <p className={s.inlineNote}>（途中でエラーが発生しました：{m.meta.error}）</p>}
              </div>
            </div>
          </div>
        )
      })}

      {streamingText !== null && (
        <div className={s.aiRow}>
          <div className={s.avatar} aria-hidden="true">
            <SparkleIcon size={16} />
          </div>
          <div className={s.aiBody}>
            {liveEvaluation === 'pending' && <EvaluatingCard />}
            {liveEvaluation && liveEvaluation !== 'pending' && <EvaluationCard evaluation={liveEvaluation} />}
            {liveEvaluation !== 'pending' && (
              <div className={`${s.bubble} ${s.aiBubble}`}>
                {streamingText ? <Markdown>{streamingText}</Markdown> : <Typing />}
              </div>
            )}
          </div>
        </div>
      )}
      {footer}
      <div ref={endRef} />
    </div>
  )
}
