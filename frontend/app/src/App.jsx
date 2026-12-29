import { lazy, Suspense } from 'react'
import { ReadyMeals } from './components/ReadyMeals.jsx'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { EntryPage } from './pages/EntryPage.jsx'
import { AuthProvider } from './auth/AuthProvider.jsx'
import { useAuth } from './auth/useAuth.js'
import { guestDestination } from './auth/registration.js'
import { ThemeProvider } from './theme/ThemeProvider.jsx'
import LoginPage from './pages/LoginPage.jsx'
import PantryPage from './pages/PantryPage.jsx'
import RegisterPage from './pages/RegisterPage.jsx'
import TodayPage from './pages/TodayPage.jsx'

const AdminFeedbackPage = lazy(() => import('./pages/AdminFeedbackPage.jsx'))
const AdminNewsPage = lazy(() => import('./pages/AdminNewsPage.jsx'))
const AdminPilotPage = lazy(() => import('./pages/AdminPilotPage.jsx'))
const AdminUsersPage = lazy(() => import('./pages/AdminUsersPage.jsx'))
const ForecastPage = lazy(() => import('./pages/ForecastPage.jsx'))
const MealMenuPage = lazy(() => import('./pages/MealMenuPage.jsx'))
const SettingsPage = lazy(() => import('./pages/SettingsPage.jsx'))
const ShoppingPage = lazy(() => import('./pages/ShoppingPage.jsx'))

function RequireUser({ children }) {
  const { user, isAuthenticated, isAdmin } = useAuth()

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  if (isAdmin) {
    return <Navigate to="/admin/news" replace />
  }

  return <ReadyMeals groupId={user.groups?.[0]?.id} key={user.id + ':' + user.groups?.[0]?.id}>{children}</ReadyMeals>
}

function RequireAdmin({ children }) {
  const { isAuthenticated, isAdmin } = useAuth()

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  if (!isAdmin) {
    return <Navigate to="/" replace />
  }

  return children
}

function RequireGuest({ children }) {
  const { isAuthenticated, user, inviteCode } = useAuth()
  const location = useLocation()
  if (!isAuthenticated) return children
  return <Navigate to={guestDestination(user, inviteCode, location)} replace />
}

function Home() {
  const { isAuthenticated, inviteCode } = useAuth()
  if (isAuthenticated) return <RequireUser><TodayPage /></RequireUser>
  if (inviteCode) return <Navigate to="/login" replace />
  return <EntryPage />
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <Suspense fallback={<p className="content" role="status">Открываем раздел…</p>}>
          <Routes>
            <Route path="/start" element={<RequireGuest><EntryPage /></RequireGuest>} />
            <Route path="/" element={<Home />} />
            <Route path="/menu" element={<RequireUser><MealMenuPage /></RequireUser>} />
            <Route path="/analytics" element={<Navigate to="/forecast" replace />} />
            <Route
              path="/pantry"
              element={
                <RequireUser>
                  <PantryPage />
                </RequireUser>
              }
            />
            <Route
              path="/forecast"
              element={
                <RequireUser>
                  <ForecastPage />
                </RequireUser>
              }
            />
            <Route
              path="/shopping"
              element={
                <RequireUser>
                  <ShoppingPage />
                </RequireUser>
              }
            />
            <Route
              path="/settings"
              element={
                <RequireUser>
                  <SettingsPage />
                </RequireUser>
              }
            />
            <Route
              path="/admin/news"
              element={
                <RequireAdmin>
                  <AdminNewsPage />
                </RequireAdmin>
              }
            />
            <Route
              path="/admin/feedback"
              element={
                <RequireAdmin>
                  <AdminFeedbackPage />
                </RequireAdmin>
              }
            />
            <Route path="/admin/pilot" element={<RequireAdmin><AdminPilotPage /></RequireAdmin>} />
            <Route
              path="/admin/users"
              element={
                <RequireAdmin>
                  <AdminUsersPage />
                </RequireAdmin>
              }
            />
            <Route
              path="/login"
              element={
                <RequireGuest>
                  <LoginPage />
                </RequireGuest>
              }
            />
            <Route
              path="/register"
              element={
                <RequireGuest>
                  <RegisterPage />
                </RequireGuest>
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  )
}
