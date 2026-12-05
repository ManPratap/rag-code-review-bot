import SeverityBadge from './SeverityBadge.jsx'

export default function IssueCard({ file, line, severity, issue, suggestion, reference }) {
  return (
    <div className="bg-panel border border-line rounded-lg overflow-hidden">
      <div className="flex items-center justify-between px-4 py-3 border-b border-line bg-panel2">
        <div className="flex items-center gap-3 font-mono text-sm text-muted">
          <span className="text-ink">{file}</span>
          {line !== null && line !== undefined && <span>:{line}</span>}
        </div>
        <SeverityBadge severity={severity} />
      </div>

      <div className="p-4 flex flex-col gap-3">
        <p className="text-ink text-sm leading-relaxed">{issue}</p>

        {suggestion && (
          <div className="flex gap-2 items-start">
            <span className="text-low font-mono text-xs mt-0.5">fix</span>
            <p className="text-muted text-sm leading-relaxed flex-1">{suggestion}</p>
          </div>
        )}

        {reference && (
          <div className="flex gap-2 items-start pt-2 border-t border-line">
            <span className="text-brand font-mono text-xs mt-0.5">ref</span>
            <p className="text-muted text-xs font-mono leading-relaxed flex-1">{reference}</p>
          </div>
        )}
      </div>
    </div>
  )
}
