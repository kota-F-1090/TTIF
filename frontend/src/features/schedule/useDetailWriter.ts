/**
 * AI に学習内容を書かせる処理の状態管理。
 * 1日書けるごとに onTasks が呼ばれるので、画面の予定をその場で書き換えられる。
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { errorMessage } from '../../api/client'
import { streamDetails, type PlanTask } from '../../api/schedule'

export type WriterState = {
  running: boolean
  total: number
  done: number
  error: string | null
  finished: boolean
}

const IDLE: WriterState = { running: false, total: 0, done: 0, error: null, finished: false }

export function useDetailWriter(onTasks: (tasks: PlanTask[]) => void) {
  const [state, setState] = useState<WriterState>(IDLE)
  const abortRef = useRef<AbortController | null>(null)
  const onTasksRef = useRef(onTasks)
  onTasksRef.current = onTasks

  const stop = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    setState((s) => ({ ...s, running: false }))
  }, [])

  const start = useCallback(async (examId: number, days: number) => {
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setState({ ...IDLE, running: true })
    try {
      await streamDetails(
        examId,
        days,
        (e) => {
          if (e.event === 'start') setState((s) => ({ ...s, total: e.data.total }))
          else if (e.event === 'day') {
            onTasksRef.current(e.data.tasks)
            setState((s) => ({ ...s, done: s.done + 1 }))
          } else if (e.event === 'error') setState((s) => ({ ...s, error: e.data.message }))
          else if (e.event === 'done') setState((s) => ({ ...s, finished: true }))
        },
        controller.signal,
      )
    } catch (e) {
      setState((s) => ({ ...s, error: errorMessage(e) }))
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null
        setState((s) => ({ ...s, running: false }))
      }
    }
  }, [])

  const reset = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    setState(IDLE)
  }, [])

  // 画面を離れたら止める（書き終えた日の分はサーバーに保存済み）
  useEffect(() => () => abortRef.current?.abort(), [])

  return { state, start, stop, reset }
}
