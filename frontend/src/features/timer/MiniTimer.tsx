/** ほかの画面にいるときに、動いているタイマーを小さく表示する（押すとタイマー画面へ）。 */
import { Link, useLocation } from 'react-router-dom'
import { formatClock } from '../../api/study'
import { TimerIcon } from '../../components/icons'
import { useTimer } from './TimerContext'
import s from './MiniTimer.module.css'

export function MiniTimer() {
  const { session, remainingSeconds } = useTimer()
  const { pathname } = useLocation()
  if (!session || pathname.startsWith('/timer')) return null

  const over = remainingSeconds < 0
  const label =
    session.phase === 'finished'
      ? '記録待ち'
      : over
        ? `+${formatClock(-remainingSeconds)}`
        : formatClock(remainingSeconds)

  return (
    <Link
      to="/timer"
      className={`${s.mini} ${over || session.phase === 'finished' ? s.alert : ''} ${session.phase === 'paused' ? s.paused : ''}`}
      aria-label={`タイマー：${session.phase === 'paused' ? '一時停止中 ' : ''}${label}`}
    >
      <TimerIcon size={16} />
      <span className={s.time}>{label}</span>
      {session.phase === 'paused' && <span className={s.state}>停止中</span>}
    </Link>
  )
}
