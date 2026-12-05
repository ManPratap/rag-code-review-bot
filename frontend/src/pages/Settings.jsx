import { useEffect, useState } from 'react'
import { api } from '../api.js'

function StatusRow({ label, ok, detail }) {
  return (
    <div className="flex items-center justify-between px-4 py-3 border-b border-line last:border-0">
      <span className="text-sm text-ink">{label}</span>
      <div className="flex items-center gap-2">
        {detail && <span className="text-xs font-mono text-muted">{detail}</span>}
        <span className={`font-mono text-xs px-2 py-0.5 rounded ${ok ? 'text-low bg-low/10' : 'text-high bg-high/10'}`}>
          {ok ? 'configured' : 'missing'}
        </span>
      </div>
    </div>
  )
}

export default function Settings() {
  const [settings, setSettings] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.getSettings().then(setSettings).catch(() => setError('Could not reach backend'))
  }, [])

  return (
    <div className="px-8 py-8 flex flex-col gap-8 max-w-2xl">
      <header>
        <h1 className="text-lg font-semibold tracking-tight">Settings</h1>
        <p className="text-muted text-sm mt-1">
          Read-only view of backend configuration. Actual values live in{' '}
          <code className="font-mono text-xs bg-panel2 px-1.5 py-0.5 rounded">backend/.env</code> — never
          exposed here, only whether they're set.
        </p>
      </header>

      {error && <p className="text-high text-sm font-mono">{error}</p>}

      {settings && (
        <section className="bg-panel border border-line rounded-lg overflow-hidden">
          <StatusRow label="GitHub token" ok={settings.github_token_configured} />
          <StatusRow label="Groq API key" ok={settings.groq_key_configured} />
          <StatusRow label="Webhook secret" ok={settings.webhook_secret_configured} />
          <StatusRow label="LLM model" ok={true} detail={settings.llm_model} />
          <StatusRow label="Embedding model" ok={true} detail={settings.embedding_model} />
        </section>
      )}

      <section className="bg-panel border border-line rounded-lg p-5">
        <h2 className="text-xs font-mono text-muted uppercase tracking-wider mb-2">To change these</h2>
        <p className="text-muted text-sm leading-relaxed">
          Edit <code className="font-mono text-xs bg-panel2 px-1.5 py-0.5 rounded">backend/.env</code>{' '}
          and restart the backend (<code className="font-mono text-xs bg-panel2 px-1.5 py-0.5 rounded">uvicorn app.main:app --reload</code>{' '}
          picks up file changes automatically on save when running with --reload, but env vars are only
          read once at startup — restart the process after editing .env).
        </p>
      </section>
    </div>
  )
}
