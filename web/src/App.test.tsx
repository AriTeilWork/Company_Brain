import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, test } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { AppRoutes } from './App.tsx'

afterEach(cleanup)

function renderRoutes(path = '/devices') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  )
}

describe('web application shell and routes', () => {
  test('navigation changes pages and marks the active section', () => {
    renderRoutes()

    expect(screen.getByRole('heading', { level: 1, name: 'Devices' })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Devices' }).getAttribute('aria-current')).toBe('page')

    fireEvent.click(screen.getByRole('link', { name: 'Customers' }))
    expect(screen.getByRole('heading', { level: 1, name: 'Customers' })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Customers' }).getAttribute('aria-current')).toBe('page')

    fireEvent.click(screen.getByRole('link', { name: 'Support guides' }))
    expect(screen.getByRole('heading', { level: 1, name: 'Support guides' })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Support guides' }).getAttribute('aria-current')).toBe('page')
  })

  test.each([
    ['/customers/CUST-002', 'Customers', 'Customer details', 'CUST-002'],
    ['/devices/LT-1042', 'Devices', 'Device details', 'LT-1042'],
    ['/guides/GUIDE-101', 'Support guides', 'Guide', 'GUIDE-101'],
  ])('direct route %s renders its placeholder and identifier', (path, title, section, identifier) => {
    renderRoutes(path)

    expect(screen.getByRole('heading', { level: 1, name: title })).toBeTruthy()
    expect(screen.getByRole('heading', { level: 2, name: section })).toBeTruthy()
    expect(screen.getByRole('link', { name: title }).getAttribute('aria-current')).toBe('page')
    expect(screen.getByText(identifier)).toBeTruthy()
  })

  test('unknown routes show a not-found page and keep primary navigation available', () => {
    renderRoutes('/not-a-section')

    expect(screen.getByRole('heading', { level: 1, name: 'Page not found' })).toBeTruthy()
    expect(screen.getByText('Check the address or choose a section from the navigation.')).toBeTruthy()
    expect(screen.getByRole('navigation', { name: 'Primary navigation' })).toBeTruthy()
  })

  test('the application root redirects to the device lookup placeholder', () => {
    renderRoutes('/')

    expect(screen.getByRole('heading', { level: 1, name: 'Devices' })).toBeTruthy()
  })
})
