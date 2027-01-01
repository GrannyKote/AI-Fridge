import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { EntryPage } from './pages/EntryPage.jsx'
import { RecoverAccount } from './components/AccountRecovery.jsx'
import { AuthProvider } from './auth/AuthProvider.jsx'
import { useAuth } from './auth/useAuth.js'
import { RequireAdmin, RequireGuest, RequireUser } from './auth/RouteGuards.jsx'
import { ThemeProvider } from './theme/ThemeProvider.jsx'
import LoginPage from './pages/LoginPage.jsx'
import PantryPage from './pages/PantryPage.jsx'
import RegisterPage from './pages/RegisterPage.jsx'
import TodayPage from './pages/TodayPage.jsx'

const AdminAuditPage = lazy(() => import('./pages/AdminAuditPage.jsx'))
const AdminOverviewPage = lazy(() => import('./pages/AdminOverviewPage.jsx'))
const AdminHealthPage = lazy(() => import('./pages/AdminHealthPage.jsx'))
const AdminProductsPage = lazy(() => import('./pages/AdminProductsPage.jsx'))
const AdminDishesPage = lazy(() => import('./pages/AdminDishesPage.jsx'))
const AdminReceiptsPage = lazy(() => import('./pages/AdminReceiptsPage.jsx'))
const AdminAnalyticsPage = lazy(() => import('./pages/AdminAnalyticsPage.jsx'))
const AdminFeedbackPage = lazy(() => import('./pages/AdminFeedbackPage.jsx'))
const AdminNewsPage = lazy(() => import('./pages/AdminNewsPage.jsx'))
const AdminPilotPage = lazy(() => import('./pages/AdminPilotPage.jsx'))
const AdminUsersPage = lazy(() => import('./pages/AdminUsersPage.jsx'))
const ForecastPage = lazy(() => import('./pages/ForecastPage.jsx'))
const MealMenuPage = lazy(() => import('./pages/MealMenuPage.jsx'))
const SettingsPage = lazy(() => import('./pages/SettingsPage.jsx'))
const PilotDocumentsPage = lazy(() => import('./pages/PilotDocumentsPage.jsx'))
const ShoppingPage = lazy(() => import('./pages/ShoppingPage.jsx'))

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
            <Route path="/privacy" element={<PilotDocumentsPage />} />
            <Route path="/start" element={<RequireGuest><EntryPage /></RequireGuest>} />
            <Route path="/recover" element={<RequireGuest><RecoverAccount /></RequireGuest>} />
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
            <Route path="/admin/overview" element={<RequireAdmin><AdminOverviewPage /></RequireAdmin>} />
            <Route path="/admin/analytics" element={<RequireAdmin><AdminAnalyticsPage /></RequireAdmin>} />
            <Route path="/admin/health" element={<RequireAdmin><AdminHealthPage /></RequireAdmin>} />
            <Route path="/admin/products" element={<RequireAdmin><AdminProductsPage /></RequireAdmin>} />
            <Route path="/admin/dishes" element={<RequireAdmin><AdminDishesPage /></RequireAdmin>} />
            <Route path="/admin/receipts" element={<RequireAdmin><AdminReceiptsPage /></RequireAdmin>} />
            <Route path="/admin/audit" element={<RequireAdmin><AdminAuditPage /></RequireAdmin>} />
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
