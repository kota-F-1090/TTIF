/**
 * サーバー（FastAPI）との通信を1か所にまとめたもの。
 * 画面のコードは fetch を直接使わず、必ずこの api() を通す。
 * そうすると、エラーの扱い方を全画面でそろえられる。
 */

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

type FastApiValidationError = { msg: string; loc?: (string | number)[] }

function extractMessage(body: unknown, fallback: string): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
    // 入力チェックのエラー（422）は配列で返ってくる
    if (Array.isArray(detail)) {
      return '入力内容を確認してください：' + (detail as FastApiValidationError[]).map((d) => d.msg).join(' / ')
    }
  }
  return fallback
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...init.headers },
    })
  } catch {
    throw new ApiError(0, 'サーバーに接続できません。TTIF のサーバーが起動しているか確認してください。')
  }

  if (!res.ok) {
    let body: unknown = null
    try {
      body = await res.json()
    } catch {
      /* JSON でないエラー本文は無視 */
    }
    throw new ApiError(res.status, extractMessage(body, `エラーが発生しました（${res.status}）`))
  }

  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

export const json = (data: unknown) => JSON.stringify(data)

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message
  if (e instanceof Error) return e.message
  return '予期しないエラーが発生しました'
}
