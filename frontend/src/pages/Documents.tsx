import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ROLES, type DocumentQueryResponse } from '../lib/api'
import { useAuth } from '../lib/auth'

export default function Documents() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [roles, setRoles] = useState<string[]>([])
  const [uploadMsg, setUploadMsg] = useState<string | null>(null)
  const [question, setQuestion] = useState('')
  const [qa, setQa] = useState<DocumentQueryResponse | null>(null)
  const [qaError, setQaError] = useState<string | null>(null)

  const docs = useQuery({ queryKey: ['documents'], queryFn: api.listDocuments })

  const uploadMutation = useMutation({
    mutationFn: () => {
      if (!file) throw new Error('Choose a file first')
      return api.uploadDocument(file, roles.length ? roles : null)
    },
    onSuccess: (resp) => {
      setUploadMsg(
        `Uploaded “${resp.title}” — status: ${resp.status}, ${resp.chunk_count} chunks indexed.`,
      )
      setFile(null)
      setRoles([])
      queryClient.invalidateQueries({ queryKey: ['documents'] })
    },
    onError: (err) =>
      setUploadMsg(err instanceof Error ? err.message : 'Upload failed'),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => api.deleteDocument(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['documents'] }),
  })

  const qaMutation = useMutation({
    mutationFn: (q: string) => api.queryDocuments(q),
    onSuccess: (resp) => {
      setQa(resp)
      setQaError(null)
    },
    onError: (err) =>
      setQaError(err instanceof Error ? err.message : 'Query failed'),
  })

  function ask(e: FormEvent) {
    e.preventDefault()
    if (question.trim()) qaMutation.mutate(question.trim())
  }

  function toggleRole(role: string) {
    setRoles((prev) =>
      prev.includes(role) ? prev.filter((r) => r !== role) : [...prev, role],
    )
  }

  return (
    <div className="page">
      <div className="card">
        <h2>Ask the documents</h2>
        <form onSubmit={ask} className="row-flex">
          <input
            style={{ flex: 1, minWidth: 260 }}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="e.g. What is the retirement age in the policy?"
            aria-label="Document question"
          />
          <button className="primary" type="submit" disabled={qaMutation.isPending}>
            {qaMutation.isPending ? 'Searching…' : 'Ask'}
          </button>
        </form>
        {qaError && <div className="error-box">{qaError}</div>}
        {qa && (
          <div style={{ marginTop: '0.8rem' }}>
            {qa.status === 'insufficient_evidence' || !qa.answer ? (
              <p className="muted">
                The documents do not contain enough evidence to answer this
                (status: {qa.status}).
              </p>
            ) : (
              <>
                <p style={{ whiteSpace: 'pre-wrap' }}>{qa.answer}</p>
                {qa.citations.length > 0 && (
                  <div className="citations">
                    <strong>Sources</strong>
                    <ul style={{ margin: '0.25rem 0 0', paddingLeft: '1.2rem' }}>
                      {qa.citations.map((c, i) => (
                        <li key={i}>
                          {c.document_title}
                          {c.section ? ` — ${c.section}` : ''}
                          {c.page != null ? ` (page ${c.page})` : ''}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </div>

      <div className="card">
        <h2>Upload a document</h2>
        <div className="row-flex">
          <input
            type="file"
            accept=".pdf,.docx,.xlsx,.csv,.pptx,.txt,.md,.html,.png,.jpg,.jpeg"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            aria-label="Document file"
          />
          <button
            className="primary"
            disabled={!file || uploadMutation.isPending}
            onClick={() => uploadMutation.mutate()}
          >
            {uploadMutation.isPending ? 'Uploading…' : 'Upload'}
          </button>
        </div>
        {user?.role === 'admin' ? (
          <div style={{ marginTop: '0.6rem' }}>
            <span className="small muted">
              Visible to roles (leave empty = all authenticated roles):
            </span>
            <div className="checks">
              {ROLES.map((r) => (
                <label key={r}>
                  <input
                    type="checkbox"
                    checked={roles.includes(r)}
                    onChange={() => toggleRole(r)}
                  />
                  {r}
                </label>
              ))}
            </div>
          </div>
        ) : (
          <p className="small muted">
            Uploaded documents are visible to all authenticated roles unless an
            admin restricts them.
          </p>
        )}
        {uploadMsg && <p className="small">{uploadMsg}</p>}
      </div>

      <div className="card">
        <h2>Documents</h2>
        {docs.isLoading && <p className="muted">Loading…</p>}
        {docs.isError && (
          <div className="error-box">Could not load the document list.</div>
        )}
        {docs.data && docs.data.documents.length === 0 && (
          <p className="muted">No documents visible to you yet.</p>
        )}
        {docs.data && docs.data.documents.length > 0 && (
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th>Title</th>
                  <th>File</th>
                  <th>Status</th>
                  <th>Chunks</th>
                  <th>Visible to</th>
                  <th>Uploaded</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {docs.data.documents.map((d) => (
                  <tr key={d.id}>
                    <td>{d.title}</td>
                    <td>{d.filename}</td>
                    <td>{d.status}</td>
                    <td>{d.chunk_count}</td>
                    <td>
                      {d.allowed_roles.length
                        ? d.allowed_roles.join(', ')
                        : 'all roles'}
                    </td>
                    <td>
                      {d.created_at
                        ? new Date(d.created_at).toLocaleString()
                        : '—'}
                    </td>
                    <td>
                      {(user?.role === 'admin' || d.owner_id === user?.id) && (
                        <button
                          className="danger"
                          disabled={deleteMutation.isPending}
                          onClick={() => {
                            if (
                              window.confirm(
                                `Delete “${d.title}”? Its indexed content will be removed.`,
                              )
                            ) {
                              deleteMutation.mutate(d.id)
                            }
                          }}
                        >
                          Delete
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
