/**
 * 勉強タイマー画面。
 * STEP 3：教科選択・プリセット選択・表示の骨組み。
 * STEP 4：カウントダウン・一時停止/再開・終了通知・記録の保存をつなぐ。
 */
import { useState } from 'react'
import { subjectsApi } from '../api/endpoints'
import { Button, Card, Notice, PageHeader } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import s from './pages.module.css'
import tm from './TimerPage.module.css'

const PRESETS = [25, 50, 60]

export function TimerPage() {
  const subjects = useAsync(() => subjectsApi.list(), [])
  const [minutes, setMinutes] = useState(25)
  const [subjectId, setSubjectId] = useState<number | ''>('')

  return (
    <>
      <PageHeader title="勉強タイマー" subtitle="集中する時間を決めてスタート" />
      <div className={s.stack}>
        <Notice tone="info">タイマーの動作と記録の保存は STEP 4 で実装します（現在は画面のみ）。</Notice>
        <Card>
          <div className={tm.layout}>
            <div className={tm.ring}>
              <div className={tm.ringInner}>
                <span className={tm.time}>{String(minutes).padStart(2, '0')}:00</span>
                <span className="muted" style={{ fontSize: 'var(--fs-sm)' }}>
                  {subjects.data?.find((x) => x.id === subjectId)?.name ?? '教科未選択'}
                </span>
              </div>
            </div>

            <div className={tm.controls}>
              <div>
                <label className="label" htmlFor="timer-subject">
                  教科
                </label>
                <select
                  id="timer-subject"
                  className="select"
                  value={subjectId}
                  onChange={(e) => setSubjectId(e.target.value ? Number(e.target.value) : '')}
                >
                  <option value="">選択してください</option>
                  {subjects.data?.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.name}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <span className="label">時間</span>
                <div className={s.row}>
                  {PRESETS.map((p) => (
                    <button
                      key={p}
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
                      max={240}
                      className="input"
                      value={minutes}
                      onChange={(e) => setMinutes(Math.min(240, Math.max(1, Number(e.target.value) || 1)))}
                      aria-label="時間（分）"
                    />
                    <span className="muted">分</span>
                  </label>
                </div>
              </div>

              <Button disabled title="STEP 4 で実装します" className={tm.start}>
                スタート
              </Button>
            </div>
          </div>
        </Card>
      </div>
    </>
  )
}
