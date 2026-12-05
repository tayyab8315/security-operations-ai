import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type CandidateDetail } from '../lib/api'

function ReviewEditor({ detail }: { detail: CandidateDetail }) {
  const q = useQueryClient()
  const [confirmed, setConfirmed] = useState(false)
  const [permissions, setPermissions] = useState(false)
  const [identity, setIdentity] = useState(false)
  const [draft, setDraft] = useState(() => JSON.stringify({
    business_domains: detail.proposal?.business_domains ?? [],
    entity_rules: Object.fromEntries(Object.entries(detail.proposal?.entities ?? {}).map(([id, p]) => [id, p.rule])),
    metric_entities: detail.proposal?.metric_entities ?? {},
    column_grants: {},
    row_policies: {},
  }, null, 2))
  const save = useMutation({
    mutationFn: async () => {
      const value: unknown = JSON.parse(draft)
      if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Review must be a JSON object.')
      return api.reviewCompanyCandidate(detail.summary.id, {
        ...(value as Record<string, unknown>),
        catalog_sha256: detail.catalog_sha256, reviewer: 'authenticated administrator',
        business_meanings_confirmed: confirmed, permissions_confirmed: permissions, identity_mapping_confirmed: identity,
      })
    },
    onSuccess: () => {
      q.invalidateQueries({ queryKey: ['company-candidates'] })
      q.invalidateQueries({ queryKey: ['company-candidate', detail.summary.id] })
    },
  })
  return <div className="card">
    <h3>Review business definitions and permissions</h3>
    <p className="small muted">Edit the proposed rules. Verify every status and relationship. Enter explicit column grants per role and table; no access is granted automatically. The reviewer is recorded from your authenticated session.</p>
    <textarea aria-label="Company review JSON" rows={20} style={{ width: '100%', fontFamily: 'monospace' }} value={draft} onChange={e => setDraft(e.target.value)} />
    <p><label><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} /> Business meanings verified</label></p>
    <p><label><input type="checkbox" checked={permissions} onChange={e => setPermissions(e.target.checked)} /> Explicit permissions verified</label></p>
    <p><label><input type="checkbox" checked={identity} onChange={e => setIdentity(e.target.checked)} /> Authenticated identity mapping verified</label></p>
    <button className="primary" disabled={!confirmed || !permissions || !identity || save.isPending || save.isSuccess} onClick={() => save.mutate()}>Save inactive reviewed profile</button>
    {save.error && <p className="error-box">{save.error.message}</p>}
    {save.isSuccess && <p>Review saved. This company remains inactive.</p>}
  </div>
}

export default function Onboarding() {
  const [selected, setSelected] = useState('')
  const candidates = useQuery({ queryKey: ['company-candidates'], queryFn: api.companyCandidates })
  const detail = useQuery({ queryKey: ['company-candidate', selected], queryFn: () => api.companyCandidate(selected), enabled: !!selected })
  return <div className="page">
    <div className="card">
      <h2>Company onboarding</h2>
      <p>Discover a separate candidate database using the operator CLI. Optional AI proposals require explicit consent before structural metadata is shared with a provider. This page never accepts database credentials or activates a company.</p>
      {candidates.isLoading && <p>Loading candidates…</p>}
      {candidates.error && <p className="error-box">{candidates.error.message}</p>}
      {candidates.data?.candidates.length === 0 && <p>No candidate drafts. Run the discovery command on the deployment host.</p>}
      <select aria-label="Candidate company" value={selected} onChange={e => setSelected(e.target.value)}>
        <option value="">Select candidate</option>
        {candidates.data?.candidates.map(c => <option key={c.id} value={c.id}>{c.name} ({c.industry})</option>)}
      </select>
      <button onClick={() => { candidates.refetch(); if (selected) detail.refetch() }}>Refresh</button>
    </div>
    {detail.error && <p className="error-box">{detail.error.message}</p>}
    {detail.data && <>
      <div className="card">
        <h3>{detail.data.summary.name}</h3>
        <p>Schema discovered: {detail.data.summary.tables} tables</p>
        <p>AI proposal: {detail.data.summary.proposal_ready ? 'Available' : 'Pending or not requested'}</p>
        <p>Administrator review: {detail.data.summary.review_ready ? 'Saved' : 'Pending'}</p>
        <p>Offline deployment configuration: {detail.data.summary.configuration_checked ? 'Checked' : 'Pending'}</p>
        <p><strong>Activation blocked.</strong> Live isolation and accuracy acceptance are not complete.</p>
        <details><summary>Reviewable schema</summary><pre style={{ overflowX: 'auto' }}>{JSON.stringify(detail.data.schema, null, 2)}</pre></details>
        {detail.data.proposal && <details><summary>Unconfirmed AI proposal</summary><pre style={{ overflowX: 'auto' }}>{JSON.stringify(detail.data.proposal, null, 2)}</pre></details>}
      </div>
      {!detail.data.summary.review_ready && <ReviewEditor key={selected + detail.data.catalog_sha256} detail={detail.data} />}
    </>}
  </div>
}
