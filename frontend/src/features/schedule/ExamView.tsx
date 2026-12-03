/**
 * 1つのテストの計画を表示する：残り日数・進み具合・注意・遅れの組み直し・AIの学習内容・日別の予定。
 */
import { useEffect, useMemo, useState } from 'react'
import { errorMessage } from '../../api/client'
import {
  formatDay,
  formatMinutes,
  parseDate,
  scheduleApi,
  toDateString,
  type ExamDetail,
  type PlanTask,
  type TaskStatus,
} from '../../api/schedule'
import type { Subject } from '../../api/types'
import { CalendarIcon, FlagIcon, SparkleIcon, TrashIcon } from '../../components/icons'
import { Button, Card, EmptyState, Notice } from '../../components/ui'
import { TaskCard } from './TaskCard'
import { useDetailWriter } from './useDetailWriter'
import st from './schedule.module.css'

const AI_DAYS = 7 // AI に一度に書かせる日数（1日あたり数十秒かかるため）

export function ExamView({
  exam,
  subjects,
  autoWrite,
  onChange,
  onDeleted,
}: {
  exam: ExamDetail
  subjects: Subject[]
  autoWrite: boolean
  onChange: (exam: ExamDetail) => void
  onDeleted: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [showPast, setShowPast] = useState(false)
  const [editing, setEditing] = useState(false)
  const subjectOf = useMemo(() => new Map(subjects.map((s) => [s.id, s])), [subjects])
  const today = toDateString(new Date())

  // AI が書き終えた日の予定を差し替える
  const writer = useDetailWriter((updated) => {
    const byId = new Map(updated.map((t) => [t.id, t]))
    onChange({
      ...exam,
      tasks: exam.tasks.map((t) => byId.get(t.id) ?? t),
      progress: { ...exam.progress, template_days: Math.max(0, exam.progress.template_days - 1) },
    })
  })

  // テストを登録した直後は、自動で AI に内容を書かせる
  useEffect(() => {
    if (autoWrite) void writer.start(exam.id, AI_DAYS)
    else writer.reset()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [exam.id, autoWrite])

  const run = async (fn: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  const setStatus = (task: PlanTask, status: TaskStatus) =>
    run(async () => {
      await scheduleApi.updateTask(task.id, { status })
      // 進み具合（完了時間・遅れ）はサーバーで計算し直したものを使う
      onChange(await scheduleApi.getExam(exam.id))
    })

  const replan = () =>
    run(async () => {
      writer.stop()
      onChange(await scheduleApi.replan(exam.id))
    })

  const remove = () => {
    if (!window.confirm(`「${exam.name}」と、その計画をすべて削除します。よろしいですか？`)) return
    void run(async () => {
      writer.stop()
      await scheduleApi.removeExam(exam.id)
      onDeleted()
    })
  }

  // 日付ごとにまとめる
  const days = useMemo(() => {
    const map = new Map<string, PlanTask[]>()
    for (const t of exam.tasks) {
      if (!map.has(t.date)) map.set(t.date, [])
      map.get(t.date)!.push(t)
    }
    return [...map.entries()]
  }, [exam.tasks])
  const pastDays = days.filter(([d]) => d < today)
  const upcomingDays = days.filter(([d]) => d >= today)

  const { progress } = exam
  const percent = progress.planned_minutes ? Math.round((progress.done_minutes / progress.planned_minutes) * 100) : 0
  const over = exam.days_left <= 0
  const w = writer.state

  return (
    <div className={st.view}>
      <Card>
        <div className={st.summary}>
          <div className={st.countdown}>
            <FlagIcon size={18} />
            <div>
              <p className={st.examName}>{exam.name}</p>
              <p className="muted" style={{ fontSize: 'var(--fs-xs)' }}>
                {formatDay(exam.exam_date)}・1日 {formatMinutes(exam.daily_minutes)}
              </p>
            </div>
            <p className={st.daysLeft}>
              {over ? (
                '終了'
              ) : (
                <>
                  あと<strong>{exam.days_left}</strong>日
                </>
              )}
            </p>
          </div>
          <div className={st.progress}>
            <div className={st.progressLabel}>
              <span>進み具合</span>
              <span>
                {formatMinutes(progress.done_minutes)} / {formatMinutes(progress.planned_minutes)}（{percent}%）
              </span>
            </div>
            <div className={st.bar} role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
              <div className={st.barFill} style={{ width: `${percent}%` }} />
            </div>
          </div>
          <div className={st.summaryActions}>
            {!over && (
              <Button variant="secondary" size="sm" onClick={() => setEditing((v) => !v)}>
                日程・時間を変更
              </Button>
            )}
            <Button variant="danger" size="sm" onClick={remove} disabled={busy} aria-label={`${exam.name}を削除`}>
              <TrashIcon size={15} />
            </Button>
          </div>
        </div>
        {editing && (
          <EditExam
            exam={exam}
            busy={busy}
            onCancel={() => setEditing(false)}
            onSave={(body) =>
              run(async () => {
                writer.stop()
                onChange(await scheduleApi.updateExam(exam.id, body))
                setEditing(false)
              })
            }
          />
        )}
      </Card>

      {error && <Notice tone="error">{error}</Notice>}
      {exam.warnings.map((text) => (
        <Notice key={text} tone="warning">
          {text}
        </Notice>
      ))}

      {!over && progress.behind_count > 0 && (
        <div className={st.behind}>
          <div>
            <p className={st.behindTitle}>
              終わっていない予定が {progress.behind_count} 件（{formatMinutes(progress.behind_minutes)}）あります
            </p>
            <p className={st.behindText}>残りの日数で、苦手を優先しながら無理のない量に組み直します。</p>
          </div>
          <Button onClick={replan} disabled={busy}>
            {busy ? '組み直しています…' : '残りの日程で組み直す'}
          </Button>
        </div>
      )}

      {!over && (w.running || w.error || progress.template_days > 0) && (
        <div className={st.aiBar}>
          <SparkleIcon size={16} />
          <div className={st.aiBarText}>
            {w.running ? (
              <>
                AIが具体的な学習内容を書いています（{w.done}/{w.total || '…'}日）
                <span className={st.aiBarSub}>1日分に数十秒かかります。書けた日から表示されます。</span>
              </>
            ) : w.error ? (
              <>
                {w.error}
                <span className={st.aiBarSub}>学習内容は定型文のままでも計画は使えます。</span>
              </>
            ) : (
              <>
                {progress.template_days}日分の学習内容が定型文です
                <span className={st.aiBarSub}>AIに単元に合わせた具体的な内容を書いてもらえます。</span>
              </>
            )}
          </div>
          {w.running ? (
            <Button variant="ghost" size="sm" onClick={writer.stop}>
              止める
            </Button>
          ) : (
            progress.template_days > 0 && (
              <Button variant="secondary" size="sm" onClick={() => void writer.start(exam.id, AI_DAYS)}>
                AIに書いてもらう
              </Button>
            )
          )}
        </div>
      )}

      <Card title="日別の予定" icon={<CalendarIcon size={18} />}>
        {pastDays.length > 0 && (
          <button type="button" className={st.pastToggle} onClick={() => setShowPast((v) => !v)}>
            {showPast ? '過去の予定を隠す' : `過去の予定を表示（${pastDays.length}日）`}
          </button>
        )}
        {upcomingDays.length === 0 && !showPast && (
          <EmptyState icon={<CalendarIcon />} title="これからの予定はありません" text={over ? 'テストおつかれさまでした！' : undefined} />
        )}
        <div className={st.days}>
          {[...(showPast ? pastDays : []), ...upcomingDays].map(([date, tasks]) => {
            const total = tasks.filter((t) => !t.carried_over).reduce((a, t) => a + t.planned_minutes, 0)
            const doneCount = tasks.filter((t) => t.status === 'done').length
            const isToday = date === today
            const left = (parseDate(exam.exam_date).getTime() - parseDate(date).getTime()) / 86400000
            return (
              <section key={date} className={`${st.day} ${isToday ? st.today : ''} ${date < today ? st.past : ''}`}>
                <header className={st.dayHead}>
                  <h3 className={st.dayTitle}>
                    {isToday && <span className={st.todayChip}>今日</span>}
                    {formatDay(date)}
                    {left === 1 && <span className={st.eveChip}>テスト前日</span>}
                  </h3>
                  <span className={st.dayMeta}>
                    {doneCount}/{tasks.length} 完了・{formatMinutes(total)}
                  </span>
                </header>
                <ul className={st.tasks}>
                  {tasks.map((t) => (
                    <TaskCard
                      key={t.id}
                      task={t}
                      subject={subjectOf.get(t.subject_id)}
                      editable={!over && !t.carried_over && !busy}
                      onStatus={(task, status) => void setStatus(task, status)}
                    />
                  ))}
                </ul>
              </section>
            )
          })}
        </div>
      </Card>
    </div>
  )
}

function EditExam({
  exam,
  busy,
  onSave,
  onCancel,
}: {
  exam: ExamDetail
  busy: boolean
  onSave: (body: { exam_date?: string; daily_minutes?: number }) => void
  onCancel: () => void
}) {
  const [date, setDate] = useState(exam.exam_date)
  const [minutes, setMinutes] = useState(exam.daily_minutes)
  const tomorrow = useMemo(() => {
    const d = new Date()
    d.setDate(d.getDate() + 1)
    return toDateString(d)
  }, [])
  const changed = date !== exam.exam_date || minutes !== exam.daily_minutes
  return (
    <div className={st.edit}>
      <div className={st.formGrid}>
        <div>
          <label className="label" htmlFor="edit-date">
            テスト日
          </label>
          <input id="edit-date" className="input" type="date" min={tomorrow} value={date} onChange={(e) => setDate(e.target.value)} />
        </div>
        <div>
          <label className="label" htmlFor="edit-minutes">
            1日の勉強時間（分）
          </label>
          <input
            id="edit-minutes"
            className="input"
            type="number"
            min={15}
            max={600}
            step={5}
            value={minutes}
            onChange={(e) => setMinutes(Number(e.target.value))}
          />
        </div>
      </div>
      <p className={st.help}>保存すると、今日からの予定を組み直します（完了した予定はそのまま残ります）。</p>
      <div className={st.formActions}>
        <Button variant="ghost" size="sm" onClick={onCancel}>
          キャンセル
        </Button>
        <Button
          size="sm"
          disabled={!changed || busy || minutes < 15}
          onClick={() => onSave({ exam_date: date, daily_minutes: minutes })}
        >
          保存して組み直す
        </Button>
      </div>
    </div>
  )
}
