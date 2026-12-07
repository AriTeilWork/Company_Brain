import type { ReactNode } from 'react'
import { BrowserRouter, Link, Navigate, NavLink, Outlet, Route, Routes, useParams } from 'react-router-dom'

type PlaceholderPageProps = {
  title: string
  section: string
  message: ReactNode
}

function BrandMark() {
  return (
    <svg aria-hidden="true" className="brand-mark" viewBox="0 0 40 48">
      <path d="M22.8 2.5c1.7 8.5-2.7 10.4-5.5 15.1-2.1 3.5-2.2 6.6.1 9.1.1-4.1 2.2-6.1 5.2-8.6-.4 4.7 5.2 7.3 5.2 13.5 0 6.9-4.9 11.6-11.2 11.6C9.2 43.2 4 38.3 4 31.7c0-5.5 3.6-9.2 7.7-13.2-.3 4.6 1.1 6.5 2.4 7.5C12.7 16 21.3 12.9 22.8 2.5Z" />
    </svg>
  )
}

function NavIcon({ name }: { name: 'customers' | 'devices' | 'guides' }) {
  if (name === 'customers') {
    return (
      <svg aria-hidden="true" viewBox="0 0 24 24">
        <circle cx="9" cy="8" r="3.2" />
        <path d="M3.5 20v-1.6a5.5 5.5 0 0 1 11 0V20ZM16 5.2a3.1 3.1 0 0 1 0 5.8m1 3.1a5 5 0 0 1 3.5 4.8V20h-3" />
      </svg>
    )
  }

  if (name === 'devices') {
    return (
      <svg aria-hidden="true" viewBox="0 0 24 24">
        <rect x="4" y="3.5" width="16" height="13" rx="1.5" />
        <path d="M2.5 20.5h19l-1.2-2.7H3.7Z" />
      </svg>
    )
  }

  return (
    <svg aria-hidden="true" viewBox="0 0 24 24">
      <path d="M5 3.5h10l4 4V20a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V4.5a1 1 0 0 1 1-1Z" />
      <path d="M14.5 3.8v4h4M8 12h8m-8 4h8" />
    </svg>
  )
}

function AppLayout() {
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link className="brand" to="/devices" aria-label="Company Brain home">
          <BrandMark />
          <span className="brand-copy">
            <strong>Company Brain</strong>
            <span>Ember Island IT Services</span>
          </span>
        </Link>
        <nav className="primary-nav" aria-label="Primary navigation">
          <NavLink to="/devices" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
            <NavIcon name="devices" />
            <span>Devices</span>
          </NavLink>
          <NavLink to="/customers" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
            <NavIcon name="customers" />
            <span>Customers</span>
          </NavLink>
          <NavLink to="/guides" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
            <NavIcon name="guides" />
            <span>Support guides</span>
          </NavLink>
        </nav>
      </aside>
      <main className="main-content">
        <Outlet />
      </main>
    </div>
  )
}

function PlaceholderPage({ title, section, message }: PlaceholderPageProps) {
  return (
    <div className="page">
      <header className="page-header">
        <p className="eyebrow">Support workspace</p>
        <h1>{title}</h1>
      </header>
      <section className="placeholder-card" aria-labelledby="placeholder-title">
        <div className="section-heading">
          <span className="section-marker" aria-hidden="true" />
          <h2 id="placeholder-title">{section}</h2>
        </div>
        <p>{message}</p>
      </section>
    </div>
  )
}

function CustomerSearchPage() {
  return (
    <PlaceholderPage
      title="Customers"
      section="Customer search"
      message="Customer search will be available in a later feature."
    />
  )
}

function CustomerDetailPage() {
  const { customerId } = useParams()
  return (
    <PlaceholderPage
      title="Customers"
      section="Customer details"
      message={<>Details for <code>{customerId}</code> will be available in a later feature.</>}
    />
  )
}

function DeviceSearchPage() {
  return (
    <PlaceholderPage
      title="Devices"
      section="Device lookup"
      message="Device lookup will be available in a later feature."
    />
  )
}

function DeviceDetailPage() {
  const { deviceId } = useParams()
  return (
    <PlaceholderPage
      title="Devices"
      section="Device details"
      message={<>Details for <code>{deviceId}</code> will be available in a later feature.</>}
    />
  )
}

function GuideSearchPage() {
  return (
    <PlaceholderPage
      title="Support guides"
      section="Guide search"
      message="Support guide search will be available in a later feature."
    />
  )
}

function GuideDetailPage() {
  const { guideId } = useParams()
  return (
    <PlaceholderPage
      title="Support guides"
      section="Guide"
      message={<>Guide <code>{guideId}</code> will be available in a later feature.</>}
    />
  )
}

function NotFoundPage() {
  return (
    <PlaceholderPage
      title="Page not found"
      section="This page is unavailable"
      message="Check the address or choose a section from the navigation."
    />
  )
}

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Navigate to="/devices" replace />} />
        <Route path="customers" element={<CustomerSearchPage />} />
        <Route path="customers/:customerId" element={<CustomerDetailPage />} />
        <Route path="devices" element={<DeviceSearchPage />} />
        <Route path="devices/:deviceId" element={<DeviceDetailPage />} />
        <Route path="guides" element={<GuideSearchPage />} />
        <Route path="guides/:guideId" element={<GuideDetailPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  )
}
