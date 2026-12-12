import type { Source } from '../lib/types'
import { documentUrl } from '../lib/api'

interface Props {
  sources: Source[]
  activeOrd: number | null
  onSelect: (ord: number) => void
  onOpenPdf: (docId: string, page: number, title: string) => void
}

export default function SourcesPanel({ sources, activeOrd, onSelect, onOpenPdf }: Props) {
  return (
    <aside className="sources-panel">
      <div className="sources-head">
        <h3>Источники ответа</h3>
        <span className="muted" style={{ fontSize: 12.5 }}>
          {sources.length ? `${sources.length} фрагм.` : 'нет'}
        </span>
      </div>
      {sources.length === 0 ? (
        <div className="panel-empty">
          Здесь появятся документ, страница и дословная цитата для каждого утверждения. Нажмите на номер
          ссылки в ответе, чтобы подсветить источник.
        </div>
      ) : (
        <div className="sources-list">
          {sources.map((source) => (
            <article
              key={`${source.doc_id}-${source.page}-${source.ord}`}
              className={`source-card${activeOrd === source.ord ? ' active' : ''}`}
              onClick={() => onSelect(source.ord)}
            >
              <div className="top">
                <span className="num">{source.ord}</span>
                <div>
                  <div className="doc">{source.doc_title}</div>
                  <div className="page">
                    Страница {source.page} · {source.kind === 'table' ? 'таблица' : 'текст'}
                  </div>
                </div>
              </div>
              <blockquote>{source.quote}</blockquote>
              <div className="actions">
                {source.verified ? (
                  <span className="verified">цитата проверена на странице</span>
                ) : (
                  <span className="unverified">требует проверки</span>
                )}
                <span className="spacer" />
                <button onClick={() => onOpenPdf(source.doc_id, source.page, source.doc_title)}>
                  Открыть PDF
                </button>
                <a
                  className="muted"
                  style={{ fontSize: 12.5 }}
                  href={documentUrl(source.doc_id, source.page)}
                  target="_blank"
                  rel="noreferrer"
                  onClick={(event) => event.stopPropagation()}
                >
                  в новой вкладке
                </a>
              </div>
            </article>
          ))}
        </div>
      )}
    </aside>
  )
}
