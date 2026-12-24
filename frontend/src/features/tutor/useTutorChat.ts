/**
 * AI家庭教師の会話の状態を管理するフック。
 * 画面（TutorPage）は「何を表示するか」だけに集中し、
 * 送信・ストリーミング・停止・エラー処理はすべてここで扱う。
 */
import { useCallback, useRef, useState } from 'react'
import { errorMessage } from '../../api/client'
import { streamMessage, tutorApi, type ChatMessage, type Evaluation, type SendBody } from '../../api/tutor'

let tempId = -1

export function useTutorChat(onTurnComplete?: () => void) {
  const [conversationId, setConversationId] = useState<number | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [streamingText, setStreamingText] = useState<string | null>(null)
  // 解説より先に届く、いま進行中の発言の評価（判定中は 'pending'）
  const [liveEvaluation, setLiveEvaluation] = useState<Evaluation | 'pending' | null>(null)
  const [sending, setSending] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  const reset = useCallback(() => {
    abortRef.current?.abort()
    setConversationId(null)
    setMessages([])
    setStreamingText(null)
    setLiveEvaluation(null)
    setError(null)
  }, [])

  const load = useCallback(async (id: number) => {
    abortRef.current?.abort()
    setLoading(true)
    setError(null)
    try {
      const detail = await tutorApi.get(id)
      setConversationId(detail.id)
      setMessages(detail.messages)
      setStreamingText(null)
      return detail
    } catch (e) {
      setError(errorMessage(e))
      return null
    } finally {
      setLoading(false)
    }
  }, [])

  /** 送信する。失敗して発言が取り消された場合は false を返す（入力欄に戻すため）。 */
  const send = useCallback(
    async (body: SendBody): Promise<boolean> => {
      if (sending) return false
      setError(null)
      setSending(true)

      // 画面にはすぐ自分の発言を出す（サーバーの保存を待たない＝楽観的更新）
      const pending: ChatMessage = {
        id: tempId--,
        role: 'user',
        content: body.content,
        mode: body.mode,
        meta: body.action ? { action: body.action } : {},
        created_at: new Date().toISOString(),
      }
      setMessages((m) => [...m, pending])
      setStreamingText('')

      const controller = new AbortController()
      abortRef.current = controller
      let ok = true
      let createdId: number | null = null // この送信で新しく作った会話

      try {
        let id = conversationId
        if (id === null) {
          const created = await tutorApi.create({ mode: body.mode, subject_id: body.subject_id, unit_id: body.unit_id })
          id = createdId = created.id
          setConversationId(id)
          onTurnComplete?.() // 履歴の一覧にすぐ表示する
        }

        await streamMessage(
          id,
          body,
          (e) => {
            switch (e.event) {
              case 'user_message':
                setMessages((m) => m.map((x) => (x.id === pending.id ? e.data : x)))
                break
              case 'delta':
                setStreamingText((t) => (t ?? '') + e.data.text)
                break
              case 'evaluating':
                setLiveEvaluation('pending')
                break
              case 'evaluation':
                setLiveEvaluation(e.data.evaluation)
                break
              case 'assistant_message':
                // 保存済みの返答には評価結果（記録内容つき）が入っているので、仮の評価表示は消す
                setStreamingText(null)
                setLiveEvaluation(null)
                setMessages((m) => [...m, e.data])
                break
              case 'error':
                setError(e.data.message)
                if (e.data.removed_message_id !== undefined) {
                  ok = false
                  setMessages((m) => m.filter((x) => x.id !== e.data.removed_message_id && x.id !== pending.id))
                }
                break
            }
          },
          controller.signal,
        )

        if (controller.signal.aborted) {
          // 停止した場合：サーバーは途中までの返答を保存しているので、少し待ってから読み直す
          await new Promise((r) => setTimeout(r, 500))
          const detail = await tutorApi.get(id)
          setMessages(detail.messages)
        }
      } catch (e) {
        ok = false
        setError(errorMessage(e))
        setMessages((m) => m.filter((x) => x.id !== pending.id))
      } finally {
        // 最初の発言が失敗した（Ollamaが動いていないなど）ときは、空の会話を履歴に残さない
        if (!ok && createdId !== null) {
          await tutorApi.remove(createdId).catch(() => {})
          setConversationId(null)
        }
        setStreamingText(null)
        setLiveEvaluation(null)
        setSending(false)
        abortRef.current = null
        onTurnComplete?.()
      }
      return ok
    },
    [conversationId, sending, onTurnComplete],
  )

  const stop = useCallback(() => abortRef.current?.abort(), [])

  return {
    conversationId,
    messages,
    streamingText,
    liveEvaluation,
    sending,
    loading,
    error,
    setError,
    load,
    reset,
    send,
    stop,
  }
}
