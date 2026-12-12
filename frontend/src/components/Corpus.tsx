import type { CorpusDoc } from '../lib/types'

interface Props {
  documents: CorpusDoc[]
  onOpenPdf: (docId: string, page: number, title: string) => void
}

const KIND_LABEL: Record<string, string> = {
  standard: 'Стандарт',
  catalog: 'Каталог РУСАЛа',
  specification: 'Спецификация',
}

export default function Corpus({ documents, onOpenPdf }: Props) {
  return (
    <div className="page-scroll">
      <div className="card">
        <div className="card-head">
          <div>
            <h3>Корпус документов</h3>
            <p>
              14 PDF, выданных организаторами. Приложение использует только эти документы; другие источники
              и знания модели как источник технических сведений не применяются.
            </p>
          </div>
        </div>
        <div className="docs-grid">
          {documents.map((document) => (
            <article key={document.doc_id} className="doc-card">
              <h4>{document.title}</h4>
              <p>{document.note}</p>
              <div className="row">
                <span>
                  {KIND_LABEL[document.kind] ?? document.kind}
                  {document.pages ? ` · ${document.pages} стр.` : ''}
                </span>
                <button onClick={() => onOpenPdf(document.doc_id, 1, document.title)}>Открыть PDF</button>
              </div>
            </article>
          ))}
        </div>
      </div>
    </div>
  )
}
