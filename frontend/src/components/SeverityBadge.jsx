const CONFIG = {
  HIGH:   { color: 'text-high',   bg: 'bg-high/10',   marker: '!!' },
  MEDIUM: { color: 'text-medium', bg: 'bg-medium/10', marker: '!' },
  LOW:    { color: 'text-low',    bg: 'bg-low/10',    marker: '~' },
}

export default function SeverityBadge({ severity }) {
  const cfg = CONFIG[severity] ?? CONFIG.LOW
  return (
    <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded font-mono text-xs font-medium ${cfg.color} ${cfg.bg}`}>
      <span className="opacity-70">{cfg.marker}</span>
      {severity}
    </span>
  )
}
