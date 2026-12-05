import { NavLink } from 'react-router-dom'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', marker: '~' },
  { to: '/knowledgebase', label: 'Knowledgebase', marker: '+' },
  { to: '/reviews', label: 'Reviews', marker: '!' },
  { to: '/settings', label: 'Settings', marker: '·' },
]

export default function Layout({ children }) {
  return (
    <div className="min-h-screen bg-base flex">
      <aside className="w-60 border-r border-line flex flex-col shrink-0">
        <div className="px-5 py-5 border-b border-line flex items-center gap-2">
          <span className="font-mono text-low text-lg">{'>'}</span>
          <span className="font-semibold text-sm tracking-tight leading-tight">
            Code Review Bot
          </span>
        </div>

        <nav className="flex-1 px-3 py-4 flex flex-col gap-1">
          {NAV_ITEMS.map(item => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2 rounded-md text-sm font-medium transition ${
                  isActive
                    ? 'bg-panel2 text-ink border border-line'
                    : 'text-muted hover:text-ink hover:bg-panel2/60'
                }`
              }
            >
              <span className="font-mono text-xs text-brand w-3">{item.marker}</span>
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="px-5 py-4 border-t border-line text-xs font-mono text-muted">
          v0.1.0
        </div>
      </aside>

      <div className="flex-1 min-w-0">{children}</div>
    </div>
  )
}
