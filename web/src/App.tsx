import type { ReactNode } from 'react'
import { BrowserRouter, Link, Navigate, NavLink, Outlet, Route, Routes } from 'react-router-dom'
import companyBrainLogo from './assets/company-brain.svg?no-inline'
import { AskPage } from './features/ask/AskPage.tsx'
import { TicketCitationPage } from './features/tickets/TicketCitationPage.tsx'
import { GuideDetailPage } from './features/guides/GuideDetailPage.tsx'
import { GuideSearchPage } from './features/guides/GuideSearchPage.tsx'
import { CustomerDetailPage } from './features/customers/CustomerDetailPage.tsx'
import { CustomerSearchPage } from './features/customers/CustomerSearchPage.tsx'
import { DeviceLookupPage } from './features/devices/DeviceLookupPage.tsx'

type PlaceholderPageProps = {
  title: string
  section: string
  message: ReactNode
}

function NavIcon({ name }: { name: 'customers' | 'devices' | 'guides' | 'ask' }) {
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

  if (name === 'ask') {
    return (
      <svg aria-hidden="true" viewBox="0 0 24 24">
        <path d="M5 4h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-8l-5 4v-4H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z" />
        <path d="M8 10.5h8" />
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
          <img className="brand-mark" src={companyBrainLogo} alt="" />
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
          <NavLink to="/ask" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
            <NavIcon name="ask" />
            <span>Ask</span>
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
        <Route path="devices" element={<DeviceLookupPage />} />
        <Route path="devices/:deviceId" element={<DeviceLookupPage />} />
        <Route path="guides" element={<GuideSearchPage />} />
        <Route path="guides/:guideId" element={<GuideDetailPage />} />
        <Route path="ask" element={<AskPage />} />
        <Route path="tickets/:ticketId" element={<TicketCitationPage />} />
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
