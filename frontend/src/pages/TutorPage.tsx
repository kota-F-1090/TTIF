/**
 * AI家庭教師の画面。
 * 状態管理（送信・ストリーミング）は useTutorChat、部品は features/tutor/ にあり、
 * この画面はそれらを組み合わせて配置する役割だけを持つ。
 */
import { useCallback, useEffect, useMemo, useState, type KeyboardEvent } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { subjectsApi } from '../api/endpoints'
import { tutorApi, type SendAction } from '../api/tutor'
import { HistoryIcon, SendIcon, SparkleIcon } from '../components/icons'
import { Button, Notice } from '../components/ui'
import { ConversationList } from '../features/tutor/ConversationList'
import { LearnerBar } from '../features/tutor/LearnerBar'
import { MessageList } from '../features/tutor/MessageList'
import { MODE_BY_ID, TUTOR_MODES, type TutorMode } from '../features/tutor/modes'
import tt from '../features/tutor/tutor.module.css'
import { useTutorChat } from '../features/tutor/useTutorChat'
import { useAsync } from '../hooks/useAsync'
import { useLLMStatus } from '../hooks/useLLMStatus'
import t from './TutorPage.module.css'

type LocationState = { draft?: string; mode?: TutorMode; subjectId?: number; unitId?: number } | null

const isTouch = () => window.matchMedia('(hover: none)').matches

export function TutorPage() {
  const location = useLocation()
  const incoming = location.state as LocationState

  const [mode, setMode] = useState<TutorMode>(incoming?.mode ?? 'question')
  const [subjectId, setSubjectId] = useState<number | ''>(incoming?.subjectId ?? '')
  const [unitId, setUnitId] = useState<number | ''>(incoming?.unitId ?? '')
  const [draft, setDraft] = useState(incoming?.draft ?? '')
  const [historyOpen, setHistoryOpen] = useState(false)

  const llm = useLLMStatus()
  const subjects = useAsync(() => subjectsApi.list(), [])
  const conversations = useAsync(() => tutorApi.list(), [])
  const learner = useAsync(
    () => tutorApi.learnerSummary(subjectId || null, unitId || null),
    [subjectId, unitId],
  )

  const refreshAfterTurn = useCallback(() => {
    void conversations.reload()
    void learner.reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const chat = useTutorChat(refreshAfterTurn)

  const units = useMemo(
    () => subjects.data?.find((s) => s.id === subjectId)?.units ?? [],
    [subjects.data, subjectId],
  )
  const current = MODE_BY_ID[mode]

  // ホーム画面から質問を引き継いだら、履歴に残らないよう state を消しておく
  useEffect(() => {
    if (incoming) window.history.replaceState({}, '')
  }, [incoming])

  const openConversation = async (id: number) => {
    setHistoryOpen(false)
    const detail = await chat.load(id)
    if (detail) {
      setMode(detail.mode)
      setSubjectId(detail.subject_id ?? '')
      setUnitId(detail.unit_id ?? '')
    }
  }

  const newConversation = () => {
    setHistoryOpen(false)
    chat.reset()
  }

  const deleteConversation = async (id: number) => {
    if (!window.confirm('この会話を削除しますか？（元に戻せません）')) return
    try {
      await tutorApi.remove(id)
      if (chat.conversationId === id) chat.reset()
      void conversations.reload()
    } catch (e) {
      chat.setError(errorMessage(e))
    }
  }

  const submit = async (content: string, action?: SendAction) => {
    const text = content.trim()
    if (!text || chat.sending) return
    if (!action) setDraft('')
    const ok = await chat.send({
      content: text,
      mode,
      subject_id: subjectId || null,
      unit_id: unitId || null,
      action,
    })
    if (!ok && !action) setDraft(text) // 失敗したら入力内容を戻す
  }

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    // 日本語入力の変換確定（isComposing）中の Enter では送信しない
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && !isTouch()) {
      e.preventDefault()
      void submit(draft)
    }
  }

  const resolveWeakPoint = async (id: number) => {
    try {
      await tutorApi.resolveWeakPoint(id)
      void learner.reload()
    } catch (e) {
      chat.setError(errorMessage(e))
    }
  }

  // ヒントモード：直前の AI の返答がヒント（解答前）なら「次のヒント」「答えを見る」を出す
  const last = chat.messages[chat.messages.length - 1]
  const lastStage = last?.role === 'assistant' && last.mode === 'hint' ? last.meta.hint_stage : undefined
  const showHintActions = mode === 'hint' && !chat.sending && lastStage !== undefined && lastStage < 4

  // 出題モード：直前の AI の返答の状態に合わせて「ヒント」「解答を見る」「次の問題」「採点に異議」を出す
  const drill = last?.role === 'assistant' && last.mode === 'drill' ? last.meta.drill : undefined
  const showDrillActions = mode === 'drill' && !chat.sending && drill !== undefined

  const llmProblem =
    !llm.loading && (!llm.status ? 'サーバーに接続できません。' : !llm.status.connected ? llm.status.error : !llm.status.model_available ? `モデル「${llm.status.model}」がインストールされていません。` : null)

  const isEmpty = chat.messages.length === 0 && chat.streamingText === null

  return (
    <div className={t.page}>
      {/* 会話履歴 */}
      <aside className={`${t.history} ${historyOpen ? t.historyOpen : ''}`} aria-label="会話履歴">
        <div className={t.historyHeader}>
          <h2 className={t.historyTitle}>会話履歴</h2>
          <Button variant="ghost" size="sm" className={t.historyClose} onClick={() => setHistoryOpen(false)}>
            閉じる
          </Button>
        </div>
        <ConversationList
          conversations={conversations.data ?? []}
          subjects={subjects.data ?? []}
          activeId={chat.conversationId}
          onSelect={(id) => void openConversation(id)}
          onNew={newConversation}
          onDelete={(id) => void deleteConversation(id)}
        />
      </aside>
      {historyOpen && <div className={t.backdrop} onClick={() => setHistoryOpen(false)} />}

      <section className={t.chat}>
        {/* 教科・単元 */}
        <div className={t.toolbar}>
          <select
            className={`select ${t.select}`}
            value={subjectId}
            onChange={(e) => {
              setSubjectId(e.target.value ? Number(e.target.value) : '')
              setUnitId('')
            }}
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
              aria-label={`${m.label}モード：${m.short}`}
              className={`${t.modeChip} ${mode === m.id ? t.modeActive : ''}`}
              onClick={() => setMode(m.id)}
              disabled={chat.sending}
            >
              <span className={t.modeLabel}>{m.label}</span>
              <span className={t.modeShort}>{m.short}</span>
            </button>
          ))}
        </div>

        <LearnerBar summary={learner.data} onResolve={(id) => void resolveWeakPoint(id)} />

        {/* メッセージ */}
        <div className={t.messages}>
          {chat.loading ? null : isEmpty ? (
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
                  <Link to="/settings">教科と単元を登録</Link>すると、理解度に合わせて説明が変わり、苦手も記録されます。
                </p>
              )}
            </div>
          ) : (
            <MessageList
              messages={chat.messages}
              streamingText={chat.streamingText}
              liveEvaluation={chat.liveEvaluation}
              footer={
                showHintActions ? (
                  <div className={tt.hintActions}>
                    <Button variant="secondary" size="sm" onClick={() => void submit('次のヒントをください', 'next_hint')}>
                      次のヒント
                    </Button>
                    <Button variant="ghost" size="sm" onClick={() => void submit('答えと解き方を教えてください', 'reveal')}>
                      答えを見る
                    </Button>
                  </div>
                ) : (
                  showDrillActions && (
                    <div className={tt.hintActions}>
                      {drill.problem_open && drill.hints_left > 0 && (
                        <Button variant="secondary" size="sm" onClick={() => void submit('ヒントをください', 'hint')}>
                          ヒント（残り{drill.hints_left}）
                        </Button>
                      )}
                      {drill.problem_open && (
                        <Button variant="ghost" size="sm" onClick={() => void submit('解答を見せてください', 'answer')}>
                          解答を見る
                        </Button>
                      )}
                      {drill.has_topic && (
                        <Button variant="ghost" size="sm" onClick={() => void submit('次の問題をください', 'next')}>
                          {drill.problem_open ? '別の問題' : '次の問題'}
                        </Button>
                      )}
                      {drill.can_dispute && drill.verdict && drill.verdict !== 'correct' && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void submit('今の採点はおかしいと思います', 'dispute')}
                        >
                          採点に異議
                        </Button>
                      )}
                    </div>
                  )
                )
              }
            />
          )}
        </div>

        {/* 入力欄 */}
        <div className={t.composerWrap}>
          {llmProblem && (
            <Notice tone="error">
              {llmProblem} <Link to="/settings">設定を確認</Link>
            </Notice>
          )}
          {/* 接続の問題と同じ内容なら、エラーを2回並べない */}
          {chat.error && chat.error !== llmProblem && (
            <Notice tone="error">
              {chat.error}{' '}
              <button className={t.linkBtn} onClick={() => chat.setError(null)}>
                閉じる
              </button>
            </Notice>
          )}
          <form
            className={t.composer}
            onSubmit={(e) => {
              e.preventDefault()
              void submit(draft)
            }}
          >
            <textarea
              className={t.composerInput}
              placeholder={current.placeholder}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              maxLength={8000}
              aria-label="メッセージ"
            />
            {chat.sending ? (
              <Button variant="secondary" size="sm" onClick={chat.stop}>
                停止
              </Button>
            ) : (
              <Button type="submit" size="icon" disabled={!draft.trim()} aria-label="送信">
                <SendIcon size={18} />
              </Button>
            )}
          </form>
          <p className={t.disclaimer}>AIの回答は間違うことがあります。大事な内容は教科書や先生にも確認しましょう。</p>
        </div>
      </section>
    </div>
  )
}
