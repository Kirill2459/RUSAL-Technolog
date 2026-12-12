interface RichTextProps {
  text: string
  onCite?: (index: number) => void
}

function renderInline(text: string, onCite?: (index: number) => void) {
  const parts = text.split(/(\*\*[^*]+\*\*|\[\d+\])/g)
  return parts.map((part, index) => {
    if (!part) return null
    const bold = part.match(/^\*\*([^*]+)\*\*$/)
    if (bold) return <strong key={index}>{bold[1]}</strong>
    const cite = part.match(/^\[(\d+)\]$/)
    if (cite) {
      return (
        <button
          key={index}
          type="button"
          className="cite"
          title={`Источник ${cite[1]}`}
          onClick={() => onCite?.(Number(cite[1]))}
        >
          {cite[1]}
        </button>
      )
    }
    return <span key={index}>{part}</span>
  })
}

export default function RichText({ text, onCite }: RichTextProps) {
  const lines = text.split(/\n+/).map((line) => line.trim()).filter(Boolean)
  const blocks: React.ReactNode[] = []
  let list: string[] = []

  const flushList = () => {
    if (!list.length) return
    blocks.push(
      <ul key={`ul-${blocks.length}`} className="rich-list">
        {list.map((item, index) => (
          <li key={index}>{renderInline(item, onCite)}</li>
        ))}
      </ul>,
    )
    list = []
  }

  lines.forEach((line, index) => {
    const bullet = line.match(/^[-•—]\s+(.*)$/)
    const numbered = line.match(/^\d+[.)]\s+(.*)$/)
    if (bullet) {
      list.push(bullet[1])
      return
    }
    if (numbered) {
      list.push(numbered[1])
      return
    }
    flushList()
    if (/^_{1,2}.+_{1,2}$/.test(line)) {
      blocks.push(
        <p key={index} className="rich-note">
          {line.replace(/_/g, '')}
        </p>,
      )
      return
    }
    blocks.push(<p key={index}>{renderInline(line, onCite)}</p>)
  })
  flushList()
  return <div className="rich-text">{blocks}</div>
}
