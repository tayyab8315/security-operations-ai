import { useEffect, useRef, useState } from 'react'
import { api, ApiError, type BenchmarkCase, type BenchmarkResult } from '../lib/api'
import DataTable from '../components/DataTable'

export default function Benchmark() {
  const [cases, setCases] = useState<BenchmarkCase[]>([])
  const [attempts, setAttempts] = useState<Record<string, BenchmarkResult[]>>({})
  const [running, setRunning] = useState(false)
  const [current, setCurrent] = useState('')
  const [error, setError] = useState('')
  const [filter, setFilter] = useState('all')
  const stop = useRef(false)
  const busy = useRef(false)
  const mounted = useRef(false)

  useEffect(() => {
    mounted.current = true
    api.benchmarkCases().then(value => {
      if (mounted.current) setCases(value.cases)
    }).catch(() => {
      if (mounted.current) setError('Could not load the benchmark manifest.')
    })
    return () => { mounted.current = false; stop.current = true }
  }, [])

  async function run(batch: BenchmarkCase[], reset: boolean) {
    if (busy.current || !batch.length) return
    busy.current = true
    stop.current = false
    setRunning(true)
    setError('')
    if (reset) setAttempts({})
    try {
      for (const item of batch) {
        if (stop.current || !mounted.current) break
        setCurrent(item.id)
        const started = performance.now()
        try {
          const result = await api.benchmarkRun(item.id)
          if (mounted.current) setAttempts(previous => ({ ...previous, [item.id]: [...(previous[item.id] ?? []), result] }))
          const routing = result.verification?.routing as { status?: string } | undefined
          const schema = result.verification?.schema_selection as { schema_selection_error?: string } | undefined
          const sql = result.verification?.sql_diagnostics as { failure_stage?: string } | undefined
          if (routing?.status?.includes('provider_error') || schema?.schema_selection_error === 'provider_error' || sql?.failure_stage === 'provider_error') {
            if (mounted.current) setError('Paused after an LLM provider failure. Check provider availability or quota, then continue remaining cases.')
            break
          }
        } catch (err) {
          if (!mounted.current) break
          const http = err instanceof ApiError ? err.status : undefined
          const reason = http !== undefined
            ? 'Benchmark HTTP failure (' + http + ').'
            : 'Benchmark network/transport or invalid-response failure.'
          setAttempts(previous => ({ ...previous, [item.id]: [...(previous[item.id] ?? []), {
            id: item.id, status: 'failed', reason,
            elapsed_ms: Math.round(performance.now() - started),
            http_status: http, error_kind: http !== undefined ? 'http' : 'network_or_transport',
          }]}))
          // Stop rather than mark dozens of unattempted cases failed during
          // an outage. A request may have executed server-side: no auto-retry.
          setError(reason + ' Run paused. Check the server and provider, then retry this case or continue remaining.')
          break
        }
      }
    } finally {
      busy.current = false
      if (mounted.current) { setRunning(false); setCurrent('') }
    }
  }

  const results = Object.fromEntries(Object.entries(attempts).map(([id, history]) => [id, history[history.length - 1]]))
  const first = Object.values(attempts).map(history => history[0])
  const firstPassed = first.filter(r => r.status === 'passed').length
  const firstFailed = first.filter(r => r.status === 'failed').length
  const firstAccuracy = firstPassed + firstFailed ? (100 * firstPassed / (firstPassed + firstFailed)).toFixed(1) + '%' : '—'
  const allAttempts = Object.values(attempts).flat()
  const all = Object.values(results)
  const passed = all.filter(r => r.status === 'passed').length
  const failed = all.filter(r => r.status === 'failed').length
  const excluded = all.length - passed - failed
  const transportFailures = all.filter(r => r.error_kind).length
  const generated = all.filter(r => r.generated_sql)
  const matches = all.filter(r => r.dimensions?.result === "match" && r.dimensions?.projection === "match").length
  const compared = all.filter(r => r.dimensions?.execution === "completed").length
  const emptyMatches = all.filter(r => r.dimensions?.empty_match).length
  const symbolic = generated.filter(r => r.query_details?.generation_strategy === 'symbolic').length
  const remaining = cases.filter(c => !results[c.id])
  const retry = cases.filter(c => results[c.id] && results[c.id].status !== 'passed')
  const accuracy = passed + failed ? (100 * passed / (passed + failed)).toFixed(1) + '%' : '—'
  const calls = allAttempts.reduce((sum, r) => sum + (r.usage?.workflow_llm_calls ?? 0) + (r.usage?.engine_llm_calls ?? 0), 0)
  const totalMs = allAttempts.reduce((sum, r) => sum + r.elapsed_ms, 0)
  const categories = Array.from(new Set(cases.map(c => c.category)))

  function exportReport() {
    const report = {
      exported_at: new Date().toISOString(), total: cases.length, completed: all.length,
      passed, failed, excluded, scored_accuracy: accuracy,
      first_attempt_accuracy: firstAccuracy, first_attempt_passed: firstPassed, first_attempt_failed: firstFailed,
      total_attempts: allAttempts.length, recorded_llm_calls: calls,
      transport_failures: transportFailures, generated_sql_count: generated.length, symbolic_sql_count: symbolic,
      result_matches: matches, result_comparisons: compared, empty_result_matches: emptyMatches,
      elapsed_ms: totalMs, cases: cases.map(c => ({ ...c, result: results[c.id] ?? null, attempts: attempts[c.id] ?? [] })),
    }
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'company-assistant-benchmark.json'
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="page benchmark-page">
      <h1>AI accuracy benchmark</h1>
      <p className="muted">{cases.length || "Reviewed"} database challenges through the real chat workflow. Each question starts a fresh conversation. Reference SQL is executed independently and never given to the model.</p>
      <div className="card">
        <div className="row-flex">
          <button className="primary" disabled={running || !cases.length} onClick={() => void run(cases, true)}>Run all {cases.length}</button>
          <button disabled={running || !remaining.length || !all.length} onClick={() => void run(remaining, false)}>Continue remaining</button>
          <button disabled={running || !retry.length} onClick={() => void run(retry, false)}>Retry non-passing</button>
          <button disabled={!running} onClick={() => { stop.current = true }}>Stop after current</button>
          <button disabled={!all.length} onClick={exportReport}>Export JSON</button>
        </div>
        <p className="small muted">Uses real LLM quota. Keep this tab open; leaving the page stops further cases and clears the in-memory report. Each case is read-only on the business database, but creates a regular chat history entry.</p>
        <progress value={all.length} max={cases.length || 1} style={{ width: '100%' }} />
        <div className="small" role="status">{all.length}/{cases.length || 1} completed {current && ' · Running ' + current}</div>
        {error && <p className="error-box">{error}</p>}
        <div className="benchmark-stats">
          {[['Latest accuracy', accuracy], ['First-attempt accuracy', firstAccuracy], ['Passed', passed], ['Failed', failed], ['Unscored', excluded],
            ['Passes / full suite', passed + '/' + (cases.length || 1)],
            ['Result matches / executed', matches + '/' + compared], ['Empty matches (unscored)', emptyMatches],
            ['Transport failures', transportFailures], ['Symbolic SQL', symbolic + '/' + generated.length],
            ['Coverage', passed + failed + '/' + (cases.length || 1)], ['Recorded LLM calls', calls],
            ['Total case time', (totalMs / 1000).toFixed(1) + 's']].map(([label, value]) => (
              <div key={label}><span className="muted small">{label}</span><strong>{value}</strong></div>
          ))}
        </div>
        <p className="small muted">Accuracy = passed / (passed + failed). First-attempt accuracy stays unchanged when a case is retried. Latest accuracy uses the most recent attempt. Empty-set matches, reference failures and changing data are unscored; review coverage and full-suite passes separately. The comparison checks structured result values, not the full natural-language answer, and matching results on small data do not prove SQL equivalence.</p>
      </div>
      <div className="card">
        <h2>Category results</h2>
        <div className="table-scroll"><table className="data"><thead><tr><th>Category</th><th>Passed</th><th>Failed</th><th>Unscored</th><th>Not run</th></tr></thead>
        <tbody>{categories.map(category => {
          const subset = cases.filter(c => c.category === category)
          const completed = subset.map(c => results[c.id]).filter(Boolean)
          const p = completed.filter(r => r.status === 'passed').length
          const f = completed.filter(r => r.status === 'failed').length
          return <tr key={category}><td>{category}</td><td>{p}</td><td>{f}</td><td>{completed.length-p-f}</td><td>{subset.length-completed.length}</td></tr>
        })}</tbody></table></div>
      </div>
      <div className="card">
        <div className="row-flex"><h2>Question results</h2><select aria-label="Filter results" value={filter} onChange={e => setFilter(e.target.value)}>
          <option value="all">All questions</option><option value="failed">Failed</option><option value="unscored">Unscored</option><option value="passed">Passed</option><option value="pending">Not run</option>
        </select></div>
        {cases.filter(c => {
          const r = results[c.id]
          return filter === 'all' || (filter === 'pending' && !r) || (filter === 'unscored' && r && !['passed','failed'].includes(r.status)) || r?.status === filter
        }).map(c => {
          const r = results[c.id]
          return <details key={c.id} className="benchmark-case">
            <summary><span className={'benchmark-status ' + (r?.status ?? 'pending')}>{current === c.id ? 'running' : r?.status ?? 'not run'}</span> {c.id} · {c.question}</summary>
            <p className="muted small">{c.category} {r && ' · ' + (r.elapsed_ms / 1000).toFixed(1) + 's'}</p>
            {!r && <button disabled={running} onClick={() => void run([c], false)}>Run question</button>}
            {r && <>
              <p>{r.reason}</p>
              {r.error_kind && <p className="small muted">Failure kind: {r.error_kind}{r.http_status !== undefined && ' · HTTP ' + r.http_status}</p>}
              <p className="small muted">Attempts: {(attempts[c.id] ?? []).map(a => a.status).join(' → ')}</p>
              <p className="small">Route: {r.route ?? '—'} · Language: {r.language ?? '—'}</p>
              {r.answer && <p className="benchmark-answer">{r.answer}</p>}
              {r.resolved_question && <p><b>Resolved question:</b> {r.resolved_question}</p>}
              {r.expected && <><h3>Expected rows ({r.expected.length})</h3><DataTable rows={r.expected}/></>}
              {r.actual && <><h3>Actual rows ({r.actual.length})</h3><DataTable rows={r.actual}/></>}
              {r.reference_sql && <><h3>Reference SQL</h3><pre>{r.reference_sql}</pre></>}
              {r.generated_sql && <><h3>Generated SQL</h3><pre>{r.generated_sql}</pre></>}
              {r.verification && <><h3>Verification and routing diagnostics</h3><pre>{JSON.stringify(r.verification, null, 2)}</pre></>}
              {r.dimensions && <><h3>Evaluation dimensions</h3><pre>{JSON.stringify(r.dimensions, null, 2)}</pre></>}
              {r.candidate_diagnostics?.map((d, i) => <details key={i}><summary>{d.stage === "accepted" ? "Accepted" : "Rejected"} candidate {d.attempt} — {d.stage}</summary>
                {d.stage !== "accepted" && <p>Not an accepted answer. May not have executed.</p>}
                <pre>{d.sql}</pre><pre>{d.codes.join(", ")}</pre>
                {Boolean(d.requirements) && <><h4>Extracted requirements</h4><pre>{JSON.stringify(d.requirements, null, 2)}</pre></>}
                {d.review_reason && <p><b>Review:</b> {d.review_reason}</p>}
                {Boolean(d.revised_requirements) && <><h4>Independently reconciled requirements</h4><p>{d.correction_reason}</p><pre>{d.original_failure_codes?.join(", ")}</pre><pre>{JSON.stringify(d.revised_requirements, null, 2)}</pre></>}
              </details>)}
              {r.query_details && <><h3>Query details</h3><pre>{JSON.stringify(r.query_details, null, 2)}</pre></>}
              <button disabled={running} onClick={() => void run([c], false)}>Run again</button>
            </>}
          </details>
        })}
      </div>
    </div>
  )
}
