export interface Source {
  ord: number
  doc_id: string
  doc_title: string
  doc_short?: string
  filename?: string
  page: number
  quote: string
  section?: string
  kind?: string
  verified?: boolean
}

export interface Feedback {
  verdict: 'suitable' | 'unsuitable'
  comment: string
  user: string
  created_at: string
}

export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  status: 'pending' | 'running' | 'done' | 'error'
  error?: string | null
  duration_ms?: number | null
  created_at: string
  model?: string | null
  sources: Source[]
  feedback?: Feedback | null
}

export interface Dialog {
  id: string
  title: string
  user: string
  created_at: string
  updated_at: string
  message_count: number
  last_status?: string | null
  last_question?: string | null
  feedback_verdict?: string | null
}

export interface DialogDetail extends Dialog {
  messages: Message[]
}

export interface CorpusDoc {
  doc_id: string
  title: string
  short: string
  filename: string
  kind: string
  note: string
  pages: number | null
  indexed_at: string | null
  available: boolean
}

export interface Health {
  status: string
  search: { ready: boolean; chunks: number; with_embeddings: number; mode: string }
  llm: { model: string; available: boolean; models: string[] }
}
