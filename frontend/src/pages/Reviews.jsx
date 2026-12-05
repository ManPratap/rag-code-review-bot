import { useEffect, useState } from 'react'
import { api } from '../api.js'
import IssueCard from '../components/IssueCard.jsx'

export default function Reviews() {
  const [prs, setPrs] = useState([])
  const [expandedId, setExpandedId] = useState(null)
  const [comments, setComments] = useState([])
  const [loadingComments, setLoadingComments] = useState(false)

  useEffect(() => {
    api.listPRs().then(setPrs).catch(() => {})
  }, [])

  const toggleExpand = async (pr) => {
    if (expandedId === pr.id) {
      setExpandedId(null)
      return
    }
    setExpandedId(pr.id)
    setLoadingComments(true)
    try {
      const c = await api.getPRComments(pr.id)
      setComments(c)
    } finally {
      setLoadingComments(false)
    }
  }

  return (
    <div className="px-8 py-8 flex flex-col gap-6 max-w-4xl">
      <header>
        <h1 className="text-lg font-semibold tracking-tight">Reviews</h1>
        <p className="text-muted text-sm mt-1">Every pull request analyzed so far.</p>
      </header>

      {prs.length === 0 ? (
        <p className="text-muted text-sm font-mono">No PRs reviewed yet — analyze one from the Dashboard.</p>
      ) : (
        <div className="flex flex-col gap-3">
          {prs.map(pr => (
            <div key={pr.id} className="bg-panel border border-line rounded-lg overflow-hidden">
              <button
                onClick={() => toggleExpand(pr)}
                className="w-full flex items-center justify-between px-4 py-3 hover:bg-panel2 transition text-left"
              >
                <div className="flex items-center gap-3 font-mono text-sm">
                  <span className="text-muted">{pr.repo_full_name}</span>
                  <span className="text-ink">#{pr.pr_number}</span>
                </div>
                <div className="flex items-center gap-4 text-xs font-mono">
                  <span className="text-muted">{pr.files_changed} files</span>
                  <span className={pr.high_severity_count > 0 ? 'text-high' : 'text-muted'}>
                    {pr.issue_count} issues {pr.high_severity_count > 0 && `(${pr.high_severity_count} high)`}
                  </span>
                  <span className="text-muted">{expandedId === pr.id ? '▲' : '▼'}</span>
                </div>
              </button>

              {expandedId === pr.id && (
                <div className="px-4 pb-4 flex flex-col gap-3 border-t border-line pt-4">
                  {loadingComments ? (
                    <p className="text-muted text-sm font-mono">Loading…</p>
                  ) : comments.length === 0 ? (
                    <p className="text-muted text-sm font-mono">No issues were flagged on this PR.</p>
                  ) : (
                    comments.map(c => (
                      <IssueCard
                        key={c.id}
                        file={c.file_path}
                        line={c.line_number}
                        severity={c.severity}
                        issue={c.issue}
                        suggestion={c.suggestion}
                        reference={c.reference_chunk}
                      />
                    ))
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
