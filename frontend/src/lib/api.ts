import type { CorpusDoc, Dialog, DialogDetail, Health, Source } from './types'

const JSON_HEADERS = { 'Content-Type': 'application/json' }

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  if (!response.ok) {
    let detail = `HTTP ${response.status}`
    try {
      const body = await response.json()
      detail = body.detail ?? detail
    } catch {
      /* тело не JSON */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

export function listDialogs(): Promise<Dialog[]> {
  return request<Dialog[]>('/api/dialogs')
}

export function getDialog(id: string): Promise<DialogDetail> {
  return request<DialogDetail>(`/api/dialogs/${id}`)
}

export function createDialog(user: string): Promise<Dialog> {
  return request<Dialog>('/api/dialogs', {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify({ user }),
  })
}

export function deleteDialog(id: string): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>(`/api/dialogs/${id}`, { method: 'DELETE' })
}

export function listDocuments(): Promise<CorpusDoc[]> {
  return request<CorpusDoc[]>('/api/documents')
}

export function health(): Promise<Health> {
  return request<Health>('/api/health')
}

export function saveFeedback(
  messageId: string,
  verdict: 'suitable' | 'unsuitable',
  comment: string,
  user: string,
): Promise<unknown> {
  return request(`/api/messages/${messageId}/feedback`, {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify({ verdict, comment, user }),
  })
}

export interface StreamEvent {
  type: 'start' | 'stage' | 'token' | 'final' | 'error'
  stage?: string
  message?: string
  text?: string
  error?: string
  message_id?: string
  user_message_id?: string
  assistant_message_id?: string
  content?: string
  sources?: Source[]
  duration_ms?: number
  retrieval_ms?: number
  generation_ms?: number
  unverified_numbers?: string[]
  out_of_scope?: boolean
}

async function consumeStream(response: Response, onEvent: (event: StreamEvent) => void) {
  if (!response.ok || !response.body) {
    let detail = `HTTP ${response.status}`
    try {
      const body = await response.json()
      detail = body.detail ?? detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let boundary = buffer.indexOf('\n\n')
    while (boundary >= 0) {
      const chunk = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      for (const line of chunk.split('\n')) {
        if (!line.startsWith('data: ')) continue
        try {
          onEvent(JSON.parse(line.slice(6)) as StreamEvent)
        } catch {
          /* пропускаем битую строку */
        }
      }
      boundary = buffer.indexOf('\n\n')
    }
  }
}

export async function sendMessage(
  dialogId: string,
  text: string,
  user: string,
  onEvent: (event: StreamEvent) => void,
): Promise<void> {
  const response = await fetch(`/api/dialogs/${dialogId}/messages`, {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify({ text, user }),
  })
  await consumeStream(response, onEvent)
}

export async function retryMessage(
  messageId: string,
  onEvent: (event: StreamEvent) => void,
): Promise<void> {
  const response = await fetch(`/api/messages/${messageId}/retry`, { method: 'POST' })
  await consumeStream(response, onEvent)
}

export function documentUrl(docId: string, page?: number): string {
  const base = `/api/documents/${docId}/file`
  return page ? `${base}#page=${page}` : base
}
