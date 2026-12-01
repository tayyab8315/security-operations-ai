import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { api, type SpreadsheetResponse } from '../lib/api'
import DataTable from '../components/DataTable'

const OPERATIONS = [
  { value: 'describe', label: 'Describe (column statistics)' },
  { value: 'filter', label: 'Filter rows' },
  { value: 'group_aggregate', label: 'Group & aggregate' },
  { value: 'pivot', label: 'Pivot' },
  { value: 'sort_limit', label: 'Sort & limit' },
] as const

const FILTER_OPS = ['eq', 'ne', 'gt', 'gte', 'lt', 'lte', 'contains', 'in', 'isnull', 'notnull']
const AGG_FNS = ['sum', 'mean', 'count', 'min', 'max', 'nunique']

function parseValue(raw: string): unknown {
  const t = raw.trim()
  if (t === '') return null
  const n = Number(t)
  return Number.isNaN(n) ? t : n
}

function DescribeView({ result }: { result: SpreadsheetResponse }) {
  if (!result.describe) return null
  const rows = Object.entries(result.describe).map(([column, stats]) => ({
    column,
    ...stats,
  }))
  return <DataTable rows={rows} />
}

export default function Analysis() {
  const [file, setFile] = useState<File | null>(null)
  const [operation, setOperation] = useState<string>('describe')
  const [columns, setColumns] = useState('')
  const [filterColumn, setFilterColumn] = useState('')
  const [filterOp, setFilterOp] = useState('eq')
  const [filterValue, setFilterValue] = useState('')
  const [groupBy, setGroupBy] = useState('')
  const [aggColumn, setAggColumn] = useState('')
  const [aggFn, setAggFn] = useState('sum')
  const [pivotColumn, setPivotColumn] = useState('')
  const [sortBy, setSortBy] = useState('')
  const [ascending, setAscending] = useState(false)
  const [limit, setLimit] = useState(100)
  const [result, setResult] = useState<SpreadsheetResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: () => {
      if (!file) throw new Error('Choose a .csv or .xlsx file first')
      const op: Record<string, unknown> = { operation, limit }
      const colList = columns.split(',').map((s) => s.trim()).filter(Boolean)
      if (colList.length) op.columns = colList
      if (filterColumn.trim()) {
        op.filters = [
          {
            column: filterColumn.trim(),
            op: filterOp,
            value: filterOp === 'isnull' || filterOp === 'notnull' ? null : parseValue(filterValue),
          },
        ]
      }
      const groups = groupBy.split(',').map((s) => s.trim()).filter(Boolean)
      if (groups.length) op.group_by = groups
      if (aggColumn.trim()) {
        op.aggregations = [{ column: aggColumn.trim(), fn: aggFn }]
      }
      if (pivotColumn.trim()) op.pivot_column = pivotColumn.trim()
      if (sortBy.trim()) {
        op.sort_by = sortBy.trim()
        op.ascending = ascending
      }
      return api.analyzeSpreadsheet(file, op)
    },
    onSuccess: (resp) => {
      setResult(resp)
      setError(null)
    },
    onError: (err) =>
      setError(err instanceof Error ? err.message : 'Analysis failed'),
  })

  return (
    <div className="page">
      <div className="card">
        <h2>Spreadsheet analysis</h2>
        <p className="muted small">
          Upload a CSV or Excel file and run a structured operation. Analysis
          is deterministic (computed locally by the backend — no AI-generated
          numbers).
        </p>
        <div className="form-grid">
          <label>
            File (.csv / .xlsx)
            <input
              type="file"
              accept=".csv,.xlsx"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
          </label>
          <label>
            Operation
            <select value={operation} onChange={(e) => setOperation(e.target.value)}>
              {OPERATIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>

          {(operation === 'filter' || operation === 'sort_limit') && (
            <label>
              Columns to show <span className="hint muted">(comma-separated, optional)</span>
              <input value={columns} onChange={(e) => setColumns(e.target.value)} placeholder="name, site, hours" />
            </label>
          )}

          <fieldset style={{ border: '1px solid var(--border)', borderRadius: 6 }}>
            <legend className="small">Row filter (optional)</legend>
            <div className="row-flex">
              <input
                placeholder="column"
                value={filterColumn}
                onChange={(e) => setFilterColumn(e.target.value)}
                aria-label="Filter column"
              />
              <select value={filterOp} onChange={(e) => setFilterOp(e.target.value)} aria-label="Filter operator">
                {FILTER_OPS.map((o) => (
                  <option key={o} value={o}>{o}</option>
                ))}
              </select>
              <input
                placeholder="value"
                value={filterValue}
                onChange={(e) => setFilterValue(e.target.value)}
                aria-label="Filter value"
              />
            </div>
          </fieldset>

          {(operation === 'group_aggregate' || operation === 'pivot') && (
            <>
              <label>
                Group by <span className="hint muted">(comma-separated)</span>
                <input value={groupBy} onChange={(e) => setGroupBy(e.target.value)} placeholder="site" />
              </label>
              <label>
                Aggregate column
                <input value={aggColumn} onChange={(e) => setAggColumn(e.target.value)} placeholder="hours" />
              </label>
              <label>
                Aggregation
                <select value={aggFn} onChange={(e) => setAggFn(e.target.value)}>
                  {AGG_FNS.map((f) => (
                    <option key={f} value={f}>{f}</option>
                  ))}
                </select>
              </label>
            </>
          )}
          {operation === 'pivot' && (
            <label>
              Pivot column
              <input value={pivotColumn} onChange={(e) => setPivotColumn(e.target.value)} placeholder="shift" />
            </label>
          )}
          {(operation === 'group_aggregate' || operation === 'sort_limit') && (
            <label>
              Sort by <span className="hint muted">(optional)</span>
              <span className="row-flex">
                <input value={sortBy} onChange={(e) => setSortBy(e.target.value)} />
                <label style={{ flexDirection: 'row', alignItems: 'center', fontWeight: 400 }}>
                  <input
                    type="checkbox"
                    checked={ascending}
                    onChange={(e) => setAscending(e.target.checked)}
                  />
                  ascending
                </label>
              </span>
            </label>
          )}
          <label>
            Row limit
            <input
              type="number"
              min={1}
              max={500}
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value) || 100)}
            />
          </label>
          <div>
            <button
              className="primary"
              disabled={!file || mutation.isPending}
              onClick={() => mutation.mutate()}
            >
              {mutation.isPending ? 'Running…' : 'Run analysis'}
            </button>
          </div>
        </div>
        {error && <div className="error-box">{error}</div>}
      </div>

      {result && (
        <div className="card">
          <h2>Result — {result.operation}</h2>
          <p className="muted small">
            Source rows: {result.source_rows}
            {result.filtered_rows !== undefined
              ? ` · rows after filtering: ${result.filtered_rows}`
              : ''}
          </p>
          {result.operation === 'describe' ? (
            <DescribeView result={result} />
          ) : (
            <DataTable rows={result.rows ?? []} />
          )}
          {result.operation !== 'describe' && (!result.rows || result.rows.length === 0) && (
            <p className="muted">No rows matched.</p>
          )}
        </div>
      )}
    </div>
  )
}
