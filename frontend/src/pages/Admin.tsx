import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ROLES } from '../lib/api'
import { useAuth } from '../lib/auth'
import Documents from './Documents'
import DatabaseIntelligence from './DatabaseIntelligence'

const PAGE_SIZE = 25

function UsersSection() {
  const queryClient = useQueryClient()
  const { user: me } = useAuth()
  const users = useQuery({ queryKey: ['admin-users'], queryFn: api.adminListUsers })
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState('guard')
  const [businessId, setBusinessId] = useState('')
  const [msg, setMsg] = useState<string | null>(null)

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ['admin-users'] })

  const createMutation = useMutation({
    mutationFn: () =>
      api.adminCreateUser({
        email: email.trim(),
        password,
        role,
        business_user_id: businessId.trim() ? Number(businessId) : null,
      }),
    onSuccess: (u) => {
      setMsg(`Created user ${u.email} (id ${u.id}).`)
      setEmail('')
      setPassword('')
      setBusinessId('')
      invalidate()
    },
    onError: (err) => setMsg(err instanceof Error ? err.message : 'Create failed'),
  })

  const updateMutation = useMutation({
    mutationFn: (vars: { id: number; body: { role?: string; is_active?: boolean } }) =>
      api.adminUpdateUser(vars.id, vars.body),
    onSuccess: invalidate,
    onError: (err) => setMsg(err instanceof Error ? err.message : 'Update failed'),
  })

  function create(e: FormEvent) {
    e.preventDefault()
    setMsg(null)
    createMutation.mutate()
  }

  return (
    <div className="card">
      <h2>Users</h2>
      {users.isLoading && <p className="muted">Loading…</p>}
      {users.data && (
        <div className="table-scroll">
          <table className="data">
            <thead>
              <tr>
                <th>ID</th>
                <th>Email</th>
                <th>Role</th>
                <th>Business user</th>
                <th>Active</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.data.users.map((u) => (
                <tr key={u.id}>
                  <td>{u.id}</td>
                  <td>{u.email}</td>
                  <td>
                    <select
                      value={u.role}
                      disabled={updateMutation.isPending}
                      onChange={(e) =>
                        updateMutation.mutate({ id: u.id, body: { role: e.target.value } })
                      }
                      aria-label={`Role for ${u.email}`}
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>{r}</option>
                      ))}
                    </select>
                  </td>
                  <td>{u.business_user_id ?? '—'}</td>
                  <td>{u.is_active ? 'yes' : 'no'}</td>
                  <td>
                    {u.id !== me?.id && (
                      <button
                        disabled={updateMutation.isPending}
                        onClick={() =>
                          updateMutation.mutate({
                            id: u.id,
                            body: { is_active: !u.is_active },
                          })
                        }
                      >
                        {u.is_active ? 'Deactivate' : 'Activate'}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h3 style={{ marginBottom: '0.4rem' }}>Create user</h3>
      <form onSubmit={create} className="form-grid">
        <label>
          Email
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>
          Password <span className="hint muted">(min. 8 characters)</span>
          <input
            type="password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <label>
          Role
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            {ROLES.map((r) => (
              <option key={r} value={r}>{r}</option>
            ))}
          </select>
        </label>
        <label>
          Business user ID <span className="hint muted">(optional link to the business database user, for row-scoped access)</span>
          <input
            type="number"
            value={businessId}
            onChange={(e) => setBusinessId(e.target.value)}
          />
        </label>
        <div>
          <button className="primary" type="submit" disabled={createMutation.isPending}>
            Create user
          </button>
        </div>
      </form>
      {msg && <p className="small">{msg}</p>}
    </div>
  )
}

function RolePermissionsSection() {
  const queryClient = useQueryClient()
  const matrix = useQuery({
    queryKey: ['admin-role-permissions'],
    queryFn: api.adminRolePermissions,
  })
  const [selectedRole, setSelectedRole] = useState('guard')
  const [draft, setDraft] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)

  const saveMutation = useMutation({
    mutationFn: (perms: string[]) => api.adminUpdateRolePermissions(selectedRole, perms),
    onSuccess: () => {
      setMsg(`Permissions for ${selectedRole} saved.`)
      setDraft(null)
      queryClient.invalidateQueries({ queryKey: ['admin-role-permissions'] })
    },
    onError: (err) => setMsg(err instanceof Error ? err.message : 'Save failed'),
  })

  const current = matrix.data?.permissions[selectedRole] ?? []
  const text = draft ?? current.join('\n')

  return (
    <div className="card">
      <h2>Role permissions</h2>
      <p className="muted small">
        One permission string per line (for example <code>table:users:read</code>).
        Saving replaces the full set for the selected role and is audited.
        Note: business-data access is additionally enforced by the backend's
        catalog rules, which cannot be widened from here.
      </p>
      <div className="row-flex" style={{ marginBottom: '0.6rem' }}>
        <label>
          Role{' '}
          <select
            value={selectedRole}
            onChange={(e) => {
              setSelectedRole(e.target.value)
              setDraft(null)
              setMsg(null)
            }}
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>{r}</option>
            ))}
          </select>
        </label>
      </div>
      {matrix.isLoading ? (
        <p className="muted">Loading…</p>
      ) : (
        <>
          <textarea
            rows={10}
            style={{ width: '100%', fontFamily: 'monospace' }}
            value={text}
            onChange={(e) => setDraft(e.target.value)}
            aria-label="Permissions, one per line"
          />
          <div className="row-flex" style={{ marginTop: '0.5rem' }}>
            <button
              className="primary"
              disabled={saveMutation.isPending || draft === null}
              onClick={() =>
                saveMutation.mutate(
                  text.split('\n').map((s) => s.trim()).filter(Boolean),
                )
              }
            >
              Save permissions
            </button>
            {draft !== null && (
              <button onClick={() => setDraft(null)}>Reset</button>
            )}
          </div>
        </>
      )}
      {msg && <p className="small">{msg}</p>}
    </div>
  )
}

function AuditSection() {
  const [action, setAction] = useState('')
  const [actor, setActor] = useState('')
  const [page, setPage] = useState(0)
  const [applied, setApplied] = useState({ action: '', actor: '' })

  const audit = useQuery({
    queryKey: ['admin-audit', applied, page],
    queryFn: () =>
      api.adminAuditLog({
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
        action: applied.action || undefined,
        actor: applied.actor || undefined,
      }),
  })

  return (
    <div className="card">
      <h2>Audit log</h2>
      <form
        className="row-flex"
        style={{ marginBottom: '0.7rem' }}
        onSubmit={(e) => {
          e.preventDefault()
          setPage(0)
          setApplied({ action: action.trim(), actor: actor.trim() })
        }}
      >
        <input
          placeholder="Filter by action (e.g. chat.turn)"
          value={action}
          onChange={(e) => setAction(e.target.value)}
          aria-label="Action filter"
        />
        <input
          placeholder="Filter by actor email"
          value={actor}
          onChange={(e) => setActor(e.target.value)}
          aria-label="Actor filter"
        />
        <button className="primary" type="submit">Filter</button>
      </form>
      {audit.isLoading && <p className="muted">Loading…</p>}
      {audit.data && (
        <>
          <p className="muted small">{audit.data.total} entries total.</p>
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Actor</th>
                  <th>Action</th>
                  <th>Target</th>
                  <th>Detail</th>
                </tr>
              </thead>
              <tbody>
                {audit.data.entries.map((e) => (
                  <tr key={e.id}>
                    <td>{e.created_at ? new Date(e.created_at).toLocaleString() : '—'}</td>
                    <td>{e.actor}</td>
                    <td>{e.action}</td>
                    <td>{e.target ?? '—'}</td>
                    <td>
                      <code className="small">{JSON.stringify(e.detail)}</code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="row-flex" style={{ marginTop: '0.6rem' }}>
            <button disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
              ← Newer
            </button>
            <span className="small muted">Page {page + 1}</span>
            <button
              disabled={(page + 1) * PAGE_SIZE >= audit.data.total}
              onClick={() => setPage((p) => p + 1)}
            >
              Older →
            </button>
          </div>
        </>
      )}
    </div>
  )
}

export default function Admin() {
  const { user } = useAuth()
  if (user?.role !== 'admin') {
    return (
      <div className="page">
        <div className="error-box">The admin portal is available to administrators only.</div>
      </div>
    )
  }
  return (
    <div>
      <UsersSection />
      <div className="page" style={{ paddingTop: 0 }}>
        <DatabaseIntelligence />
        <RolePermissionsSection />
        <AuditSection />
      </div>
      <h2 style={{ padding: '0 1.25rem', maxWidth: 1100, margin: '0 auto' }}>
        Document management
      </h2>
      <Documents />
    </div>
  )
}
