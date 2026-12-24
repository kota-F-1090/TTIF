/**
 * 勉強タイマー画面。
 * 教科と時間を選んでスタート → 一時停止/再開 → 終了して記録。
 * タイマー本体（時間の計算・通知）は features/timer/TimerContext.tsx にあり、ほかの画面にいても動き続ける。
 */
import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { subjectsApi } from '../api/endpoints'
import { formatClock, studyApi } from '../api/study'
import type { Subject } from '../api/types'
import { TimerIcon, TrashIcon } from '../components/icons'
import { Button, Card, EmptyState, Notice, PageHeader, SubjectBadge } from '../components/ui'
import { notificationSupported, requestNotificationPermission } from '../features/timer/alerts'
import { useTimer } from '../features/timer/TimerContext'
import { useAsync } from '../hooks/useAsync'
import s from './pages.module.css'
import tm from './TimerPage.module.css'

const PRESETS = [25, 50, 60]
// 自由設定の上限（taniuchi ブランチのタイマーと同じ 1〜300分）
const MAX_MINUTES = 300

// 計画の「始める」から渡される情報
type IncomingTask = {
  taskId: number
  subjectId: number
  minutes: number
  title: string
} | null

export function TimerPage() {
  const subjects = useAsync(() => subjectsApi.list(), [])
  const today = useAsync(() => studyApi.recentSessions(30), [])
  const timer = useTimer()
  const [saved, setSaved] = useState<string | null>(null)

  const subjectOf = useMemo(() => new Map((subjects.data ?? []).map((x) => [x.id, x])), [subjects.data])
  const reloadToday = () => void today.reload()
  // 計画の「始める」で来たのに、別のタイマーがすでに動いている場合
  const location = useLocation()
  // （画面を開いた時点で動いていたときだけ。ここでスタートした場合は出さない）
  const [blockedTask] = useState(() => (timer.session ? (location.state as IncomingTask) : null))

  return (
    <>
      <PageHeader title="勉強タイマー" subtitle="集中する時間を決めてスタート" />
      <div className={s.stack}>
        {saved && (
          <Notice tone="info">
            {saved} <Link to="/records">記録を見る</Link>
          </Notice>
        )}
        {blockedTask && (
          <Notice tone="warning">
            タイマーがすでに動いています。「{blockedTask.title}
            」を始めるには、今のタイマーを終了してから、もう一度計画の「始める」を押してください。
          </Notice>
        )}
        <Card>
          {!timer.session && (
            <SetupView
              subjects={subjects.data ?? []}
              onStart={() => setSaved(null)}
              onSubjectAdded={() => void subjects.reload()}
            />
          )}
          {timer.session && timer.session.phase !== 'finished' && (
            <RunningView subject={subjectOf.get(timer.session.subjectId ?? -1)} />
          )}
          {timer.session?.phase === 'finished' && (
            <FinishView
              subjects={subjects.data ?? []}
              onSaved={(text) => {
                setSaved(text)
                reloadToday()
              }}
            />
          )}
        </Card>

        <TodaySessions sessions={today.data} subjectOf={subjectOf} onChange={reloadToday} error={today.error} />
      </div>
    </>
  )
}

/* ---------------- 準備（教科と時間を選ぶ） ---------------- */

function SetupView({
  subjects,
  onStart,
  onSubjectAdded,
}: {
  subjects: Subject[]
  onStart: () => void
  onSubjectAdded: () => void
}) {
  const location = useLocation()
  const incoming = location.state as IncomingTask
  const navigate = useNavigate()
  const timer = useTimer()
  const [task, setTask] = useState<IncomingTask>(incoming)
  const [minutes, setMinutes] = useState(incoming?.minutes ?? 25)
  const [subjectId, setSubjectId] = useState<number | ''>(incoming?.subjectId ?? '')
  const [permission, setPermission] = useState(() =>
    notificationSupported() ? Notification.permission : 'unsupported',
  )

  // 計画から受け取った情報は、履歴に残らないよう消しておく（戻る・再読み込みで二重に使わないため）
  useEffect(() => {
    if (incoming) navigate(location.pathname, { replace: true, state: null })
  }, [incoming, navigate, location.pathname])

  const [addError, setAddError] = useState<string | null>(null)

  // 設定画面に行かなくても、ここで教科を追加できる（taniuchi ブランチのタイマーにあった機能）
  const addSubject = async () => {
    const name = window.prompt('追加する教科の名前（30文字まで）')?.trim()
    if (!name) return
    setAddError(null)
    try {
      const created = await subjectsApi.create({ name, color: 'pink' })
      onSubjectAdded()
      setSubjectId(created.id)
    } catch (e) {
      setAddError(errorMessage(e))
    }
  }

  const start = async () => {
    timer.start({
      subjectId: subjectId || null,
      taskId: task?.taskId ?? null,
      taskTitle: task?.title ?? null,
      minutes,
    })
    onStart()
    // 時間になったときに通知できるよう、最初の1回だけ許可を求める
    if (permission === 'default') setPermission(await requestNotificationPermission())
  }

  return (
    <div className={tm.layout}>
      <div className={tm.ring} style={{ ['--p' as string]: '100%' }}>
        <div className={tm.ringInner}>
          <span className={tm.time}>{formatClock(minutes * 60)}</span>
          <span className={tm.ringSub}>{subjects.find((x) => x.id === subjectId)?.name ?? '教科未選択'}</span>
        </div>
      </div>

      <div className={tm.controls}>
        {task && (
          <div className={tm.taskFrom}>
            <span>
              計画の予定：<strong>{task.title}</strong>（{task.minutes}分）
            </span>
            <button type="button" className={tm.linkBtn} onClick={() => setTask(null)}>
              予定と結びつけない
            </button>
          </div>
        )}
        <div>
          <label className="label" htmlFor="timer-subject">
            教科
          </label>
          <select
            id="timer-subject"
            className="select"
            value={subjectId}
            disabled={!!task}
            onChange={(e) => setSubjectId(e.target.value ? Number(e.target.value) : '')}
          >
            <option value="">教科を選ばない</option>
            {subjects.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
              </option>
            ))}
          </select>
          {!task && (
            <button type="button" className={tm.linkBtn} onClick={() => void addSubject()}>
              ＋ 教科を追加
            </button>
          )}
          {addError && <Notice tone="error">{addError}</Notice>}
        </div>

        <div>
          <span className="label">時間</span>
          <div className={s.row}>
            {PRESETS.map((p) => (
              <button
                key={p}
                type="button"
                className={`${tm.preset} ${minutes === p ? tm.presetActive : ''}`}
                onClick={() => setMinutes(p)}
              >
                {p}分
              </button>
            ))}
            <label className={tm.custom}>
              <input
                type="number"
                min={1}
                max={MAX_MINUTES}
                className="input"
                value={minutes}
                onChange={(e) => setMinutes(Math.min(MAX_MINUTES, Math.max(1, Number(e.target.value) || 1)))}
                aria-label="時間（分）"
              />
              <span className="muted">分</span>
            </label>
          </div>
        </div>

        <Button className={tm.start} onClick={() => void start()}>
          スタート
        </Button>
        {permission === 'denied' && (
          <p className={tm.hint}>通知がブロックされています。時間になったら音と画面で知らせます。</p>
        )}
      </div>
    </div>
  )
}

/* ---------------- 計測中 ---------------- */

function RunningView({ subject }: { subject: Subject | undefined }) {
  const { session, elapsedSeconds, remainingSeconds, pause, resume, extend, finish } = useTimer()
  if (!session) return null
  const over = remainingSeconds < 0
  const progress = session.plannedSeconds ? Math.min(1, elapsedSeconds / session.plannedSeconds) : 1
  const paused = session.phase === 'paused'

  return (
    <div className={tm.layout}>
      <div
        className={`${tm.ring} ${over ? tm.ringOver : ''} ${paused ? tm.ringPaused : ''}`}
        style={{ ['--p' as string]: `${(1 - progress) * 100}%` }}
        role="timer"
        aria-live="off"
        aria-label={over ? `${formatClock(-remainingSeconds)} 超過` : `残り ${formatClock(remainingSeconds)}`}
      >
        <div className={tm.ringInner}>
          {over && <span className={tm.overLabel}>超過</span>}
          <span className={tm.time}>{over ? `+${formatClock(-remainingSeconds)}` : formatClock(remainingSeconds)}</span>
          <span className={tm.ringSub}>{paused ? '一時停止中' : (subject?.name ?? '勉強中')}</span>
        </div>
      </div>

      <div className={tm.controls}>
        {session.taskTitle && (
          <div className={tm.taskFrom}>
            <span>
              計画の予定：<strong>{session.taskTitle}</strong>
            </span>
          </div>
        )}
        {over && (
          <Notice tone="info">
            時間になりました！おつかれさま。休憩するなら「終了して記録」、続けるなら延長しましょう。
          </Notice>
        )}
        <div className={tm.stats}>
          <div>
            <span className={tm.statLabel}>勉強した時間</span>
            <span className={tm.statValue}>{formatClock(elapsedSeconds)}</span>
          </div>
          <div>
            <span className={tm.statLabel}>予定</span>
            <span className={tm.statValue}>{Math.round(session.plannedSeconds / 60)}分</span>
          </div>
        </div>
        <div className={tm.buttons}>
          {paused ? (
            <Button onClick={resume}>再開</Button>
          ) : (
            <Button variant="secondary" onClick={pause}>
              一時停止
            </Button>
          )}
          <Button variant={over ? 'primary' : 'secondary'} onClick={finish}>
            終了して記録
          </Button>
        </div>
        <Button variant="ghost" size="sm" onClick={() => extend(5)}>
          ＋5分延長
        </Button>
      </div>
    </div>
  )
}

/* ---------------- 終了：記録するか選ぶ ---------------- */

function FinishView({ subjects, onSaved }: { subjects: Subject[]; onSaved: (text: string) => void }) {
  const { session, elapsedSeconds, clear, backToPaused } = useTimer()
  const [subjectId, setSubjectId] = useState<number | ''>(session?.subjectId ?? '')
  // 予定の8割以上やったら、最初から「完了にする」にチェックを入れておく
  const [completeTask, setCompleteTask] = useState(() => !!session && elapsedSeconds >= session.plannedSeconds * 0.8)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  if (!session) return null
  const tooShort = elapsedSeconds < 60

  const saveSession = async () => {
    setSaving(true)
    setError(null)
    try {
      const res = await studyApi.saveSession({
        subject_id: session.taskId ? null : subjectId || null,
        plan_task_id: session.taskId,
        started_at: new Date(session.startedAt).toISOString(),
        ended_at: new Date(session.endedAt ?? Date.now()).toISOString(),
        planned_seconds: session.plannedSeconds,
        actual_seconds: elapsedSeconds,
        complete_task: !!session.taskId && completeTask,
      })
      clear()
      const minutes = Math.round(res.session.actual_seconds / 60)
      onSaved(
        `${minutes}分を記録しました。` +
          (res.task ? (res.task.status === 'done' ? '予定を完了にしました。' : '予定の実績に足しました。') : ''),
      )
    } catch (e) {
      // 失敗してもタイマーの状態は残っているので、もう一度「記録する」を押せる
      setError(errorMessage(e))
    } finally {
      setSaving(false)
    }
  }

  const discard = () => {
    if (tooShort || window.confirm('この勉強時間を記録せずに終わります。よろしいですか？')) clear()
  }

  return (
    <div className={tm.finish}>
      <p className={tm.finishTitle}>おつかれさまでした！</p>
      <p className={tm.finishTime}>{formatClock(elapsedSeconds)}</p>
      <p className="muted" style={{ fontSize: 'var(--fs-sm)' }}>
        一時停止していた時間は含みません
      </p>

      {session.taskTitle ? (
        <label className={tm.check}>
          <input type="checkbox" checked={completeTask} onChange={(e) => setCompleteTask(e.target.checked)} />
          計画の予定「{session.taskTitle}」を完了にする
        </label>
      ) : (
        <div className={tm.finishField}>
          <label className="label" htmlFor="finish-subject">
            教科
          </label>
          <select
            id="finish-subject"
            className="select"
            value={subjectId}
            onChange={(e) => setSubjectId(e.target.value ? Number(e.target.value) : '')}
          >
            <option value="">教科なし</option>
            {subjects.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
              </option>
            ))}
          </select>
        </div>
      )}

      {tooShort && <Notice tone="warning">1分未満のため記録できません。</Notice>}
      {error && <Notice tone="error">{error}</Notice>}

      <div className={tm.buttons}>
        <Button variant="ghost" onClick={backToPaused} disabled={saving}>
          続ける
        </Button>
        <Button variant="ghost" onClick={discard} disabled={saving}>
          記録しない
        </Button>
        <Button onClick={() => void saveSession()} disabled={saving || tooShort}>
          {saving ? '記録中…' : '記録する'}
        </Button>
      </div>
    </div>
  )
}

/* ---------------- 今日の記録 ---------------- */

function TodaySessions({
  sessions,
  subjectOf,
  onChange,
  error,
}: {
  sessions: Awaited<ReturnType<typeof studyApi.recentSessions>> | null
  subjectOf: Map<number, Subject>
  onChange: () => void
  error: string | null
}) {
  const [removeError, setRemoveError] = useState<string | null>(null)
  const todayStr = new Date().toLocaleDateString('sv-SE') // YYYY-MM-DD（ローカル日付）
  const list = (sessions ?? []).filter((x) => x.study_date === todayStr)
  const total = list.reduce((a, x) => a + Math.round(x.actual_seconds / 60), 0)

  const remove = async (id: number) => {
    if (!window.confirm('この記録を削除します。予定に足した時間も元に戻ります。よろしいですか？')) return
    setRemoveError(null)
    try {
      await studyApi.removeSession(id)
      onChange()
    } catch (e) {
      setRemoveError(errorMessage(e))
    }
  }

  return (
    <Card title={`今日の記録（合計 ${total}分）`} icon={<TimerIcon size={18} />}>
      {error && <Notice tone="error">{error}</Notice>}
      {removeError && <Notice tone="error">{removeError}</Notice>}
      {sessions && list.length === 0 && (
        <EmptyState
          icon={<TimerIcon />}
          title="今日の記録はまだありません"
          text="タイマーで勉強すると、ここに並びます。"
        />
      )}
      {list.length > 0 && (
        <ul className={s.list}>
          {list.map((x) => {
            const sub = x.subject_id !== null ? subjectOf.get(x.subject_id) : undefined
            const start = new Date(x.started_at).toLocaleTimeString('ja-JP', {
              hour: '2-digit',
              minute: '2-digit',
            })
            return (
              <li key={x.id} className={s.listItem}>
                <span className={tm.sessionTime}>{start}</span>
                {sub ? <SubjectBadge name={sub.name} color={sub.color} /> : <span className="muted">教科なし</span>}
                <span className={tm.sessionMinutes}>{Math.round(x.actual_seconds / 60)}分</span>
                <Button
                  variant="danger"
                  size="icon"
                  onClick={() => void remove(x.id)}
                  aria-label={`${start}からの記録を削除`}
                >
                  <TrashIcon size={15} />
                </Button>
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}
