import type { Components } from 'react-markdown'
import ReactMarkdown from 'react-markdown'
import type { ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { addHeadingIds } from './guideHeadings.ts'

const guideApiPath = /^\/api\/v1\/guides\/([^/?#]+)(?:\?[^#]*)?(#.*)?$/

function transformGuideUrl(value: string): string {
  try {
    const url = new URL(value, window.location.origin)
    if (url.origin === window.location.origin) {
      const match = guideApiPath.exec(`${url.pathname}${url.search}${url.hash}`)
      if (match) {
        const version = url.searchParams.get('version')
        const query = version ? '?' + new URLSearchParams({ version }).toString() : ''
        return `/guides/${encodeURIComponent(decodeURIComponent(match[1]))}${query}${url.hash}`
      }
    }

    if (url.protocol === 'https:' || url.protocol === 'http:' || url.protocol === 'mailto:') return value
    if (value.startsWith('#')) return value
  } catch {
    return ''
  }
  return ''
}

function GuideFragment({ hash, children }: { hash: string; children: ReactNode }) {
  const { pathname, search } = useLocation()
  return <Link to={{ pathname, search, hash }}>{children}</Link>
}

const components: Components = {
  a({ children, href }) {
    if (!href) return <span>{children}</span>
    if (href.startsWith('/guides/')) return <Link to={href}>{children}</Link>
    if (href.startsWith('#')) return <GuideFragment hash={href}>{children}</GuideFragment>
    if (href.startsWith('mailto:')) return <a href={href}>{children}</a>

    return (
      <a href={href} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    )
  },
  img: () => null,
}

export function GuideMarkdown({ content }: { content: string }) {
  return (
    <div className="guide-markdown">
      <ReactMarkdown components={components} rehypePlugins={[addHeadingIds]} urlTransform={transformGuideUrl}>
        {content}
      </ReactMarkdown>
    </div>
  )
}
