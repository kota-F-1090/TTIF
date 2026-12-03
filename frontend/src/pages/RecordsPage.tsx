/**
 * 学習記録画面：タイマーの記録を日別・週別・教科別に集計して表示する。
 * 集計はサーバー（SQL の GROUP BY）で行い、画面は受け取った数字を描くだけにする。
 */
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { subjectsApi } from '../api/endpoints'
import { formatMinutes, parseDate } from '../api/schedule'
import { studyApi, type SubjectStat } from '../api/study'
import type { Subject } from '../api/types'
import { ChartIcon } from '../components/icons'
import { Button, Card, EmptyState, Loading, Notice, PageHeader } from '../components/ui'
import { CHART_COLOR, NO_SUBJECT_COLOR } from '../features/records/chartColors'
import { StackedChart, type ChartRow } from '../features/records/StackedChart'
import { useAsync } from '../hooks/useAsync'
import s from './pages.module.css'
import st from '../features/records/records.module.css'

const VIEWS = [
  { id: 'daily', label: '日別' },
  { id: 'weekly', label: '週別' },
  { id: 'subject', label: '教科別' },
] as const
type View = (typeof VIEWS)[number]['id']

const PERIODS = [
  { days: 7, label: '7日' },
  { days: 30, label: '30日' },
  { days: 0, label: 'すべて' },
]

const md = (s: string) => {
  const d = parseDate(s)
  return `${d.getMonth() + 1}/${d.getDate()}`
}

export function RecordsPage() {
  const [view, setView] = useState<View>('daily')
  const subjects = useAsync(() => subjectsApi.list(), [])
  const summary = useAsync(() => studyApi.summary(), [])

  return (
    <>
      <PageHeader
        title="学習記録"
        subtitle="がんばった時間をふり返ろう"
        actions={
          <div className={s.segmented} role="tablist" aria-label="表示の切り替え">
            {VIEWS.map((v) => (
              <button
                key={v.id}
                role="tab"
                aria-selected={view === v.id}
                className={`${s.segment} ${view === v.id ? s.segmentActive : ''}`}
                onClick={() => setView(v.id)}
              >
                {v.label}
              </button>
            ))}
          </div>
        }
      />
      <div className={s.stack}>
        {summary.error && <Notice tone="error">{summary.error}</Notice>}
        {summary.data && (
          <div className={st.tiles}>
            <Tile label="今日" value={formatMinutes(summary.data.today_minutes)} />
            <Tile label="今週（月曜から）" value={formatMinutes(summary.data.week_minutes)} />
            <Tile label="連続して勉強" value={`${summary.data.streak_days}日`} />
            <Tile
              label="これまでの合計"
              value={formatMinutes(summary.data.total_minutes)}
              sub={`${summary.data.session_count}回`}
            />
          </div>
        )}
        {summary.data?.session_count === 0 ? (
          <Card>
            <EmptyState
              icon={<ChartIcon />}
              title="まだ記録がありません"
              text="タイマーで勉強すると、ここにグラフで表示されます。"
              action={
                <Link to="/timer">
                  <Button size="sm">タイマーを開く</Button>
                </Link>
              }
            />
          </Card>
        ) : (
          subjects.data && (
            <>
              {view === 'daily' && <DailyCard subjects={subjects.data} />}
              {view === 'weekly' && <WeeklyCard subjects={subjects.data} />}
              {view === 'subject' && <SubjectCard subjects={subjects.data} />}
            </>
          )
        )}
      </div>
    </>
  )
}

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className={st.tile}>
      <span className={st.tileLabel}>{label}</span>
      <span className={st.tileValue}>{value}</span>
      {sub && <span className={st.tileSub}>{sub}</span>}
    </div>
  )
}

function DailyCard({ subjects }: { subjects: Subject[] }) {
  const daily = useAsync(() => studyApi.daily(14), [])
  const rows = useMemo<ChartRow[]>(
    () =>
      (daily.data ?? []).map((d) => ({
        key: d.date,
        label: md(d.date),
        total: d.total_minutes,
        subjects: d.subjects,
      })),
    [daily.data],
  )
  const total = rows.reduce((a, r) => a + r.total, 0)
  return (
    <Card
      title="直近14日の勉強時間"
      icon={<ChartIcon size={18} />}
      action={<span className={st.cardMeta}>合計 {formatMinutes(total)}</span>}
    >
      {daily.loading && <Loading />}
      {daily.error && <Notice tone="error">{daily.error}</Notice>}
      {daily.data && <StackedChart rows={rows} subjects={subjects} caption="直近14日の勉強時間" />}
    </Card>
  )
}

function WeeklyCard({ subjects }: { subjects: Subject[] }) {
  const weekly = useAsync(() => studyApi.weekly(8), [])
  const rows = useMemo<ChartRow[]>(
    () =>
      (weekly.data ?? []).map((w) => ({
        key: w.week_start,
        label: `${md(w.week_start)}〜`,
        total: w.total_minutes,
        subjects: w.subjects,
      })),
    [weekly.data],
  )
  const weeksWithStudy = rows.filter((r) => r.total > 0)
  const average = weeksWithStudy.length
    ? Math.round(weeksWithStudy.reduce((a, r) => a + r.total, 0) / weeksWithStudy.length)
    : 0
  return (
    <Card
      title="直近8週の勉強時間"
      icon={<ChartIcon size={18} />}
      action={<span className={st.cardMeta}>勉強した週の平均 {formatMinutes(average)}</span>}
    >
      {weekly.loading && <Loading />}
      {weekly.error && <Notice tone="error">{weekly.error}</Notice>}
      {weekly.data && <StackedChart rows={rows} subjects={subjects} caption="直近8週の勉強時間（週は月曜はじまり）" />}
    </Card>
  )
}

function SubjectCard({ subjects }: { subjects: Subject[] }) {
  const [days, setDays] = useState(30)
  const stats = useAsync(() => studyApi.bySubject(days), [days])
  const subjectOf = new Map(subjects.map((x) => [x.id, x]))
  const list = stats.data ?? []
  const total = list.reduce((a, x) => a + x.minutes, 0)
  const max = Math.max(1, ...list.map((x) => x.minutes))

  const nameOf = (x: SubjectStat) =>
    (x.subject_id !== null ? subjectOf.get(x.subject_id)?.name : undefined) ?? '教科なし'
  const colorOf = (x: SubjectStat) => {
    const sub = x.subject_id !== null ? subjectOf.get(x.subject_id) : undefined
    return sub ? CHART_COLOR[sub.color] : NO_SUBJECT_COLOR
  }

  return (
    <Card title="教科ごとの勉強時間" icon={<ChartIcon size={18} />}>
      {/* スマホでもボタンが折り返さないよう、期間の切り替えはタイトルの横ではなく本文の1行目に置く */}
      <div className={st.periodRow}>
        <span className={st.cardMeta}>{list.length > 0 && <>合計 {formatMinutes(total)}</>}</span>
        <div className={s.segmented} role="group" aria-label="期間">
          {PERIODS.map((p) => (
            <button
              key={p.days}
              type="button"
              aria-pressed={days === p.days}
              className={`${s.segment} ${days === p.days ? s.segmentActive : ''}`}
              onClick={() => setDays(p.days)}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>
      {stats.loading && <Loading />}
      {stats.error && <Notice tone="error">{stats.error}</Notice>}
      {stats.data && list.length === 0 && <EmptyState icon={<ChartIcon />} title="この期間の記録はありません" />}
      {list.length > 0 && (
        <>
          {/* 量の比較は円グラフより棒の長さの方が正確に読めるので、横棒で表す */}
          <ul className={st.subjectBars}>
            {list.map((x) => {
              const pct = total ? Math.round((x.minutes / total) * 100) : 0
              return (
                <li key={x.subject_id ?? 'none'} className={st.subjectBar}>
                  <span className={st.subjectName}>{nameOf(x)}</span>
                  <span className={st.barTrack}>
                    <span
                      className={st.barFill}
                      style={{
                        width: `${(x.minutes / max) * 100}%`,
                        background: colorOf(x),
                      }}
                      title={`${nameOf(x)}：${x.minutes}分（${pct}%）`}
                    />
                  </span>
                  <span className={st.subjectValue}>
                    {formatMinutes(x.minutes)}
                    <span className={st.subjectPct}>
                      {pct}%・{x.sessions}回
                    </span>
                  </span>
                </li>
              )
            })}
          </ul>
        </>
      )}
    </Card>
  )
}
