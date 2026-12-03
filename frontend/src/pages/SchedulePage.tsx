/**
 * 学習スケジュール画面。
 * テストを登録すると、アルゴリズムが日別の予定を作り、AI が具体的な学習内容を書き足す。
 */
import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { subjectsApi } from '../api/endpoints'
import { formatDay, scheduleApi, type ExamDetail } from '../api/schedule'
import { CalendarIcon, FlagIcon, PlusIcon, SparkleIcon } from '../components/icons'
import { Button, Card, EmptyState, Loading, Notice, PageHeader } from '../components/ui'
import { ExamForm } from '../features/schedule/ExamForm'
import { ExamView } from '../features/schedule/ExamView'
import { useAsync } from '../hooks/useAsync'
import s from './pages.module.css'
import c from './SchedulePage.module.css'
import st from '../features/schedule/schedule.module.css'

const STEPS = [
  { icon: <FlagIcon size={18} />, title: 'テストを登録', text: '教科・テスト日・範囲・得意/苦手・1日の勉強時間を入力' },
  { icon: <SparkleIcon size={18} />, title: '計画を自動で作成', text: '苦手を優先し、直前は復習中心。無理のない量に調整' },
  { icon: <CalendarIcon size={18} />, title: '毎日こなして修正', text: 'できなかった分は、残りの日数で組み直し' },
]

export function SchedulePage() {
  const subjects = useAsync(() => subjectsApi.list(), [])
  const exams = useAsync(() => scheduleApi.listExams(), [])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [exam, setExam] = useState<ExamDetail | null>(null)
  const [justCreated, setJustCreated] = useState<number | null>(null)
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // 最初はテスト日が一番近いテストを開く
  const list = exams.data ?? []
  const currentId = selectedId ?? list[0]?.id ?? null

  useEffect(() => {
    if (currentId === null) {
      setExam(null)
      return
    }
    if (exam?.id === currentId) return
    let cancelled = false
    setError(null)
    scheduleApi
      .getExam(currentId)
      .then((e) => !cancelled && setExam(e))
      .catch((e) => !cancelled && setError(errorMessage(e)))
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentId])

  const onCreated = (created: ExamDetail) => {
    setCreating(false)
    setExam(created)
    setSelectedId(created.id)
    setJustCreated(created.id)
    void exams.reload()
    void subjects.reload() // 範囲の行が単元として追加されている
  }

  const onChange = (updated: ExamDetail) => {
    setExam(updated)
    // 一覧の残り日数・進み具合も合わせる
    exams.setData((l) => l?.map((x) => (x.id === updated.id ? { ...x, ...updated } : x)) ?? null)
  }

  const onDeleted = () => {
    setExam(null)
    setSelectedId(null)
    setJustCreated(null)
    void exams.reload()
  }

  const loading = subjects.loading || exams.loading
  const loadError = subjects.error || exams.error
  const showForm = creating || (!loading && !loadError && list.length === 0)

  return (
    <>
      <PageHeader
        title="学習スケジュール"
        subtitle="テストまでの計画を立てて、毎日こなしていこう"
        actions={
          !showForm && (
            <Button onClick={() => setCreating(true)}>
              <PlusIcon size={16} />
              テストを登録
            </Button>
          )
        }
      />
      <div className={s.stack}>
        {loading && <Loading />}
        {loadError && <Notice tone="error">{loadError}</Notice>}

        {list.length > 1 && !showForm && (
          <div className={st.examTabs} role="tablist" aria-label="テスト">
            {list.map((e) => (
              <button
                key={e.id}
                role="tab"
                aria-selected={e.id === currentId}
                className={`${st.examTab} ${e.id === currentId ? st.examTabActive : ''}`}
                onClick={() => setSelectedId(e.id)}
              >
                {e.name}
                <span className={st.examTabSub}>
                  {formatDay(e.exam_date)}・あと{e.days_left}日
                </span>
              </button>
            ))}
          </div>
        )}

        {showForm && subjects.data && (
          <>
            {list.length === 0 && (
              <Card title="計画づくりの流れ">
                <ol className={c.steps}>
                  {STEPS.map((step, i) => (
                    <li key={step.title} className={c.step}>
                      <span className={c.stepIcon}>{step.icon}</span>
                      <div>
                        <p className={c.stepTitle}>
                          <span className={c.stepNum}>{i + 1}</span>
                          {step.title}
                        </p>
                        <p className={c.stepText}>{step.text}</p>
                      </div>
                    </li>
                  ))}
                </ol>
              </Card>
            )}
            <Card title="テストを登録" icon={<FlagIcon size={18} />}>
              <ExamForm
                subjects={subjects.data}
                onCreated={onCreated}
                onCancel={list.length > 0 ? () => setCreating(false) : undefined}
              />
            </Card>
          </>
        )}

        {!showForm && error && <Notice tone="error">{error}</Notice>}
        {!showForm && exam && subjects.data && (
          <ExamView
            key={exam.id}
            exam={exam}
            subjects={subjects.data}
            autoWrite={justCreated === exam.id}
            onChange={onChange}
            onDeleted={onDeleted}
          />
        )}
        {!showForm && !exam && !error && !loading && list.length > 0 && <Loading />}
        {!showForm && !loading && list.length === 0 && !loadError && (
          <EmptyState icon={<CalendarIcon />} title="まだ計画がありません" />
        )}
      </div>
    </>
  )
}
