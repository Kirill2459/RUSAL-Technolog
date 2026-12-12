import { useMemo, useState } from 'react'
import type { Message as Msg } from '../lib/types'
import RichText from './RichText'

interface Props {
  message: Msg
  user: string
  busy: boolean
  onCite: (ord: number) => void
  onOpenPdf: (docId: string, page: number, title: string) => void
  onFeedback: (messageId: string, verdict: 'suitable' | 'unsuitable', comment: string) => Promise<void>
  onRetry: (messageId: string) => void
}

function splitSections(content: string) {
  const markers = ['**Ответ**', '**Источники**', '**Чего в корпусе нет**']
  const positions = markers.map((marker) => ({ marker, index: content.indexOf(marker) }))
  const present = positions.filter((item) => item.index >= 0).sort((a, b) => a.index - b.index)
  const result: Record<string, string> = { answer: '', sources: '', gaps: '' }
  if (!present.length) {
    result.answer = content
    return result
  }
  present.forEach((item, position) => {
    const start = item.index + item.marker.length
    const end = position + 1 < present.length ? present[position + 1].index : content.length
    const key = item.marker.includes('Ответ') ? 'answer' : item.marker.includes('Источники') ? 'sources' : 'gaps'
    result[key] = content.slice(start, end).trim()
  })
  if (present[0].index > 0) {
    result.answer = (content.slice(0, present[0].index).trim() + ' ' + result.answer).trim()
  }
  return result
}

export default function Message({ message, user, busy, onCite, onOpenPdf, onFeedback, onRetry }: Props) {
  const [feedbackOpen, setFeedbackOpen] = useState(false)
  const [verdict, setVerdict] = useState<'suitable' | 'unsuitable'>('suitable')
  const [comment, setComment] = useState('')
  const [saving, setSaving] = useState(false)
  const [copied, setCopied] = useState(false)

  const sections = useMemo(() => splitSections(message.content || ''), [message.content])

  if (message.role === 'user') {
    return (
      <div className="msg user">
        <div className="bubble">{message.content}</div>
        <div className="msg-head" style={{ justifyContent: 'flex-end' }}>
          <span>{user}</span>
          <span className="avatar" aria-hidden>
            {user.slice(0, 1)}
          </span>
        </div>
      </div>
    )
  }

  const duration = message.duration_ms ? (message.duration_ms / 1000).toFixed(1) : null
  const withinBudget = message.duration_ms ? message.duration_ms <= 60000 : false

  const submitFeedback = async (value: 'suitable' | 'unsuitable') => {
    if (!message.id || message.id.startsWith('tmp')) return
    setSaving(true)
    try {
      await onFeedback(message.id, value, comment.trim())
      setVerdict(value)
      setFeedbackOpen(false)
    } finally {
      setSaving(false)
    }
  }

  const copyAll = async () => {
    try {
      await navigator.clipboard.writeText(message.content)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      /* clipboard может быть запрещён */
    }
  }

  return (
    <div className="msg assistant">
      <div className="msg-head">
        <span className="avatar" aria-hidden>
          AT
        </span>
        <strong style={{ color: '#22344a' }}>Ассистент технолога</strong>
        {message.status === 'running' && <span className="pill">Обработка…</span>}
        {duration && (
          <span className={withinBudget ? 'pill ok' : 'pill warn'}>⏱ {duration} с</span>
        )}
        {message.sources.length > 0 && (
          <span className="pill">{message.sources.length} источн.</span>
        )}
      </div>

      {message.status === 'error' ? (
        <div className="error-card">
          <strong>Не удалось получить ответ</strong>
          <div>{message.error || 'Неизвестная ошибка обработки.'}</div>
          <div className="muted" style={{ fontSize: 13 }}>
            Запрос сохранён в журнале. Устраните причину и повторите обработку — история не потеряется.
          </div>
          <div>
            <button className="btn-primary" disabled={busy} onClick={() => onRetry(message.id)}>
              Повторить обработку
            </button>
          </div>
        </div>
      ) : (
        <div className="bubble">
          {message.status === 'running' && !message.content && (
            <div className="processing">
              <div className="bar" />
              <div className="muted" style={{ fontSize: 13.5 }}>
                Формирую ответ по найденным документам корпуса…
              </div>
            </div>
          )}

          {sections.answer && (
            <div className="section">
              <h4>Ответ</h4>
              <RichText text={sections.answer} onCite={onCite} />
            </div>
          )}

          {message.sources.length > 0 && (
            <div className="section">
              <h4>Источники</h4>
              <div className="sources-inline">
                {message.sources.map((source) => (
                  <div
                    key={`${source.doc_id}-${source.page}-${source.ord}`}
                    className="source-line"
                    role="button"
                    tabIndex={0}
                    onClick={() => onOpenPdf(source.doc_id, source.page, source.doc_title)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') onOpenPdf(source.doc_id, source.page, source.doc_title)
                    }}
                  >
                    <span className="num">{source.ord}</span>
                    <span>
                      <strong>
                        {source.doc_title}, стр. {source.page}
                      </strong>
                      <span className="quote">{source.quote}</span>
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {sections.gaps && (
            <div className="section gaps">
              <h4>Чего в корпусе нет</h4>
              <RichText text={sections.gaps} onCite={onCite} />
            </div>
          )}
        </div>
      )}

      <div className="msg-actions">
        {message.id && !message.id.startsWith('tmp') && message.status === 'done' && (
          <>
            <button
              className={message.feedback?.verdict === 'suitable' ? 'verdict ok' : ''}
              onClick={() => submitFeedback('suitable')}
              disabled={saving}
            >
              👍 Подходит
            </button>
            <button
              className={message.feedback?.verdict === 'unsuitable' ? 'verdict no' : ''}
              onClick={() => submitFeedback('unsuitable')}
              disabled={saving}
            >
              👎 Не подходит
            </button>
            <button onClick={() => setFeedbackOpen((value) => !value)}>
              {message.feedback?.comment ? 'Изменить комментарий' : 'Комментарий эксперта'}
            </button>
            <button onClick={copyAll}>{copied ? 'Скопировано' : 'Копировать ответ'}</button>
          </>
        )}
        {message.feedback && (
          <span className={message.feedback.verdict === 'suitable' ? 'verified' : 'unverified'}>
            Оценка: {message.feedback.verdict === 'suitable' ? 'подходит' : 'не подходит'}
            {message.feedback.comment ? ` — «${message.feedback.comment}»` : ''}
          </span>
        )}
      </div>

      {feedbackOpen && (
        <div className="feedback-box">
          <textarea
            value={comment}
            placeholder="Комментарий для журнала: что подтвердилось, что требует уточнения у технолога…"
            onChange={(event) => setComment(event.target.value)}
          />
          <div className="row">
            <span>Оценка сохранится в карточке запроса</span>
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn-ghost" onClick={() => setFeedbackOpen(false)}>
                Отмена
              </button>
              <button className="btn-primary" disabled={saving} onClick={() => submitFeedback(verdict)}>
                Сохранить комментарий
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
