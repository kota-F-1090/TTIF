/**
 * ホーム画面：今日やること・学習状況の概要・AIへの入り口をまとめる。
 * 今日の予定・テストまでの日数は学習スケジュールから、今日の勉強時間はタイマーの記録から取得する。
 */
import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { subjectsApi } from '../api/endpoints'
import { formatDay, formatMinutes, scheduleApi, TASK_KIND_LABEL } from '../api/schedule'
import { studyApi } from '../api/study'
import { SELF_RATING_LABEL } from '../api/types'
import { BookIcon, CalendarIcon, ChatIcon, FlagIcon, SendIcon, TimerIcon } from '../components/icons'
import { Button, Card, EmptyState, Loading, Notice, PageHeader, SubjectBadge } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import s from './pages.module.css'
import h from './HomePage.module.css'

function greeting(date: Date) {
  const hour = date.getHours()
  if (hour < 5) return '遅くまでおつかれさま'
  if (hour < 11) return 'おはようございます'
  if (hour < 18) return 'こんにちは'
  return 'こんばんは'
}

export function HomePage() {
  const navigate = useNavigate()
  const [question, setQuestion] = useState('')
  const subjects = useAsync(() => subjectsApi.list(), [])
  const todayTasks = useAsync(() => scheduleApi.todayTasks(), [])
  const exams = useAsync(() => scheduleApi.listExams(), [])
  const summary = useAsync(() => studyApi.summary(), [])
  const subjectOf = useMemo(() => new Map((subjects.data ?? []).map((x) => [x.id, x])), [subjects.data])
  const now = new Date()
  const dateLabel = now.toLocaleDateString('ja-JP', {
    month: 'long',
    day: 'numeric',
    weekday: 'short',
  })

  const askAI = () => {
    // 入力した質問を AI先生の画面に引き継ぐ
    navigate('/tutor', { state: { draft: question.trim(), mode: 'question' } })
  }

  return (
    <>
      <PageHeader title={greeting(now)} subtitle={`${dateLabel}｜今日も一歩ずつ進めよう`} />

      <div className={`${s.grid} ${s.grid3}`}>
        {/* AIへの質問 */}
        <Card className={`${s.span2} ${s.hero}`} title="AI先生に質問する" icon={<ChatIcon size={18} />}>
          <form
            className={h.askForm}
            onSubmit={(e) => {
              e.preventDefault()
              askAI()
            }}
          >
            <textarea
              className={`textarea ${h.askInput}`}
              placeholder="分からないことを気軽に聞いてみよう（例：酸化と還元の違いは？）"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              rows={2}
            />
            <div className={h.askActions}>
              <span className="muted" style={{ fontSize: 'var(--fs-xs)' }}>
                解説・添削・先生モードも使えます
              </span>
              <Button type="submit">
                <SendIcon size={16} />
                AI先生へ
              </Button>
            </div>
          </form>
        </Card>

        {/* 今日の勉強時間 */}
        <Card title="今日の勉強時間" icon={<TimerIcon size={18} />}>
          {summary.error && <Notice tone="error">{summary.error}</Notice>}
          {summary.data && summary.data.today_minutes === 0 && (
            <EmptyState
              icon={<TimerIcon />}
              title="まだ記録がありません"
              text={
                summary.data.streak_days > 0
                  ? `${summary.data.streak_days}日続けて勉強しています。今日も続けよう！`
                  : 'タイマーで勉強すると、今日の合計時間がここに表示されます。'
              }
              action={
                <Link to="/timer">
                  <Button variant="secondary" size="sm">
                    タイマーを開く
                  </Button>
                </Link>
              }
            />
          )}
          {summary.data && summary.data.today_minutes > 0 && (
            <div className={h.study}>
              <p className={s.bigNumber}>
                {Math.floor(summary.data.today_minutes / 60) > 0 && (
                  <>
                    {Math.floor(summary.data.today_minutes / 60)}
                    <span className={s.unitText}>時間</span>
                  </>
                )}
                {summary.data.today_minutes % 60}
                <span className={s.unitText}>分</span>
              </p>
              <p className="muted" style={{ fontSize: 'var(--fs-xs)' }}>
                今週 {formatMinutes(summary.data.week_minutes)}・{summary.data.streak_days}日連続
              </p>
              <ul className={h.studySubjects}>
                {summary.data.today_subjects.map((x) => {
                  const sub = x.subject_id !== null ? subjectOf.get(x.subject_id) : undefined
                  return (
                    <li key={x.subject_id ?? 'none'}>
                      {sub ? (
                        <SubjectBadge name={sub.name} color={sub.color} />
                      ) : (
                        <span className="muted">教科なし</span>
                      )}
                      <span>{x.minutes}分</span>
                    </li>
                  )
                })}
              </ul>
            </div>
          )}
        </Card>
        {/* 今日の予定 */}
        <Card
          className={s.span2}
          title="今日の学習予定"
          icon={<CalendarIcon size={18} />}
          action={
            todayTasks.data && todayTasks.data.length > 0 ? (
              <Link to="/schedule" className={h.cardLink}>
                計画を見る
              </Link>
            ) : undefined
          }
        >
          {todayTasks.loading && <Loading />}
          {todayTasks.error && <Notice tone="error">{todayTasks.error}</Notice>}
          {todayTasks.data && todayTasks.data.length === 0 && (
            <EmptyState
              icon={<CalendarIcon />}
              title={exams.data?.length ? '今日の予定はありません' : '予定はまだありません'}
              text={
                exams.data?.length
                  ? 'ゆっくり休むか、苦手な単元をAI先生と復習しよう。'
                  : 'テストを登録すると、今日やることを計画します。'
              }
              action={
                !exams.data?.length && (
                  <Link to="/schedule">
                    <Button variant="secondary" size="sm">
                      計画をつくる
                    </Button>
                  </Link>
                )
              }
            />
          )}
          {todayTasks.data && todayTasks.data.length > 0 && (
            <>
              <p className={h.todayMeta}>
                {todayTasks.data.filter((t) => t.status === 'done').length}/{todayTasks.data.length} 完了・合計{' '}
                {formatMinutes(todayTasks.data.reduce((a, t) => a + t.planned_minutes, 0))}
              </p>
              <ul className={s.list}>
                {todayTasks.data.map((t) => {
                  const sub = subjectOf.get(t.subject_id)
                  return (
                    <li key={t.id} className={`${s.listItem} ${t.status !== 'todo' ? h.taskDone : ''}`}>
                      {sub && <SubjectBadge name={sub.name} color={sub.color} />}
                      <span className={h.taskKind}>{TASK_KIND_LABEL[t.kind]}</span>
                      <span className={h.taskTitle}>{t.title}</span>
                      <span className={h.taskMinutes}>{t.status === 'done' ? '完了' : `${t.planned_minutes}分`}</span>
                    </li>
                  )
                })}
              </ul>
            </>
          )}
        </Card>

        {/* テストまでの残り日数 */}
        <Card title="テストまで" icon={<FlagIcon size={18} />}>
          {exams.data && exams.data.length > 0 ? (
            <div className={h.exam}>
              <p className={h.examName}>{exams.data[0].name}</p>
              <p className={s.bigNumber}>
                あと{exams.data[0].days_left}
                <span className={s.unitText}>日</span>
              </p>
              <p className="muted" style={{ fontSize: 'var(--fs-xs)' }}>
                {formatDay(exams.data[0].exam_date)}
                {exams.data.length > 1 && `・ほか${exams.data.length - 1}件`}
              </p>
            </div>
          ) : (
            <EmptyState icon={<FlagIcon />} title="テスト未登録" text="テスト日を登録すると残り日数が表示されます。" />
          )}
        </Card>
        {/* 学習状況の概要 */}
        <Card className={`${s.span3} ${s.span2}`} title="学習状況" icon={<BookIcon size={18} />}>
          {subjects.loading && <Loading />}
          {subjects.error && <Notice tone="error">{subjects.error}</Notice>}
          {subjects.data && subjects.data.length === 0 && (
            <EmptyState
              icon={<BookIcon />}
              title="教科を登録しよう"
              text="まずは勉強している教科と単元を登録しましょう。AIの説明や計画づくりに使われます。"
              action={
                <Link to="/settings">
                  <Button size="sm">教科を登録</Button>
                </Link>
              }
            />
          )}
          {subjects.data && subjects.data.length > 0 && (
            <ul className={s.list}>
              {subjects.data.map((sub) => {
                const measured = sub.units.filter((u) => u.mastery !== null)
                const avg = measured.length
                  ? Math.round(measured.reduce((a, u) => a + (u.mastery ?? 0), 0) / measured.length)
                  : null
                return (
                  <li key={sub.id} className={s.listItem}>
                    <SubjectBadge name={sub.name} color={sub.color} />
                    <span className="muted" style={{ fontSize: 'var(--fs-sm)' }}>
                      {SELF_RATING_LABEL[sub.self_rating]}・単元 {sub.units.length}
                    </span>
                    <div className={h.meter} aria-label={`理解度 ${avg ?? '未測定'}`}>
                      <div className={h.meterFill} style={{ width: `${avg ?? 0}%` }} />
                    </div>
                    <span className={h.meterLabel}>{avg === null ? '未測定' : `${avg}%`}</span>
                  </li>
                )
              })}
            </ul>
          )}
        </Card>
      </div>
    </>
  )
}
