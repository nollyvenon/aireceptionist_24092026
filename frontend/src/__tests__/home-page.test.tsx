import { render, screen } from '@testing-library/react'
import Home from '@/app/page'

// next/link defers prefetch visibility to an idle callback that updates state outside React's act scope in jsdom.
jest.mock('next/link', () => {
  const { createElement } = require('react')
  return {
    __esModule: true,
    default: ({ href, children, ...rest }: { href: string; children?: unknown }) =>
      createElement('a', { href, ...rest }, children),
  }
})

describe('Home page', () => {
  const originalEnv = process.env

  beforeEach(() => {
    process.env = { ...originalEnv }
    delete process.env.NEXT_PUBLIC_FEATURE_LEGAL_PAGES
  })

  afterEach(() => {
    process.env = originalEnv
  })

  it('hides the privacy and terms links while the legal pages flag is off', () => {
    render(<Home />)

    expect(screen.queryByRole('link', { name: 'Privacy' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Terms' })).not.toBeInTheDocument()
  })

  it('links to the privacy and terms pages once the legal pages flag is enabled', () => {
    process.env.NEXT_PUBLIC_FEATURE_LEGAL_PAGES = 'true'

    render(<Home />)

    expect(screen.getByRole('link', { name: 'Privacy' })).toHaveAttribute('href', '/privacy')
    expect(screen.getByRole('link', { name: 'Terms' })).toHaveAttribute('href', '/terms')
  })

  it('links the call-to-action buttons to registration and sign-in', () => {
    render(<Home />)

    expect(screen.getByRole('link', { name: /Start Free Trial/ })).toHaveAttribute('href', '/auth/register')
    expect(screen.getByRole('link', { name: /Sign In/ })).toHaveAttribute('href', '/auth/login')
  })
})
