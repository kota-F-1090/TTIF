/**
 * AI の接続状態をアプリ全体で共有するフック。
 * 複数の画面部品が同時に使っても、サーバーへの問い合わせは1回にまとめる（簡易キャッシュ）。
 */
import { useEffect, useState } from 'react'
import { systemApi } from '../api/endpoints'
import type { LLMStatus } from '../api/types'

type State = { status: LLMStatus | null; loading: boolean }

let cache: State = { status: null, loading: true }
let inflight: Promise<void> | null = null
const listeners = new Set<(s: State) => void>()

function emit(next: State) {
  cache = next
  listeners.forEach((fn) => fn(next))
}

export function refreshLLMStatus(): Promise<void> {
  if (inflight) return inflight
  emit({ ...cache, loading: true })
  inflight = systemApi
    .llmStatus()
    .then((status) => emit({ status, loading: false }))
    .catch(() => emit({ status: null, loading: false }))
    .finally(() => {
      inflight = null
    })
  return inflight
}

export function useLLMStatus() {
  const [state, setState] = useState<State>(cache)

  useEffect(() => {
    listeners.add(setState)
    if (cache.status === null) void refreshLLMStatus()
    return () => {
      listeners.delete(setState)
    }
  }, [])

  return { ...state, refresh: refreshLLMStatus }
}
