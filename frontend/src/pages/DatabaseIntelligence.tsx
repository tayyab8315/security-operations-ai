import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError, type IntelligenceStatus, type TableMeaning } from '../lib/api'

function Editor({ data }: { data: IntelligenceStatus }) {
  const client = useQueryClient()
  const names = Object.keys(data.tables).sort()
  const [selected, setSelected] = useState(names[0] ?? '')
  const [drafts, setDrafts] = useState<Record<string, TableMeaning>>(data.tables)
  const [approved, setApproved] = useState<string[]>([])
  const [confirmed, setConfirmed] = useState(false)
  const [rollbackTo, setRollbackTo] = useState('')
  const [rollbackConfirmed, setRollbackConfirmed] = useState(false)
  const reload = () => client.invalidateQueries({queryKey: ['database-intelligence']})
  const publish = useMutation({
    mutationFn: () => api.publishTableReview({...data.binding, proposal_digest: data.proposal_digest,
      expected_revision: data.latest_revision, confirmed,
      tables: Object.fromEntries(approved.map(name => [name, drafts[name]]))}),
    onSuccess: reload,
  })
  const rollback = useMutation({
    mutationFn: () => api.rollbackTableReview({revision: Number(rollbackTo), expected_revision: data.latest_revision,
      confirmed: rollbackConfirmed}),
    onSuccess: reload,
  })
  const item = drafts[selected]
  function edit(change: Partial<TableMeaning>) {
    setDrafts(prev => ({...prev, [selected]: {...prev[selected], ...change}}))
    setApproved(prev => prev.filter(n => n !== selected))
    setConfirmed(false)
  }
  return <>
    <p>Visible tables: {data.visible_table_count} · Published descriptions: {data.active_table_count} · Latest revision: {data.latest_revision}</p>
    <p className="small muted">Runtime hints: {data.runtime_enabled ? 'enabled for administrators' : 'disabled'}. Publication never changes database permissions or approved business filters.</p>
    {data.proposal_error && <p className="error-box">The proposal is stale or invalid. Ask the operator to regenerate it.</p>}
    {names.length === 0 && <p>No current proposal. Generate one using the operator CLI.</p>}
    {item && <>
      <label>Table <select value={selected} onChange={e => setSelected(e.target.value)}>
        {names.map(n => <option key={n} value={n}>{approved.includes(n) ? '✓ ' : ''}{n}</option>)}
      </select></label>
      <div className="form-grid">
        <label>Business meaning<textarea rows={3} value={item.business_meaning} onChange={e => edit({business_meaning:e.target.value})}/></label>
        <label>Row grain<textarea rows={2} value={item.row_grain} onChange={e => edit({row_grain:e.target.value})}/></label>
        <label>Synonyms (one per line)<textarea rows={3} value={item.synonyms.join('\n')} onChange={e => edit({synonyms:e.target.value.split('\n')})}/></label>
      </div>
      <p className="small">Review questions: {item.review_questions.join(' · ')}</p>
      <details open><summary>Column meanings</summary>{Object.entries(item.column_meanings).map(([col, meaning]) =>
        <label key={col} style={{display:'block', marginTop:'0.5rem'}}>{col}
          <textarea rows={2} style={{width:'100%'}} value={meaning} onChange={e => edit({column_meanings:{...item.column_meanings,[col]:e.target.value}})}/>
        </label>)}</details>
      <p><label><input type="checkbox" checked={approved.includes(selected)} onChange={e => {
        setApproved(prev => e.target.checked ? [...prev, selected] : prev.filter(n => n !== selected))
        setConfirmed(false)
      }}/> I verified this table and its column meanings</label></p>
      <p><strong>{approved.length} / {names.length} tables selected.</strong> Publication replaces the current descriptive snapshot with these selected tables only.</p>
      <p><label><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/> Confirm publication of the selected reviewed tables</label></p>
      <button className="primary" disabled={!confirmed || !approved.length || publish.isPending || rollback.isPending}
        onClick={() => publish.mutate()}>Publish reviewed descriptions</button>
      {publish.error && <p className="error-box">{publish.error.message}</p>}
    </>}
    <h3>Revision history</h3>
    {data.history.length === 0 ? <p>No published revisions.</p> : <>
      <div className="table-scroll"><table className="data"><thead><tr><th>Revision</th><th>Tables</th><th>Published</th><th>Binding</th></tr></thead>
        <tbody>{data.history.map(r => <tr key={r.revision}><td>{r.revision}{r.rollback_from ? ' (restored '+r.rollback_from+')' : ''}</td><td>{r.table_count}</td>
          <td>{new Date(r.created_at).toLocaleString()}</td><td>{r.rollback_allowed ? 'Current' : 'Stale'}</td></tr>)}</tbody></table></div>
      <label>Restore revision <select value={rollbackTo} onChange={e => {setRollbackTo(e.target.value); setRollbackConfirmed(false)}}>
        <option value="">Choose revision</option>{data.history.filter(r => r.rollback_allowed && r.revision !== data.latest_revision).map(r => <option key={r.revision} value={r.revision}>{r.revision}</option>)}
      </select></label>
      <p><label><input type="checkbox" checked={rollbackConfirmed} onChange={e => setRollbackConfirmed(e.target.checked)}/> Confirm rollback as a new revision</label></p>
      <button disabled={!rollbackTo || !rollbackConfirmed || rollback.isPending || publish.isPending} onClick={() => rollback.mutate()}>Restore revision</button>
      {rollback.error && <p className="error-box">{rollback.error.message}</p>}
    </>}
  </>
}

export default function DatabaseIntelligence() {
  const [opened, setOpened] = useState(false)
  const query = useQuery({queryKey:['database-intelligence'], queryFn:api.databaseIntelligence, enabled:opened, retry:false})
  return <div className="card"><h2>Database Intelligence</h2>
    <p>Review AI-proposed table meanings and publish versioned descriptive metadata.</p>
    <button onClick={() => {setOpened(true); if (opened) void query.refetch()}}>{opened ? 'Refresh' : 'Open metadata review'}</button>
    {query.isFetching && <p>Loading…</p>}
    {query.error && <p className="error-box">{query.error instanceof ApiError && query.error.status === 403 ? 'Metadata review is disabled by the deployment operator.' : query.error.message}</p>}
    {query.data && <Editor key={query.data.latest_revision+':'+query.data.proposal_digest} data={query.data}/>}
  </div>
}
