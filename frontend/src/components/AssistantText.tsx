import { Fragment } from 'react'

/** Limited safe formatting for assistant text. React escapes all text;
 * no HTML injection, links, remote resources or executable Markdown. */
function inline(text: string) {
  const parts = text.split(/(\*\*[^*\n]+\*\*|\*[^*\n]+\*|`[^`\n]+`)/g)
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4)
      return <strong key={i}>{part.slice(2, -2)}</strong>
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2)
      return <em key={i}>{part.slice(1, -1)}</em>
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2)
      return <code key={i}>{part.slice(1, -1)}</code>
    return <Fragment key={i}>{part}</Fragment>
  })
}

export default function AssistantText({ text }: { text: string }) {
  const lines = text.split(/\r?\n/)
  const blocks = []
  for (let i = 0; i < lines.length;) {
    const line = lines[i]
    if (/^\s*[-*]\s+/.test(line)) {
      const start = i
      const items = []
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        items.push(<li key={i}>{inline(lines[i].replace(/^\s*[-*]\s+/, ''))}</li>)
        i++
      }
      blocks.push(<ul key={start}>{items}</ul>)
      continue
    }
    if (/^\s*#{1,6}\s+/.test(line)) {
      blocks.push(<div key={i} className="answer-heading">{inline(line.replace(/^\s*#{1,6}\s+/, ''))}</div>)
    } else {
      blocks.push(<div key={i}>{line ? inline(line) : <br />}</div>)
    }
    i++
  }
  return <div className="assistant-text">{blocks}</div>
}
