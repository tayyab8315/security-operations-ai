import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  api,
  type ChatResponse,
  type Citation,
  type DataRow,
} from '../lib/api'
import DataTable from '../components/DataTable'
import AssistantText from '../components/AssistantText'

interface ThreadMessage {
  key: string
  role: 'user' | 'assistant'
  text: string
  route?: string | null
  citations?: Citation[]
  data?: DataRow[]
  sql?: string | null
  queryDetails?: Record<string, unknown> | null
}

function GeneratedSQL({ sql, details }: { sql: string; details?: Record<string, unknown> | null }) {
  const [copyStatus, setCopyStatus] = useState('')
  async function copySQL() {
    try {
      await navigator.clipboard.writeText(sql)
      setCopyStatus('Copied!')
    } catch {
      setCopyStatus('Copy unavailable. Select the query to copy it manually.')
    }
  }
  return (
    <details className="generated-sql">
      <summary>Generated SQL <span className="muted small">MariaDB</span></summary>
      <div className="sql-toolbar">
        <span className="muted small" role="status">{copyStatus}</span>
        <button type="button" onClick={copySQL}>Copy SQL</button>
      </div>
      {details && <div className="small muted">
        <div>Tables: {Array.isArray(details.tables) ? details.tables.join(', ') : 'Not recorded'}</div>
        <div>Model: {String(details.model ?? 'Not recorded')} · Attempts: {String(details.attempts ?? 'Not recorded')}</div>
        <div>Semantic review: {String(details.semantic_review ?? 'Not recorded')}</div>
        <div>Result check: {String(details.result_check ?? 'Not recorded')} · Rows: {String(details.row_count ?? 'Not recorded')}</div>
        <div>Checks are not a guarantee of business accuracy.</div>
      </div>}
      <pre dir="ltr" tabIndex={0} aria-label="Generated SQL query"><code>{sql}</code></pre>
    </details>
  )
}

function Citations({ citations }: { citations: Citation[] }) {
  if (!citations || citations.length === 0) return null
  return (
    <div className="citations">
      <strong>Sources</strong>
      <ul style={{ margin: '0.25rem 0 0', paddingLeft: '1.2rem' }}>
        {citations.map((c, i) => (
          <li key={i}>
            {c.document_title}
            {c.section ? ` — ${c.section}` : ''}
            {c.page != null ? ` (page ${c.page})` : ''}
          </li>
        ))}
      </ul>
    </div>
  )
}

export default function Chat() {
  const queryClient = useQueryClient()
  const [activeId, setActiveId] = useState<number | null>(null)
  const [messages, setMessages] = useState<ThreadMessage[]>([])
  const [draft, setDraft] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [lastFailed, setLastFailed] = useState<string | null>(null)
  const threadRef = useRef<HTMLDivElement>(null)

  const conversations = useQuery({
    queryKey: ['conversations'],
    queryFn: api.listConversations,
  })

  useEffect(() => {
    threadRef.current?.scrollTo({ top: threadRef.current.scrollHeight })
  }, [messages])

  async function openConversation(id: number) {
    setActiveId(id)
    setError(null)
    setLastFailed(null)
    try {
      const body = await api.conversationMessages(id)
      setMessages(
        body.messages.map((m) => ({
          key: `h-${m.id}`,
          role: m.role,
          text: m.text,
          route: m.route,
          sql: m.sql,
        })),
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load conversation')
      setMessages([])
    }
  }

  function newConversation() {
    setActiveId(null)
    setMessages([])
    setError(null)
    setLastFailed(null)
    setDraft('')
  }

  const sendMutation = useMutation({
    mutationFn: (vars: { text: string; convId: number | null }) =>
      api.chat(vars.text, vars.convId ?? undefined),
    onSuccess: (resp: ChatResponse) => {
      setActiveId(resp.conversation_id)
      setMessages((prev) => [
        ...prev,
        {
          key: `a-${Date.now()}`,
          role: 'assistant',
          text: resp.answer,
          route: resp.route,
          citations: resp.citations,
          data: resp.data,
          sql: resp.sql,
          queryDetails: resp.query_details,
        },
      ])
      setError(null)
      setLastFailed(null)
      queryClient.invalidateQueries({ queryKey: ['conversations'] })
    },
    onError: (err, vars) => {
      setError(
        err instanceof Error ? err.message : 'The assistant could not answer',
      )
      setLastFailed(vars.text)
    },
  })

  function send(text: string) {
    const trimmed = text.trim()
    if (!trimmed || sendMutation.isPending) return
    setMessages((prev) => [
      ...prev,
      { key: `u-${Date.now()}`, role: 'user', text: trimmed },
    ])
    setDraft('')
    sendMutation.mutate({ text: trimmed, convId: activeId })
  }

  return (
    <div className="chat-layout">
      <aside className="conv-sidebar">
        <div className="conv-head">
          <button className="primary" style={{ width: '100%' }} onClick={newConversation}>
            + New chat
          </button>
        </div>
        <div className="conv-list">
          {conversations.isLoading && <p className="muted small" style={{ padding: '0.75rem' }}>Loading…</p>}
          {conversations.data?.conversations.length === 0 && (
            <p className="muted small" style={{ padding: '0.75rem' }}>No conversations yet.</p>
          )}
          {conversations.data?.conversations.map((c) => (
            <button
              key={c.id}
              className={`conv-item${c.id === activeId ? ' active' : ''}`}
              onClick={() => openConversation(c.id)}
            >
              <span className="t">{c.title || 'Untitled'}</span>
              <span className="muted small">
                {c.message_count} messages
                {c.updated_at ? ` · ${new Date(c.updated_at).toLocaleString()}` : ''}
              </span>
            </button>
          ))}
        </div>
      </aside>

      <section className="chat-main">
        <div className="thread" ref={threadRef}>
          {messages.length === 0 && !sendMutation.isPending && (
            <div className="msg">
              <div className="bubble muted">
                Ask about company data or policies — in English, Roman Urdu or
                Urdu. Examples: “How many security guards are deployed?”,
                “What does the leave policy say?”, “Kitne guards deployed hain?”
              </div>
            </div>
          )}
          {messages.map((m) => (
            <div key={m.key} className={`msg ${m.role}`}>
              <div className="who">
                <span>{m.role === 'user' ? 'You' : 'Assistant'}</span>
                {m.role === 'assistant' && m.route && (
                  <span className={`badge ${m.route}`}>{m.route}</span>
                )}
              </div>
              <div className="bubble">
                {m.role === 'assistant' ? <AssistantText text={m.text} /> : m.text}
                {m.data && m.data.length > 0 && <DataTable rows={m.data} />}
                {m.citations && <Citations citations={m.citations} />}
                {m.role === 'assistant' && m.sql && <GeneratedSQL sql={m.sql} details={m.queryDetails} />}
              </div>
            </div>
          ))}
          {sendMutation.isPending && (
            <div className="msg">
              <div className="who"><span>Assistant</span></div>
              <div className="bubble">
                <span className="spinner" />{' '}
                <span className="muted">Working on it — data and policy answers can take 10–30 seconds…</span>
              </div>
            </div>
          )}
          {error && (
            <div className="error-box" role="alert">
              <span>{error}</span>
              {lastFailed && (
                <button onClick={() => send(lastFailed)}>Retry</button>
              )}
            </div>
          )}
        </div>
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault()
            send(draft)
          }}
        >
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Type your question…"
            aria-label="Message"
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                send(draft)
              }
            }}
          />
          <button className="primary" type="submit" disabled={sendMutation.isPending || !draft.trim()}>
            Send
          </button>
        </form>
      </section>
    </div>
  )
}
