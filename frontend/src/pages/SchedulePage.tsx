/**
 * 学習スケジュール画面。
 * STEP 3：画面の骨組み。STEP 4 でテスト登録フォーム・計画生成・日別予定・再計画をつなぐ。
 */
import { CalendarIcon, FlagIcon, SparkleIcon } from '../components/icons'
import { Button, Card, EmptyState, Notice, PageHeader } from '../components/ui'
import s from './pages.module.css'
import c from './SchedulePage.module.css'

const STEPS = [
  { icon: <FlagIcon size={18} />, title: 'テストを登録', text: '教科・テスト日・範囲・得意/苦手・1日の勉強時間を入力' },
  { icon: <SparkleIcon size={18} />, title: 'AIが計画を作成', text: '苦手を優先し、直前は復習中心。無理のない量に調整' },
  { icon: <CalendarIcon size={18} />, title: '毎日こなして修正', text: 'できなかった分は、残りの日数で自動的に組み直し' },
]

export function SchedulePage() {
  return (
    <>
      <PageHeader
        title="学習スケジュール"
        subtitle="テストまでの計画をAIと一緒に立てよう"
        actions={
          <Button disabled title="STEP 4 で実装します">
            テストを登録
          </Button>
        }
      />
      <div className={s.stack}>
        <Notice tone="info">テスト登録と計画生成は STEP 4 で実装します（現在は画面のみ）。</Notice>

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

        <Card title="日別の予定" icon={<CalendarIcon size={18} />}>
          <EmptyState
            icon={<CalendarIcon />}
            title="まだ計画がありません"
            text="テストを登録すると、日付ごと・教科ごとの予定がここに並びます。"
          />
        </Card>
      </div>
    </>
  )
}
