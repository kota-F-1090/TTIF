/**
 * 時間になったことを知らせる：音（Web Audio）とブラウザ通知（Notification API）。
 * 音声ファイルを使わず、その場で「ポーン」という音を作る。
 */

let audioCtx: AudioContext | null = null

/**
 * 音を鳴らす準備。ブラウザは「ユーザーが操作したとき」しか音の再生を許さないので、
 * スタートボタンを押したときに呼んでおく。
 */
export function unlockAudio(): void {
  try {
    audioCtx ??= new AudioContext()
    if (audioCtx.state === 'suspended') void audioCtx.resume()
  } catch {
    /* 音が使えない環境では何もしない */
  }
}

/**
 * 再読み込みした後は、スタートボタンを押さないまま時間になることがある。
 * そのときも音が鳴るよう、画面のどこかを最初に触ったときに音の準備をしておく。
 */
export function unlockAudioOnNextInteraction(): void {
  const unlock = () => {
    unlockAudio()
    window.removeEventListener('pointerdown', unlock)
    window.removeEventListener('keydown', unlock)
  }
  window.addEventListener('pointerdown', unlock)
  window.addEventListener('keydown', unlock)
}

export function playChime(): void {
  if (!audioCtx) unlockAudio() // 一度も操作していない場合、ブラウザによっては鳴らない
  if (!audioCtx) return
  const ctx = audioCtx
  // ド・ミ・ソ を2回。やわらかく減衰させる
  const notes = [523.25, 659.25, 783.99, 523.25, 659.25, 783.99]
  notes.forEach((freq, i) => {
    const start = ctx.currentTime + i * 0.22 + (i >= 3 ? 0.4 : 0)
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.type = 'sine'
    osc.frequency.value = freq
    gain.gain.setValueAtTime(0.0001, start)
    gain.gain.exponentialRampToValueAtTime(0.25, start + 0.02)
    gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.6)
    osc.connect(gain).connect(ctx.destination)
    osc.start(start)
    osc.stop(start + 0.65)
  })
}

export function notificationSupported(): boolean {
  return typeof window !== 'undefined' && 'Notification' in window
}

/** 通知の許可を求める（スタート時に一度だけ。拒否されたら二度と聞かない） */
export async function requestNotificationPermission(): Promise<NotificationPermission | 'unsupported'> {
  if (!notificationSupported()) return 'unsupported'
  if (Notification.permission !== 'default') return Notification.permission
  try {
    return await Notification.requestPermission()
  } catch {
    return Notification.permission
  }
}

export function showNotification(title: string, body: string): void {
  if (!notificationSupported() || Notification.permission !== 'granted') return
  try {
    const n = new Notification(title, {
      body,
      icon: '/favicon.svg',
      tag: 'ttif-timer',
    })
    n.onclick = () => {
      window.focus()
      n.close()
    }
  } catch {
    /* スマホの一部ブラウザは new Notification を使えない。画面内の表示で知らせる */
  }
}
