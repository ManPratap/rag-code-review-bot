import { useEffect, useState } from 'react'
import { api } from '../api.js'

export default function Knowledgebase() {
  const [repos, setRepos] = useState([])
  const [repoInput, setRepoInput] = useState('')
  const [indexing, setIndexing] = useState(false)
  const [indexError, setIndexError] = useState('')

  const [searchRepo, setSearchRepo] = useState('')
  const [query, setQuery] = useState('')
  const [searching, setSearching] = useState(false)
  const [results, setResults] = useState(null)

  const refresh = () => api.listRepos().then(setRepos).catch(() => {})

  useEffect(() => { refresh() }, [])

  const handleIndex = async () => {
    if (!repoInput.trim()) return
    setIndexing(true)
    setIndexError('')
    try {
      await api.indexRepo(repoInput.trim())
      setRepoInput('')
      refresh()
    } catch (e) {
      setIndexError(e?.response?.data?.detail ?? 'Failed to index repository')
    } finally {
      setIndexing(false)
    }
  }

  const handleSearch = async () => {
    if (!searchRepo.trim() || !query.trim()) return
    setSearching(true)
    setResults(null)
    try {
      const res = await api.searchKnowledgebase(searchRepo.trim(), query.trim())
      setResults(res)
    } catch {
      setResults([])
    } finally {
      setSearching(false)
    }
  }

  return (
    <div className="px-8 py-8 flex flex-col gap-8 max-w-4xl">
      <header>
        <h1 className="text-lg font-semibold tracking-tight">Knowledgebase</h1>
        <p className="text-muted text-sm mt-1">Index repositories and semantically search indexed code.</p>
      </header>

      <section className="bg-panel border border-line rounded-lg p-6 flex flex-col gap-4">
        <h2 className="text-xs font-mono text-muted uppercase tracking-wider">Index a repository</h2>
        <div className="flex gap-3">
          <input
            value={repoInput}
            onChange={e => setRepoInput(e.target.value)}
            placeholder="owner/repo"
            className="flex-1 bg-panel2 border border-line rounded-md px-3 py-2 font-mono text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-brand/50"
          />
          <button
            onClick={handleIndex}
            disabled={indexing}
            className="px-4 py-2 rounded-md bg-brand text-white text-sm font-medium hover:bg-brand/90 disabled:opacity-50 transition"
          >
            {indexing ? 'Cloning + embedding…' : 'Index repository'}
          </button>
        </div>
        {indexError && <p className="text-high text-sm font-mono">{indexError}</p>}
      </section>

      {repos.length > 0 && (
        <section className="flex flex-col gap-2">
          <h2 className="text-xs font-mono text-muted uppercase tracking-wider mb-1">Indexed repositories</h2>
          {repos.map(r => (
            <div key={r.full_name} className="flex items-center justify-between bg-panel border border-line rounded-md px-4 py-2.5 font-mono text-sm">
              <span className="text-ink">{r.full_name}</span>
              <span className="text-muted">{r.chunk_count} chunks</span>
            </div>
          ))}
        </section>
      )}

      <section className="bg-panel border border-line rounded-lg p-6 flex flex-col gap-4">
        <h2 className="text-xs font-mono text-muted uppercase tracking-wider">Semantic code search</h2>
        <p className="text-muted text-xs">e.g. "where is authentication handled?"</p>
        <div className="flex gap-3">
          <input
            value={searchRepo}
            onChange={e => setSearchRepo(e.target.value)}
            placeholder="owner/repo"
            className="w-48 bg-panel2 border border-line rounded-md px-3 py-2 font-mono text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-brand/50"
          />
          <input
            value={query}
            onChange={e => setQuery(e.target.value)}
            placeholder="ask about the codebase…"
            className="flex-1 bg-panel2 border border-line rounded-md px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-brand/50"
          />
          <button
            onClick={handleSearch}
            disabled={searching}
            className="px-4 py-2 rounded-md bg-panel2 border border-line text-ink text-sm font-medium hover:border-brand/50 disabled:opacity-50 transition"
          >
            {searching ? 'Searching…' : 'Search'}
          </button>
        </div>

        {results && (
          <div className="flex flex-col gap-2 mt-2">
            {results.length === 0 ? (
              <p className="text-muted text-sm font-mono">No matches.</p>
            ) : results.map((r, i) => (
              <div key={i} className="bg-panel2 border border-line rounded-md p-3 flex flex-col gap-1">
                <div className="flex items-center justify-between font-mono text-xs text-muted">
                  <span className="text-ink">{r.file_path}:{r.start_line}-{r.end_line} {r.symbol_name ? `(${r.symbol_name})` : ''}</span>
                  <span>dist {r.distance.toFixed(3)}</span>
                </div>
                <pre className="text-xs text-muted font-mono whitespace-pre-wrap overflow-x-auto">{r.snippet}</pre>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
