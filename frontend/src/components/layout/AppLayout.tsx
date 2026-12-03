/**
 * 全画面共通の枠（ナビゲーション＋本文エリア）。
 * - PC（幅900px以上）：左にサイドバー
 * - スマホ：上にヘッダー、下にタブバー
 * どちらも同じ NAV_ITEMS から作るので、画面を増やすときはここに1行足すだけ。
 */
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { ChartIcon, ChatIcon, CalendarIcon, HomeIcon, SettingsIcon, TimerIcon } from '../icons'
import { MiniTimer } from '../../features/timer/MiniTimer'
import { LLMStatusChip } from './LLMStatusChip'
import s from './AppLayout.module.css'

const NAV_ITEMS = [
  { to: '/', label: 'ホーム', icon: HomeIcon, end: true },
  { to: '/tutor', label: 'AI先生', icon: ChatIcon },
  { to: '/schedule', label: '計画', icon: CalendarIcon },
  { to: '/timer', label: 'タイマー', icon: TimerIcon },
  { to: '/records', label: '記録', icon: ChartIcon },
]

function Logo() {
  return (
    <NavLink to="/" className={s.logo} aria-label="TTIF ホーム">
      <span className={s.logoMark}>T</span>
      <span className={s.logoText}>TTIF</span>
    </NavLink>
  )
}

export function AppLayout() {
  const { pathname } = useLocation()
  // AI先生の画面はチャット欄を画面いっぱいに使うため、余白の扱いを変える
  const isFullHeight = pathname.startsWith('/tutor')

  return (
    <div className={s.shell}>
      {/* PC 用サイドバー */}
      <aside className={s.sidebar}>
        <Logo />
        <nav className={s.sideNav} aria-label="メインメニュー">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => `${s.sideLink} ${isActive ? s.active : ''}`}
            >
              <Icon size={20} />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className={s.sideFooter}>
          <MiniTimer />
          <LLMStatusChip />
          <NavLink to="/settings" className={({ isActive }) => `${s.sideLink} ${isActive ? s.active : ''}`}>
            <SettingsIcon size={20} />
            設定
          </NavLink>
        </div>
      </aside>

      {/* スマホ用ヘッダー */}
      <header className={s.mobileHeader}>
        <Logo />
        <div className={s.mobileHeaderRight}>
          <MiniTimer />
          <LLMStatusChip compact />
          <NavLink to="/settings" className={s.iconLink} aria-label="設定">
            <SettingsIcon size={20} />
          </NavLink>
        </div>
      </header>

      <main className={`${s.main} ${isFullHeight ? s.mainFull : ''}`}>
        <div className={s.content}>
          <Outlet />
        </div>
      </main>

      {/* スマホ用タブバー */}
      <nav className={s.tabBar} aria-label="メインメニュー">
        {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end} className={({ isActive }) => `${s.tab} ${isActive ? s.tabActive : ''}`}>
            <Icon size={22} />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  )
}
