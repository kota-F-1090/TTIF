/**
 * Server-Sent Events（サーバーから少しずつ届くデータ）を受け取る共通処理。
 * AI先生の返答や、学習計画の内容づくりで使う。
 *
 * ブラウザ標準の EventSource は GET しか送れないため、fetch で POST して自分で読み取る。
 */
import { ApiError, json } from './client'

export type SSEEvent = { event: string; data: unknown }

export async function postSSE(
  path: string,
  body: unknown,
  onEvent: (e: SSEEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : json(body),
      signal,
    })
  } catch (e) {
    if ((e as Error).name === 'AbortError') return
    throw new ApiError(0, 'サーバーに接続できません。TTIF のサーバーが起動しているか確認してください。')
  }
  if (!res.ok || !res.body) {
    let message = `エラーが発生しました（${res.status}）`
    try {
      const b = await res.json()
      if (typeof b.detail === 'string') message = b.detail
    } catch {
      /* JSON でないエラー本文は無視 */
    }
    throw new ApiError(res.status, message)
  }

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += value
      // 空行（\n\n）ごとに1つのイベント
      let sep: number
      while ((sep = buffer.indexOf('\n\n')) >= 0) {
        const block = buffer.slice(0, sep)
        buffer = buffer.slice(sep + 2)
        let event = 'message'
        let data = ''
        for (const line of block.split('\n')) {
          if (line.startsWith('event: ')) event = line.slice(7)
          else if (line.startsWith('data: ')) data += line.slice(6)
        }
        if (data) onEvent({ event, data: JSON.parse(data) })
      }
    }
  } catch (e) {
    if ((e as Error).name === 'AbortError') return
    throw new ApiError(0, '通信が途中で切れました。')
  }
}
