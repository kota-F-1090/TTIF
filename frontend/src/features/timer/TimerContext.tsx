/**
 * 勉強タイマーの状態を、アプリ全体で1つだけ持つ（React Context）。
 *
 * - ほかの画面に移ってもタイマーは止まらず、時間になったら音と通知で知らせる
 * - 経過時間は「1秒ごとに1を足す」のではなく「開始時刻との差」で計算する。
 *   ブラウザはタブが裏に回ると setInterval を間引くため、足し算方式だと時間がずれる
 * - 状態は localStorage に保存するので、再読み込みしてもタイマーは続く
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { formatClock } from '../../api/study'
import { playChime, showNotification, unlockAudio, unlockAudioOnNextInteraction } from './alerts'

const STORAGE_KEY = 'ttif.timer.v1'

export interface TimerSession {
  phase: 'running' | 'paused' | 'finished'
  subjectId: number | null
  taskId: number | null // 計画の予定から始めたとき
  taskTitle: string | null
  plannedSeconds: number
  startedAt: number // 最初にスタートした時刻（ミリ秒）
  runningSince: number | null // 今回動き始めた時刻（一時停止中は null）
  accumulatedMs: number // これまでに動いていた時間の合計（今回の分を除く）
  alerted: boolean // 時間になった知らせを出したか
  endedAt: number | null // 「終了」を押した時刻
}

export interface StartOptions {
  subjectId: number | null
  taskId?: number | null
  taskTitle?: string | null
  minutes: number
}

interface TimerValue {
  session: TimerSession | null
  elapsedSeconds: number
  remainingSeconds: number // マイナスなら超過
  start: (o: StartOptions) => void
  pause: () => void
  resume: () => void
  extend: (minutes: number) => void
  finish: () => void
  backToPaused: () => void
  clear: () => void
}

const TimerContext = createContext<TimerValue | null>(null)

function load(): TimerSession | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? (JSON.parse(raw) as TimerSession) : null
  } catch {
    return null
  }
}

function save(s: TimerSession | null): void {
  try {
    if (s) localStorage.setItem(STORAGE_KEY, JSON.stringify(s))
    else localStorage.removeItem(STORAGE_KEY)
  } catch {
    /* 保存できない環境（プライベートモード等）でも、タイマー自体は動く */
  }
}

export function elapsedMs(s: TimerSession, now: number): number {
  return s.accumulatedMs + (s.runningSince !== null ? now - s.runningSince : 0)
}

export function TimerProvider({ children }: { children: ReactNode }) {
  const [session, setSessionState] = useState<TimerSession | null>(load)
  const [now, setNow] = useState(() => Date.now())

  const setSession = useCallback((updater: (s: TimerSession | null) => TimerSession | null) => {
    setSessionState((prev) => {
      const next = updater(prev)
      save(next)
      return next
    })
  }, [])

  // 動いている間だけ画面を更新する（250ms ごと。表示の秒がなめらかに変わるように）
  const running = session?.phase === 'running'
  useEffect(() => {
    if (!running) return
    setNow(Date.now())
    const id = window.setInterval(() => setNow(Date.now()), 250)
    const onVisible = () => setNow(Date.now())
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      window.clearInterval(id)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [running])

  // 再読み込みでタイマーを復元したときは、最初の操作で音の準備をする（時間になったら鳴るように）
  useEffect(() => {
    if (load()) unlockAudioOnNextInteraction()
  }, [])

  // 別のタブでタイマーを操作したら、こちらにも反映する
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === STORAGE_KEY) setSessionState(load())
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  // スタート直後は now が古いことがあるので、マイナスにならないようにする
  const elapsed = session
    ? Math.max(0, Math.floor(elapsedMs(session, session.phase === 'finished' ? (session.endedAt ?? now) : now) / 1000))
    : 0
  const remaining = session ? session.plannedSeconds - elapsed : 0

  // 時間になったら1回だけ知らせる
  useEffect(() => {
    if (session?.phase === 'running' && !session.alerted && remaining <= 0) {
      playChime()
      showNotification('時間になりました', 'おつかれさま！休憩するか、続けるかを選びましょう。')
      setSession((s) => (s ? { ...s, alerted: true } : s))
    }
  }, [session, remaining, setSession])

  // タブのタイトルに残り時間を出す（ほかのタブを見ていても分かるように）
  useEffect(() => {
    const base = 'TTIF'
    if (session && session.phase !== 'finished') {
      const label = remaining >= 0 ? formatClock(remaining) : `+${formatClock(-remaining)}`
      document.title = `${session.phase === 'paused' ? '⏸ ' : ''}${label} | ${base}`
    } else {
      document.title = base
    }
  }, [session, remaining])

  const start = useCallback(
    (o: StartOptions) => {
      unlockAudio()
      const t = Date.now()
      setNow(t)
      setSession(() => ({
        phase: 'running',
        subjectId: o.subjectId,
        taskId: o.taskId ?? null,
        taskTitle: o.taskTitle ?? null,
        plannedSeconds: Math.round(o.minutes * 60),
        startedAt: t,
        runningSince: t,
        accumulatedMs: 0,
        alerted: false,
        endedAt: null,
      }))
    },
    [setSession],
  )

  const pause = useCallback(() => {
    const t = Date.now()
    setSession((s) =>
      s && s.phase === 'running'
        ? {
            ...s,
            phase: 'paused',
            accumulatedMs: elapsedMs(s, t),
            runningSince: null,
          }
        : s,
    )
  }, [setSession])

  const resume = useCallback(() => {
    unlockAudio()
    const t = Date.now()
    setNow(t)
    setSession((s) => (s && s.phase === 'paused' ? { ...s, phase: 'running', runningSince: t } : s))
  }, [setSession])

  const extend = useCallback(
    (minutes: number) => {
      setSession((s) => {
        if (!s) return s
        // 超過していたら「今から◯分」にする
        const elapsedSec = Math.floor(elapsedMs(s, Date.now()) / 1000)
        const base = Math.max(s.plannedSeconds, elapsedSec)
        return { ...s, plannedSeconds: base + minutes * 60, alerted: false }
      })
    },
    [setSession],
  )

  const finish = useCallback(() => {
    const t = Date.now()
    setSession((s) =>
      s && s.phase !== 'finished'
        ? {
            ...s,
            phase: 'finished',
            accumulatedMs: elapsedMs(s, t),
            runningSince: null,
            endedAt: t,
          }
        : s,
    )
  }, [setSession])

  // 「終了」を押したけれど、やっぱり続ける
  const backToPaused = useCallback(() => {
    setSession((s) => (s && s.phase === 'finished' ? { ...s, phase: 'paused', endedAt: null } : s))
  }, [setSession])

  const clear = useCallback(() => setSession(() => null), [setSession])

  const value = useMemo<TimerValue>(
    () => ({
      session,
      elapsedSeconds: elapsed,
      remainingSeconds: remaining,
      start,
      pause,
      resume,
      extend,
      finish,
      backToPaused,
      clear,
    }),
    [session, elapsed, remaining, start, pause, resume, extend, finish, backToPaused, clear],
  )

  return <TimerContext.Provider value={value}>{children}</TimerContext.Provider>
}

export function useTimer(): TimerValue {
  const v = useContext(TimerContext)
  if (!v) throw new Error('useTimer は TimerProvider の中で使ってください')
  return v
}
