/**
 * 画面の対応表（ルーティング）。URL ごとにどの画面を表示するかを決める。
 */
import { lazy, Suspense } from 'react'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/layout/AppLayout'
import { Loading } from './components/ui'
import { TimerProvider } from './features/timer/TimerContext'
import { HomePage } from './pages/HomePage'
import { NotFoundPage } from './pages/NotFoundPage'
import { SchedulePage } from './pages/SchedulePage'
import { SettingsPage } from './pages/SettingsPage'
import { TimerPage } from './pages/TimerPage'

// AI先生の画面は数式表示（KaTeX）などで大きいので、開いたときに初めて読み込む（コード分割）
const TutorPage = lazy(() => import('./pages/TutorPage').then((m) => ({ default: m.TutorPage })))
// 記録画面もグラフのライブラリ（Recharts）が大きいので同じようにする
const RecordsPage = lazy(() => import('./pages/RecordsPage').then((m) => ({ default: m.RecordsPage })))

export function App() {
  return (
    <BrowserRouter>
      {/* タイマーはどの画面にいても動き続けるよう、全体を包む */}
      <TimerProvider>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<HomePage />} />
            <Route
              path="tutor"
              element={
                <Suspense fallback={<Loading />}>
                  <TutorPage />
                </Suspense>
              }
            />
            <Route path="schedule" element={<SchedulePage />} />
            <Route path="timer" element={<TimerPage />} />
            <Route
              path="records"
              element={
                <Suspense fallback={<Loading />}>
                  <RecordsPage />
                </Suspense>
              }
            />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Routes>
      </TimerProvider>
    </BrowserRouter>
  )
}
