/**
 * AI家庭教師の画面。
 * STEP 3：画面の骨組み（モード切替・教科/単元の選択・履歴欄・入力欄）。
 * STEP 4：AIとの会話（ストリーミング）・会話の保存・理解度の評価をつなぐ。
 */
import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { subjectsApi } from '../api/endpoints'
import { HistoryIcon, SendIcon, SparkleIcon } from '../components/icons'
import { Button, EmptyState, Notice } from '../components/ui'
import { MODE_BY_ID, TUTOR_MODES, type TutorMode } from '../features/tutor/modes'
import { useAsync } from '../hooks/useAsync'
import t from './TutorPage.module.css'

type LocationState = { draft?: string; mode?: TutorMode } | null

export function TutorPage() {
  const location = useLocation()
  const incoming = location.state as LocationState

  const [mode, setMode] = useState<TutorMode>(incoming?.mode ?? 'question')
  const [subjectId, setSubjectId] = useState<number | ''>('')
  const [unitId, setUnitId] = useState<number | ''>('')
  const [draft, setDraft] = useState(incoming?.draft ?? '')
  const [historyOpen, setHistoryOpen] = useState(false)

  const subjects = useAsync(() => subjectsApi.list(), [])
  const units = useMemo(
    () => subjects.data?.find((s) => s.id === subjectId)?.units ?? [],
    [subjects.data, subjectId],
  )

  // 教科を変えたら単元の選択をリセット
  useEffect(() => setUnitId(''), [subjectId])

  const current = MODE_BY_ID[mode]

  return (
    <div className={t.page}>
      {/* 会話履歴（PCは常に表示、スマホはボタンで開閉） */}
      <aside className={`${t.history} ${historyOpen ? t.historyOpen : ''}`} aria-label="会話履歴">
        <div className={t.historyHeader}>
          <h2 className={t.historyTitle}>会話履歴</h2>
          <Button variant="ghost" size="sm" className={t.historyClose} onClick={() => setHistoryOpen(false)}>
            閉じる
          </Button>
        </div>
        <EmptyState icon={<HistoryIcon />} title="会話はまだありません" text="AIと話した内容は教科・単元ごとにここへ保存されます。" />
      </aside>
      {historyOpen && <div className={t.backdrop} onClick={() => setHistoryOpen(false)} />}

      <section className={t.chat}>
        {/* 上部：教科・単元の選択 */}
        <div className={t.toolbar}>
          <select
            className={`select ${t.select}`}
            value={subjectId}
            onChange={(e) => setSubjectId(e.target.value ? Number(e.target.value) : '')}
            aria-label="教科"
          >
            <option value="">教科を選ぶ</option>
            {subjects.data?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          <select
            className={`select ${t.select}`}
            value={unitId}
            onChange={(e) => setUnitId(e.target.value ? Number(e.target.value) : '')}
            disabled={!subjectId || units.length === 0}
            aria-label="単元"
          >
            <option value="">{subjectId && units.length === 0 ? '単元なし' : '単元を選ぶ'}</option>
            {units.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}
              </option>
            ))}
          </select>
          <Button variant="secondary" size="sm" className={t.historyToggle} onClick={() => setHistoryOpen(true)}>
            <HistoryIcon size={16} />
            履歴
          </Button>
        </div>

        {/* モード切替 */}
        <div className={t.modes} role="tablist" aria-label="学習モード">
          {TUTOR_MODES.map((m) => (
            <button
              key={m.id}
              role="tab"
              aria-selected={mode === m.id}
              className={`${t.modeChip} ${mode === m.id ? t.modeActive : ''}`}
              onClick={() => setMode(m.id)}
            >
              <span className={t.modeLabel}>{m.label}</span>
              <span className={t.modeShort}>{m.short}</span>
            </button>
          ))}
        </div>

        {/* メッセージ表示エリア */}
        <div className={t.messages}>
          <div className={t.intro}>
            <div className={t.introIcon}>
              <SparkleIcon size={22} />
            </div>
            <h2 className={t.introTitle}>{current.label}モード</h2>
            <p className={t.introText}>{current.description}</p>
            <ul className={t.guide}>
              {current.guide.map((g) => (
                <li key={g}>{g}</li>
              ))}
            </ul>
            {subjects.data && subjects.data.length === 0 && (
              <p className={t.introHint}>
                <Link to="/settings">教科と単元を登録</Link>すると、あなたの理解度に合わせて説明が変わります。
              </p>
            )}
          </div>
        </div>

        {/* 入力欄 */}
        <div className={t.composerWrap}>
          <Notice tone="info">AIとの会話機能は STEP 4 で接続します（現在は画面のみ）。</Notice>
          <form className={t.composer} onSubmit={(e) => e.preventDefault()}>
            <textarea
              className={t.composerInput}
              placeholder={current.placeholder}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              rows={1}
            />
            <Button type="submit" size="icon" disabled aria-label="送信">
              <SendIcon size={18} />
            </Button>
          </form>
          <p className={t.disclaimer}>AIの回答は間違うことがあります。大事な内容は教科書や先生にも確認しましょう。</p>
        </div>
      </section>
    </div>
  )
}
