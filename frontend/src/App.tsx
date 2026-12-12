import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Chat from './components/Chat'
import Corpus from './components/Corpus'
import Journal from './components/Journal'
import SourcesPanel from './components/SourcesPanel'
import {
  createDialog,
  deleteDialog,
  documentUrl,
  getDialog,
  health as fetchHealth,
  listDialogs,
  listDocuments,
  retryMessage,
  saveFeedback,
  sendMessage,
} from './lib/api'
import type { CorpusDoc, Dialog, DialogDetail, Health, Message, Source } from './lib/types'

type View = 'chat' | 'journal' | 'corpus'

const USERS = ['Технолог', 'Инженер ОТК']

function nowTime(): string {
  return new Date().toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })
}

export default function App() {
  const [user, setUser] = useState(() => localStorage.getItem('rusal.user') || 'Технолог')
  const [view, setView] = useState<View>('chat')
  const [dialogs, setDialogs] = useState<Dialog[]>([])
  const [documents, setDocuments] = useState<CorpusDoc[]>([])
  const [dialog, setDialog] = useState<DialogDetail | null>(null)
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState('')
  const [draft, setDraft] = useState('')
  const [elapsed, setElapsed] = useState(0)
  const [activeOrd, setActiveOrd] = useState<number | null>(null)
  const [selectedMessageId, setSelectedMessageId] = useState<string | null>(null)
  const [pdf, setPdf] = useState<{ docId: string; page: number; title: string } | null>(null)
  const [healthState, setHealthState] = useState<Health | null>(null)
  const [loadingDialogs, setLoadingDialogs] = useState(false)
  const [error, setError] = useState('')
  const startRef = useRef(0)

  const refreshDialogs = useCallback(async () => {
    setLoadingDialogs(true)
    try {
      setDialogs(await listDialogs())
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : 'Не удалось загрузить журнал')
    } finally {
      setLoadingDialogs(false)
    }
  }, [])

  useEffect(() => {
    refreshDialogs()
    listDocuments().then(setDocuments).catch(() => undefined)
    fetchHealth().then(setHealthState).catch(() => setHealthState(null))
  }, [refreshDialogs])

  useEffect(() => {
    localStorage.setItem('rusal.user', user)
  }, [user])

  useEffect(() => {
    if (!busy) return
    const timer = window.setInterval(() => {
      setElapsed(performance.now() - startRef.current)
    }, 100)
    return () => window.clearInterval(timer)
  }, [busy])

  const openDialog = useCallback(async (id: string) => {
    setError('')
    try {
      const detail = await getDialog(id)
      setDialog(detail)
      setView('chat')
      const assistants = detail.messages.filter((message) => message.role === 'assistant')
      setSelectedMessageId(assistants.length ? assistants[assistants.length - 1].id : null)
      setActiveOrd(null)
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : 'Не удалось открыть диалог')
    }
  }, [])

  const newDialog = () => {
    setDialog(null)
    setView('chat')
    setActiveOrd(null)
    setSelectedMessageId(null)
    setDraft('')
    setError('')
  }

  const refreshCurrent = async (dialogId: string) => {
    try {
      const fresh = await getDialog(dialogId)
      setDialog(fresh)
      const assistants = fresh.messages.filter((message) => message.role === 'assistant')
      if (assistants.length) setSelectedMessageId(assistants[assistants.length - 1].id)
    } catch {
      /* диалог мог быть удалён */
    }
    await refreshDialogs()
  }

  const runStream = async (dialogId: string, action: (onEvent: (event: unknown) => void) => Promise<void>) => {
    setBusy(true)
    setDraft('')
    setStage('Подготовка запроса')
    setElapsed(0)
    startRef.current = performance.now()
    try {
      await action((raw) => {
        const event = raw as {
          type: string
          stage?: string
          message?: string
          text?: string
          error?: string
        }
        if (event.type === 'stage' && event.message) setStage(event.message)
        else if (event.type === 'token' && event.text) setDraft((value) => value + event.text)
        else if (event.type === 'error' && event.error) setError(event.error)
      })
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : 'Ошибка обработки запроса')
    } finally {
      setBusy(false)
      setDraft('')
      setStage('')
      await refreshCurrent(dialogId)
    }
  }

  const send = async (text: string) => {
    if (busy) return
    setError('')
    let current = dialog
    if (!current) {
      try {
        const created = await createDialog(user)
        current = { ...created, messages: [] }
        setDialog(current)
      } catch (exception) {
        setError(exception instanceof Error ? exception.message : 'Не удалось создать диалог')
        return
      }
    }
    const optimisticUser: Message = {
      id: `tmp-user-${Date.now()}`,
      role: 'user',
      content: text,
      status: 'done',
      created_at: new Date().toISOString(),
      sources: [],
    }
    const optimisticAssistant: Message = {
      id: `tmp-assistant-${Date.now()}`,
      role: 'assistant',
      content: '',
      status: 'running',
      created_at: new Date().toISOString(),
      sources: [],
    }
    setDialog({ ...current, messages: [...current.messages, optimisticUser, optimisticAssistant] })
    await runStream(current.id, (onEvent) => sendMessage(current!.id, text, user, onEvent))
  }

  const retry = async (messageId: string) => {
    if (busy || !dialog) return
    setError('')
    setDialog({
      ...dialog,
      messages: dialog.messages.map((message) =>
        message.id === messageId
          ? { ...message, status: 'running', content: '', error: null, duration_ms: null }
          : message,
      ),
    })
    await runStream(dialog.id, (onEvent) => retryMessage(messageId, onEvent))
  }

  const feedback = async (messageId: string, verdict: 'suitable' | 'unsuitable', comment: string) => {
    await saveFeedback(messageId, verdict, comment, user)
    setDialog((previous) =>
      previous
        ? {
            ...previous,
            messages: previous.messages.map((message) =>
              message.id === messageId
                ? {
                    ...message,
                    feedback: {
                      verdict,
                      comment,
                      user,
                      created_at: new Date().toISOString(),
                    },
                  }
                : message,
            ),
          }
        : previous,
    )
    await refreshDialogs()
  }

  const removeDialog = async (id: string) => {
    if (!window.confirm('Удалить диалог вместе с историей и оценками?')) return
    await deleteDialog(id)
    if (dialog?.id === id) newDialog()
    await refreshDialogs()
  }

  const openPdf = (docId: string, page: number, title: string) => {
    setPdf({ docId, page, title })
  }

  const messages = dialog?.messages ?? []
  const sources: Source[] = useMemo(() => {
    const withSources = messages.filter((message) => message.role === 'assistant' && message.sources.length)
    if (!withSources.length) return []
    const target =
      withSources.find((message) => message.id === selectedMessageId) ?? withSources[withSources.length - 1]
    return target.sources
  }, [messages, selectedMessageId])

  const healthLabel = healthState
    ? healthState.status === 'ok'
      ? `модель готова · ${healthState.search.mode}`
      : healthState.llm.available
        ? 'индекс не готов'
        : 'модель недоступна'
    : 'проверка…'

  const healthDot = healthState?.status === 'ok' ? 'done' : healthState ? 'error' : ''

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <h1>
            РУСАЛ<span>-</span>Технолог
          </h1>
          <p>Ассистент технолога-литейщика по корпусу нормативных документов</p>
        </div>

        <div className="sidebar-actions">
          <button className="btn-new" onClick={newDialog}>
            + Новый диалог
          </button>
        </div>

        <div className="nav-tabs">
          <button className={view === 'chat' ? 'active' : ''} onClick={() => setView('chat')}>
            Диалог
          </button>
          <button className={view === 'journal' ? 'active' : ''} onClick={() => setView('journal')}>
            Журнал
          </button>
          <button className={view === 'corpus' ? 'active' : ''} onClick={() => setView('corpus')}>
            Корпус
          </button>
        </div>

        <div className="sidebar-section">История запросов</div>
        <div className="dialog-list">
          {dialogs.map((item) => (
            <div
              key={item.id}
              className={`dialog-item${dialog?.id === item.id ? ' active' : ''}`}
              role="button"
              tabIndex={0}
              onClick={() => openDialog(item.id)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') openDialog(item.id)
              }}
            >
              <span>{item.title}</span>
              <span className="meta">
                <span className={`dot ${item.last_status ?? ''}`} />
                {item.user} · {item.message_count} сообщ.
                <span className="spacer" />
                <button
                  style={{ background: 'transparent', border: 0, color: '#8fa3ba', padding: 0 }}
                  title="Удалить диалог"
                  onClick={(event) => {
                    event.stopPropagation()
                    removeDialog(item.id)
                  }}
                >
                  ✕
                </button>
              </span>
            </div>
          ))}
          {dialogs.length === 0 && (
            <div className="muted" style={{ padding: '8px 12px', fontSize: 13, color: '#8fa3ba' }}>
              История пуста. Отправьте первый запрос.
            </div>
          )}
        </div>

        <div className="sidebar-foot">
          <label className="muted" style={{ color: '#8fa3ba', fontSize: 12 }}>
            Профиль пользователя
          </label>
          <select value={user} onChange={(event) => setUser(event.target.value)}>
            {USERS.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
          <div className="health">
            <span className={`dot ${healthDot}`} />
            {healthLabel}
          </div>
          <div style={{ color: '#7f93ab', fontSize: 11.5, lineHeight: 1.4 }}>
            Локальный контур: LLM и эмбеддинги на 127.0.0.1, данные не покидают машину.
          </div>
        </div>
      </aside>

      <main className="workspace">
        <header className="workspace-head">
          <div>
            <h2>{view === 'journal' ? 'Журнал запросов' : view === 'corpus' ? 'Корпус документов' : dialog?.title || 'Новый диалог'}</h2>
            <div className="sub">
              {view === 'chat'
                ? `${user} · ${dialog ? new Date(dialog.updated_at).toLocaleString('ru-RU') : nowTime()}`
                : view === 'journal'
                  ? 'Дата, автор, статус, источники и экспертная оценка'
                  : '14 PDF: 9 стандартов и 5 документов РУСАЛа'}
            </div>
          </div>
          <div className="head-right">
            {dialog && view === 'chat' && (
              <span className="pill">запросов: {dialog.message_count}</span>
            )}
            <span className={healthState?.status === 'ok' ? 'pill ok' : 'pill warn'}>{healthLabel}</span>
          </div>
        </header>

        {error && (
          <div style={{ padding: '10px 26px 0' }}>
            <div className="error-card" style={{ padding: '10px 14px' }}>
              <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
                <span style={{ flex: 1 }}>{error}</span>
                <button className="btn-ghost" onClick={() => setError('')}>
                  Скрыть
                </button>
              </div>
            </div>
          </div>
        )}

        {view === 'chat' && (
          <div className="chat-wrap">
            <Chat
              dialog={dialog}
              user={user}
              busy={busy}
              stage={stage}
              draft={draft}
              elapsed={elapsed}
              onSend={send}
              onCite={(ord) => {
                setActiveOrd(ord)
                const source = sources.find((item) => item.ord === ord)
                if (source) openPdf(source.doc_id, source.page, source.doc_title)
              }}
              onOpenPdf={openPdf}
              onFeedback={feedback}
              onRetry={retry}
            />
            <SourcesPanel
              sources={sources}
              activeOrd={activeOrd}
              onSelect={(ord) => setActiveOrd(ord)}
              onOpenPdf={openPdf}
            />
          </div>
        )}

        {view === 'journal' && (
          <Journal
            dialogs={dialogs}
            loading={loadingDialogs}
            onRefresh={refreshDialogs}
            onOpen={openDialog}
          />
        )}

        {view === 'corpus' && <Corpus documents={documents} onOpenPdf={openPdf} />}
      </main>

      {pdf && (
        <div className="modal-backdrop" onClick={() => setPdf(null)}>
          <div className="modal" onClick={(event) => event.stopPropagation()}>
            <header>
              <div>
                <h3>{pdf.title}</h3>
                <div className="muted" style={{ fontSize: 12.5 }}>
                  Страница {pdf.page} · исходный PDF корпуса
                </div>
              </div>
              <div className="tools">
                <a href={documentUrl(pdf.docId, pdf.page)} target="_blank" rel="noreferrer">
                  <button className="btn-ghost">Открыть в новой вкладке</button>
                </a>
                <button className="btn-primary" onClick={() => setPdf(null)}>
                  Закрыть
                </button>
              </div>
            </header>
            <iframe src={documentUrl(pdf.docId, pdf.page)} title={pdf.title} />
          </div>
        </div>
      )}
    </div>
  )
}
