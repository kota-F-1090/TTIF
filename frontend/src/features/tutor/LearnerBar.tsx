/**
 * 選んだ教科・単元での「今の状態」（理解度・説明レベル・苦手）を表示するバー。
 * AI がこの情報をもとに説明を調整していることを、学生にも見えるようにする。
 */
import { useState } from 'react'
import type { LearnerSummary } from '../../api/tutor'
import { ChevronDownIcon } from '../../components/icons'
import s from './tutor.module.css'

export function LearnerBar({
  summary,
  onResolve,
}: {
  summary: LearnerSummary | null
  onResolve: (id: number) => void
}) {
  const [open, setOpen] = useState(false)
  if (!summary || summary.subject_id === null) return null
  const weak = summary.weak_points

  return (
    <div className={s.learnerBar}>
      <button className={s.learnerHead} onClick={() => setOpen(!open)} aria-expanded={open} disabled={weak.length === 0}>
        <span className={s.learnerItem}>
          説明レベル <b>{summary.level_label}</b>
        </span>
        <span className={s.learnerItem}>
          理解度 <b>{summary.mastery === null ? (summary.unit_id ? '未測定' : '単元を選択') : `${Math.round(summary.mastery)}%`}</b>
        </span>
        <span className={s.learnerItem}>
          苦手 <b>{weak.length}件</b>
        </span>
        {weak.length > 0 && <ChevronDownIcon size={14} className={`${s.learnerChevron} ${open ? s.rotated : ''}`} />}
      </button>
      {open && weak.length > 0 && (
        <ul className={s.weakList}>
          {weak.map((w) => (
            <li key={w.id}>
              <span>
                {w.description}
                {w.times_seen > 1 && <span className={s.times}> ×{w.times_seen}</span>}
              </span>
              <button className={s.resolveBtn} onClick={() => onResolve(w.id)}>
                克服した
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
