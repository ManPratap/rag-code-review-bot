import { useEffect, useState } from 'react'
import { api } from '../api.js'
import IssueCard from '../components/IssueCard.jsx'

function StatCard({ label, value, marker = '~', accent = 'text-ink' }) {
  const markerColor = marker === '+' ? 'text-low' : marker === '-' ? 'text-high' : 'text-muted'
  return (
    <div className="bg-panel border border-line rounded-lg p-5 flex flex-col gap-2">
      <div className="flex items-center gap-2 text-muted text-xs font-mono uppercase tracking-wider">
        <span className={markerColor}>{marker}</span>
        {label}
      </div>
      <div className={`text-3xl font-semibold font-mono ${accent}`}>{value}</div>
    </div>
  )
}

export default function Dashboard() {
  const [stats, setStats] = useState(null)
  const [repoInput, setRepoInput] = useState('')
  const [prInput, setPrInput] = useState('')
  const [analyzing, setAnalyzing] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')

  const refresh = () => api.getStats().then(setStats).catch(() => {})

  useEffect(() => { refresh() }, [])

  const handleAnalyze = async () => {
    if (!repoInput.trim() || !prInput.trim()) return
    setAnalyzing(true)
    setError('')
    setResult(null)
    try {
      const res = await api.analyzePR(repoInput.trim(), parseInt(prInput, 10))
      setResult(res)
      refresh()
    } catch (e) {
      setError(e?.response?.data?.detail ?? 'Failed to analyze PR. Is the repo indexed yet? Check the Knowledgebase page.')
    } finally {
      setAnalyzing(false)
    }
  }

  return (
    <div className="px-8 py-8 flex flex-col gap-8 max-w-4xl">
      <header>
        <h1 className="text-lg font-semibold tracking-tight">Dashboard</h1>
        <p className="text-muted text-sm mt-1">Overview and quick PR analysis.</p>
      </header>

      <section className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <StatCard label="repos indexed" value={stats?.repos_indexed ?? '—'} marker="~" />
        <StatCard label="PRs reviewed" value={stats?.prs_reviewed ?? '—'} marker="~" />
        <StatCard label="issues found" value={stats?.issues_found ?? '—'} marker="-" accent="text-medium" />
        <StatCard label="high severity" value={stats?.high_severity_issues ?? '—'} marker="-" accent="text-high" />
      </section>

      <section className="bg-panel border border-line rounded-lg p-6 flex flex-col gap-4">
        <h2 className="text-xs font-mono text-muted uppercase tracking-wider">Analyze a pull request</h2>
        <p className="text-muted text-xs">
          Repo must already be indexed — do that on the Knowledgebase page first.
        </p>
        <div className="flex gap-3">
          <input
            value={repoInput}
            onChange={e => setRepoInput(e.target.value)}
            placeholder="owner/repo"
            className="flex-1 bg-panel2 border border-line rounded-md px-3 py-2 font-mono text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-brand/50"
          />
          <input
            value={prInput}
            onChange={e => setPrInput(e.target.value)}
            placeholder="PR #"
            className="w-24 bg-panel2 border border-line rounded-md px-3 py-2 font-mono text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-brand/50"
          />
          <button
            onClick={handleAnalyze}
            disabled={analyzing}
            className="px-4 py-2 rounded-md bg-brand text-white text-sm font-medium hover:bg-brand/90 disabled:opacity-50 transition"
          >
            {analyzing ? 'Analyzing…' : 'Analyze PR'}
          </button>
        </div>
        {error && <p className="text-high text-sm font-mono">{error}</p>}
      </section>

      {result && (
        <section className="flex flex-col gap-4">
          <h2 className="text-xs font-mono text-muted uppercase tracking-wider">
            PR #{result.pr_number} — {result.issues_found} issue{result.issues_found !== 1 ? 's' : ''} across {result.files_changed} file{result.files_changed !== 1 ? 's' : ''}
          </h2>
          {result.failed_files.length > 0 && (
            <p className="text-high text-sm font-mono">
              Not reviewed, the model's reply was unreadable: {result.failed_files.join(', ')}
            </p>
          )}
          {result.issues.length === 0 && result.failed_files.length > 0 ? null : result.issues.length === 0 ? (
            <p className="text-muted text-sm font-mono">No issues found — diff looks clean.</p>
          ) : (
            <div className="flex flex-col gap-3">
              {result.issues.map((issue, i) => <IssueCard key={i} {...issue} />)}
            </div>
          )}
        </section>
      )}
    </div>
  )
}
