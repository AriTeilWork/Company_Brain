import type { Element, ElementContent, Root } from 'hast'

export function guideHeadingId(anchor: string) {
  return `guide-section-${anchor}`
}

function headingText(node: ElementContent): string {
  if (node.type === 'text') return node.value
  return node.type === 'element' ? node.children.map(headingText).join('') : ''
}

// Match the anchors stored by the backend when it indexes guide headings.
export function addHeadingIds() {
  return (root: Root) => {
    const counts = new Map<string, number>()
    const used = new Set<string>()
    const collisions: Array<{ heading: Element; slug: string }> = []

    function visit(node: Root | Root['children'][number]) {
      if (node.type !== 'root' && node.type !== 'element') return
      if (node.type === 'element' && /^h[1-6]$/.test(node.tagName)) {
        const slug = headingText(node).toLowerCase()
          .replace(/[^\p{L}\p{Nd}-]+/gu, ' ').trim().replace(/- /g, '-').replaceAll(' ', '-').replace(/^-+|-+$/g, '')
        if (!slug) return
        const count = (counts.get(slug) ?? 0) + 1
        counts.set(slug, count)
        const anchor = count === 1 ? slug : `${slug}-${count}`
        if (used.has(anchor)) {
          collisions.push({ heading: node, slug })
        } else {
          used.add(anchor)
          node.properties.id = guideHeadingId(anchor)
        }
        return
      }
      node.children.forEach(visit)
    }

    visit(root)
    for (const { heading, slug } of collisions) {
      let count = counts.get(slug) ?? 1
      let anchor: string
      do {
        count += 1
        anchor = `${slug}-${count}`
      } while (used.has(anchor))
      counts.set(slug, count)
      used.add(anchor)
      heading.properties.id = guideHeadingId(anchor)
    }
  }
}
