/** 会話履歴の一覧（教科で絞り込み・削除）。 */
import { useState } from 'react'
import type { ConversationSummary } from '../../api/tutor'
import type { Subject } from '../../api/types'
import { HistoryIcon, PlusIcon, TrashIcon } from '../../components/icons'
import { Button, EmptyState, SubjectBadge } from '../../components/ui'
import { MODE_BY_ID } from './modes'
import s from './tutor.module.css'

function relativeTime(iso: string) {
  const diff = (Date.now() - new Date(iso).getTime()) / 1000
  if (diff < 60) return 'たった今'
  if (diff < 3600) return `${Math.floor(diff / 60)}分前`
  if (diff < 86400) return `${Math.floor(diff / 3600)}時間前`
  if (diff < 86400 * 7) return `${Math.floor(diff / 86400)}日前`
  return new Date(iso).toLocaleDateString('ja-JP', { month: 'numeric', day: 'numeric' })
}

export function ConversationList({
  conversations,
  subjects,
  activeId,
  onSelect,
  onNew,
  onDelete,
}: {
  conversations: ConversationSummary[]
  subjects: Subject[]
  activeId: number | null
  onSelect: (id: number) => void
  onNew: () => void
  onDelete: (id: number) => void
}) {
  const [filter, setFilter] = useState<number | ''>('')
  const subjectById = new Map(subjects.map((x) => [x.id, x]))
  const shown = filter === '' ? conversations : conversations.filter((c) => c.subject_id === filter)

  return (
    <div className={s.convList}>
      <Button onClick={onNew} className={s.newBtn}>
        <PlusIcon size={16} />
        新しい会話
      </Button>
      {subjects.length > 0 && (
        <select
          className={`select ${s.convFilter}`}
          value={filter}
          onChange={(e) => setFilter(e.target.value ? Number(e.target.value) : '')}
          aria-label="教科で絞り込み"
        >
          <option value="">すべての教科</option>
          {subjects.map((x) => (
            <option key={x.id} value={x.id}>
              {x.name}
            </option>
          ))}
        </select>
      )}
      {shown.length === 0 ? (
        <EmptyState icon={<HistoryIcon />} title="会話はまだありません" text="AIと話した内容は、ここに保存されます。" />
      ) : (
        <ul className={s.convItems}>
          {shown.map((c) => {
            const subject = c.subject_id ? subjectById.get(c.subject_id) : undefined
            return (
              <li key={c.id}>
                <div className={`${s.convItem} ${c.id === activeId ? s.convActive : ''}`}>
                  <button className={s.convMain} onClick={() => onSelect(c.id)}>
                    <span className={s.convTitle}>{c.title}</span>
                    <span className={s.convMeta}>
                      {subject && <SubjectBadge name={subject.name} color={subject.color} />}
                      <span>{MODE_BY_ID[c.mode].label}</span>
                      <span>・{relativeTime(c.updated_at)}</span>
                    </span>
                  </button>
                  <button
                    className={s.convDelete}
                    onClick={() => onDelete(c.id)}
                    aria-label={`「${c.title}」を削除`}
                  >
                    <TrashIcon size={15} />
                  </button>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
