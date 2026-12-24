/**
 * テストの登録フォーム。
 * 入力：テスト名・テスト日・1日の勉強時間・教科ごとの範囲と得意/苦手。
 */
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorMessage } from '../../api/client'
import { scheduleApi, toDateString, type ExamDetail } from '../../api/schedule'
import { SELF_RATING_LABEL, type SelfRating, type Subject } from '../../api/types'
import { Button, Notice, SubjectBadge } from '../../components/ui'
import st from './schedule.module.css'

const MINUTE_PRESETS = [30, 60, 90, 120, 180]
const RATINGS: SelfRating[] = ['strong', 'normal', 'weak']

type Row = { selected: boolean; rating: SelfRating; scope: string }

export function ExamForm({
  subjects,
  onCreated,
  onCancel,
}: {
  subjects: Subject[]
  onCreated: (exam: ExamDetail) => void
  onCancel?: () => void
}) {
  const tomorrow = useMemo(() => {
    const d = new Date()
    d.setDate(d.getDate() + 1)
    return toDateString(d)
  }, [])
  const [name, setName] = useState('')
  const [examDate, setExamDate] = useState('')
  const [minutes, setMinutes] = useState(90)
  // 教科ごとの入力。範囲の初期値は登録済みの単元
  const [rows, setRows] = useState<Record<number, Row>>(() =>
    Object.fromEntries(
      subjects.map((s) => [
        s.id,
        { selected: false, rating: s.self_rating, scope: s.units.map((u) => u.name).join('\n') },
      ]),
    ),
  )
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const update = (id: number, patch: Partial<Row>) => setRows((r) => ({ ...r, [id]: { ...r[id], ...patch } }))
  const selected = subjects.filter((s) => rows[s.id]?.selected)
  const canSubmit = name.trim() && examDate && minutes >= 15 && selected.length > 0 && !saving

  const submit = async () => {
    setSaving(true)
    setError(null)
    try {
      const exam = await scheduleApi.createExam({
        name: name.trim(),
        exam_date: examDate,
        daily_minutes: minutes,
        subjects: selected.map((s) => ({
          subject_id: s.id,
          self_rating: rows[s.id].rating,
          scope_text: rows[s.id].scope,
        })),
      })
      onCreated(exam)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setSaving(false)
    }
  }

  if (subjects.length === 0) {
    return (
      <Notice tone="info">
        先に教科を登録してください。<Link to="/settings">設定画面で教科を追加する</Link>
      </Notice>
    )
  }

  return (
    <form
      className={st.form}
      onSubmit={(e) => {
        e.preventDefault()
        if (canSubmit) void submit()
      }}
    >
      <div className={st.formGrid}>
        <div>
          <label className="label" htmlFor="exam-name">
            テスト名
          </label>
          <input
            id="exam-name"
            className="input"
            placeholder="例：2学期 期末テスト"
            value={name}
            maxLength={50}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <div>
          <label className="label" htmlFor="exam-date">
            テスト日（初日）
          </label>
          <input
            id="exam-date"
            className="input"
            type="date"
            min={tomorrow}
            value={examDate}
            onChange={(e) => setExamDate(e.target.value)}
          />
        </div>
      </div>

      <div>
        <span className="label">1日に勉強できる時間</span>
        <div className={st.chips}>
          {MINUTE_PRESETS.map((m) => (
            <button
              key={m}
              type="button"
              className={`${st.chip} ${minutes === m ? st.chipActive : ''}`}
              onClick={() => setMinutes(m)}
            >
              {m < 60 ? `${m}分` : `${m / 60}時間`}
            </button>
          ))}
          <label className={st.customMinutes}>
            <input
              className="input"
              type="number"
              min={15}
              max={600}
              step={5}
              value={minutes}
              onChange={(e) => setMinutes(Number(e.target.value))}
              aria-label="1日の勉強時間（分）"
            />
            分
          </label>
        </div>
        <p className={st.help}>計画にはこの時間の85%だけを使い、残りは余裕として空けておきます。</p>
      </div>

      <div>
        <span className="label">テストに出る教科と範囲</span>
        <div className={st.subjectRows}>
          {subjects.map((s) => {
            const row = rows[s.id]
            return (
              <div key={s.id} className={`${st.subjectRow} ${row.selected ? st.subjectRowOn : ''}`}>
                <label className={st.subjectCheck}>
                  <input
                    type="checkbox"
                    checked={row.selected}
                    onChange={(e) => update(s.id, { selected: e.target.checked })}
                  />
                  <SubjectBadge name={s.name} color={s.color} />
                </label>
                {row.selected && (
                  <div className={st.subjectBody}>
                    <div className={st.ratingRow} role="radiogroup" aria-label={`${s.name}の得意・苦手`}>
                      {RATINGS.map((r) => (
                        <button
                          key={r}
                          type="button"
                          role="radio"
                          aria-checked={row.rating === r}
                          className={`${st.chip} ${row.rating === r ? st[`rating_${r}`] : ''}`}
                          onClick={() => update(s.id, { rating: r })}
                        >
                          {SELF_RATING_LABEL[r]}
                        </button>
                      ))}
                    </div>
                    <textarea
                      className="textarea"
                      rows={4}
                      placeholder={`${s.name}の範囲を、1行に1単元ずつ書く\n（教科書の章や単元の名前）`}
                      value={row.scope}
                      onChange={(e) => update(s.id, { scope: e.target.value })}
                      aria-label={`${s.name}の範囲`}
                    />
                  </div>
                )}
              </div>
            )
          })}
        </div>
        <p className={st.help}>
          範囲の各行は教科の「単元」として登録され、AI先生で測った理解度や苦手が計画に反映されます。
        </p>
      </div>

      {error && <Notice tone="error">{error}</Notice>}

      <div className={st.formActions}>
        {onCancel && (
          <Button variant="ghost" onClick={onCancel}>
            キャンセル
          </Button>
        )}
        <Button type="submit" disabled={!canSubmit}>
          {saving ? '計画をつくっています…' : '計画をつくる'}
        </Button>
      </div>
    </form>
  )
}
