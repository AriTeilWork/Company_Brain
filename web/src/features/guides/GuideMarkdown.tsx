import type { Components } from 'react-markdown'
import ReactMarkdown from 'react-markdown'
import { Link } from 'react-router-dom'

const guideApiPath = /^\/api\/v1\/guides\/([^/?#]+)(?:\?[^#]*)?(#.*)?$/

function transformGuideUrl(value: string): string {
  try {
    const url = new URL(value, window.location.origin)
    if (url.origin === window.location.origin) {
      const match = guideApiPath.exec(`${url.pathname}${url.search}${url.hash}`)
      if (match) {
        return `/guides/${encodeURIComponent(decodeURIComponent(match[1]))}${url.hash}`
      }
    }

    if (url.protocol === 'https:' || url.protocol === 'http:' || url.protocol === 'mailto:') return value
    if (value.startsWith('#')) return value
  } catch {
    return ''
  }
  return ''
}

const components: Components = {
  a({ children, href }) {
    if (!href) return <span>{children}</span>
    if (href.startsWith('/guides/')) return <Link to={href}>{children}</Link>
    if (href.startsWith('#') || href.startsWith('mailto:')) return <a href={href}>{children}</a>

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
      <ReactMarkdown components={components} urlTransform={transformGuideUrl}>
        {content}
      </ReactMarkdown>
    </div>
  )
}
