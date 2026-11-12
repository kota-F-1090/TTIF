/**
 * 学習記録画面。
 * STEP 3：表示切替（日別・週別・教科別）の骨組み。STEP 4 でタイマーの記録を集計して表示する。
 */
import { useState } from 'react'
import { ChartIcon } from '../components/icons'
import { Card, EmptyState, PageHeader } from '../components/ui'
import s from './pages.module.css'

const VIEWS = [
  { id: 'daily', label: '日別' },
  { id: 'weekly', label: '週別' },
  { id: 'subject', label: '教科別' },
] as const

type View = (typeof VIEWS)[number]['id']

export function RecordsPage() {
  const [view, setView] = useState<View>('daily')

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
      <Card title={`${VIEWS.find((v) => v.id === view)!.label}の勉強時間`} icon={<ChartIcon size={18} />}>
        <EmptyState
          icon={<ChartIcon />}
          title="まだ記録がありません"
          text="タイマーで勉強すると、ここにグラフで表示されます。（集計は STEP 4 で実装します）"
        />
      </Card>
    </>
  )
}
