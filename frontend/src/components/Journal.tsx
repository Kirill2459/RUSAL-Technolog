import type { Dialog } from '../lib/types'

interface Props {
  dialogs: Dialog[]
  onOpen: (id: string) => void
  onRefresh: () => void
  loading: boolean
}

function formatDate(value: string): string {
  try {
    return new Date(value).toLocaleString('ru-RU', {
      day: '2-digit',
      month: '2-digit',
      year: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return value
  }
}

function statusLabel(status?: string | null): { text: string; cls: string } {
  if (status === 'done') return { text: 'обработан', cls: 'done' }
  if (status === 'error') return { text: 'ошибка', cls: 'error' }
  if (status === 'running') return { text: 'в работе', cls: 'running' }
  return { text: 'нет ответа', cls: 'neutral' }
}

export default function Journal({ dialogs, onOpen, onRefresh, loading }: Props) {
  return (
    <div className="page-scroll">
      <div className="card">
        <div className="card-head">
          <div>
            <h3>Журнал запросов</h3>
            <p>Все обращения сохраняются с датой, автором, статусом, источниками и экспертной оценкой.</p>
          </div>
          <button className="btn-ghost" onClick={onRefresh} disabled={loading}>
            {loading ? 'Обновляю…' : 'Обновить'}
          </button>
        </div>
        <table>
          <thead>
            <tr>
              <th style={{ width: 132 }}>Дата</th>
              <th style={{ width: 120 }}>Автор</th>
              <th>Запрос</th>
              <th style={{ width: 110 }}>Статус</th>
              <th style={{ width: 108 }}>Оценка</th>
            </tr>
          </thead>
          <tbody>
            {dialogs.map((dialog) => {
              const status = statusLabel(dialog.last_status)
              return (
                <tr key={dialog.id} onClick={() => onOpen(dialog.id)}>
                  <td className="muted">{formatDate(dialog.updated_at)}</td>
                  <td>{dialog.user}</td>
                  <td>
                    <strong>{dialog.title}</strong>
                    <div className="muted" style={{ fontSize: 12.5, marginTop: 3 }}>
                      сообщений: {dialog.message_count}
                    </div>
                  </td>
                  <td>
                    <span className={`badge ${status.cls}`}>{status.text}</span>
                  </td>
                  <td>
                    {dialog.feedback_verdict === 'suitable' && <span className="badge done">подходит</span>}
                    {dialog.feedback_verdict === 'unsuitable' && (
                      <span className="badge error">не подходит</span>
                    )}
                    {!dialog.feedback_verdict && <span className="muted">—</span>}
                  </td>
                </tr>
              )
            })}
            {dialogs.length === 0 && (
              <tr>
                <td colSpan={5} className="muted" style={{ padding: 24 }}>
                  Запросов пока нет. Откройте диалог и отправьте первый запрос.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
