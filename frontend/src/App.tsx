/**
 * 画面の対応表（ルーティング）。URL ごとにどの画面を表示するかを決める。
 */
import { lazy, Suspense } from 'react'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/layout/AppLayout'
import { Loading } from './components/ui'
import { HomePage } from './pages/HomePage'
import { NotFoundPage } from './pages/NotFoundPage'
import { RecordsPage } from './pages/RecordsPage'
import { SchedulePage } from './pages/SchedulePage'
import { SettingsPage } from './pages/SettingsPage'
import { TimerPage } from './pages/TimerPage'

// AI先生の画面は数式表示（KaTeX）などで大きいので、開いたときに初めて読み込む（コード分割）
const TutorPage = lazy(() => import('./pages/TutorPage').then((m) => ({ default: m.TutorPage })))

export function App() {
  return (
    <BrowserRouter>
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
          <Route path="records" element={<RecordsPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
