import { useEffect, useRef, useState } from 'react'
import type { DialogDetail, Message as Msg } from '../lib/types'
import Message from './Message'

interface Props {
  dialog: DialogDetail | null
  user: string
  busy: boolean
  stage: string
  draft: string
  elapsed: number
  onSend: (text: string) => void
  onCite: (ord: number) => void
  onOpenPdf: (docId: string, page: number, title: string) => void
  onFeedback: (messageId: string, verdict: 'suitable' | 'unsuitable', comment: string) => Promise<void>
  onRetry: (messageId: string) => void
}

const EXAMPLES = [
  'Нужна алюминиевая катанка 12 мм для кабельной продукции: какие марки и свойства?',
  'Подбери литейный сплав для корпусной детали с прочностью не менее 200 МПа',
  'Какие требования к алюминиевой фольге для упаковки по ГОСТ 745?',
]

export default function Chat({
  dialog,
  user,
  busy,
  stage,
  draft,
  elapsed,
  onSend,
  onCite,
  onOpenPdf,
  onFeedback,
  onRetry,
}: Props) {
  const [text, setText] = useState('')
  const bottomRef = useRef<HTMLDivElement | null>(null)
  const messages = dialog?.messages ?? []
  // Пока идёт обработка, живой черновик показывает отдельный блок;
  // сохранённый placeholder со статусом running не дублируем.
  const visibleMessages = busy
    ? messages.filter((message) => !(message.role === 'assistant' && message.status === 'running'))
    : messages

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages.length, draft, busy])

  const submit = () => {
    const value = text.trim()
    if (!value || busy) return
    onSend(value)
    setText('')
  }

  const streamingMessage: Msg | null = busy
    ? {
        id: 'tmp-assistant',
        role: 'assistant',
        content: '',
        status: 'running',
        created_at: new Date().toISOString(),
        sources: [],
      }
    : null

  return (
    <div className="chat">
      <div className="messages">
        {messages.length === 0 && !busy && (
          <div className="empty">
            <h3>Ассистент технолога-литейщика</h3>
            <p>
              Опишите задачу своими словами: вид продукции, марку сплава (если известна), требования по
              прочности, свариваемости и коррозионной стойкости, способ литья и размеры. Ассистент подберёт
              вариант по корпусу документов РУСАЛа и приведёт проверяемые цитаты со страницами.
            </p>
            <ul>
              <li>Работает только с выданным корпусом: 9 ГОСТов и 5 документов РУСАЛа.</li>
              <li>Каждое число подтверждается дословной цитатой и номером страницы PDF.</li>
              <li>Уточняйте требования в том же диалоге — контекст сохраняется.</li>
            </ul>
            <div className="examples">
              {EXAMPLES.map((example) => (
                <button key={example} onClick={() => setText(example)}>
                  {example}
                </button>
              ))}
            </div>
          </div>
        )}

        {visibleMessages.map((message) => (
          <Message
            key={message.id}
            message={message}
            user={user}
            busy={busy}
            onCite={onCite}
            onOpenPdf={onOpenPdf}
            onFeedback={onFeedback}
            onRetry={onRetry}
          />
        ))}

        {streamingMessage && (
          <div className="msg assistant">
            <div className="msg-head">
              <span className="avatar" aria-hidden>
                AT
              </span>
              <strong style={{ color: '#22344a' }}>Ассистент технолога</strong>
              <span className="pill">⏱ {(elapsed / 1000).toFixed(1)} с</span>
            </div>
            <div className="bubble">
              <div className="processing">
                <div className="bar" />
                <div className="muted" style={{ fontSize: 13.5 }}>
                  {stage || 'Обработка запроса'}
                </div>
              </div>
              {draft && <div className="draft" style={{ marginTop: 12 }}>{draft}</div>}
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <div className="composer">
        <textarea
          value={text}
          placeholder="Опишите требования к продукции…"
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
              event.preventDefault()
              submit()
            }
          }}
          disabled={busy}
        />
        <div className="composer-row">
          <span className="composer-hint">
            Ctrl+Enter — отправить. Ответ должен быть получен не позднее 60 секунд.
          </span>
          <button className="btn-primary" onClick={submit} disabled={busy || !text.trim()}>
            {busy ? 'Формирую ответ…' : 'Отправить запрос'}
          </button>
        </div>
      </div>
    </div>
  )
}
