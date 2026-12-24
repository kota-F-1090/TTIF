/** AI（Ollama）の接続状態を小さく表示する。クリックで設定画面へ。 */
import { Link } from 'react-router-dom'
import { useLLMStatus } from '../../hooks/useLLMStatus'
import s from './LLMStatusChip.module.css'

export function LLMStatusChip({ compact = false }: { compact?: boolean }) {
  const { status, loading } = useLLMStatus()

  let tone: 'ok' | 'warn' | 'ng' | 'wait' = 'wait'
  let label = '確認中…'
  if (!loading && status) {
    if (!status.connected) {
      tone = 'ng'
      label = 'AI未接続'
    } else if (!status.model_available) {
      tone = 'warn'
      label = 'モデル未導入'
    } else {
      tone = 'ok'
      label = status.model
    }
  } else if (!loading) {
    tone = 'ng'
    label = 'サーバー未接続'
  }

  return (
    <Link to="/settings" className={`${s.chip} ${s[tone]} ${compact ? s.compact : ''}`} title={`AI: ${label}`}>
      <span className={s.dot} />
      <span className={s.label}>{compact ? (tone === 'ok' ? 'AI' : label) : `AI: ${label}`}</span>
    </Link>
  )
}
