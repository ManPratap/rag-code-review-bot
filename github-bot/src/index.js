/**
 * Lightweight webhook receiver.
 *
 * This is the "Path A" architecture described in
 * backend/app/github_webhook.py's docstring: GitHub sends PR events
 * here (not to the Python backend directly). This service verifies
 * the signature, acks GitHub fast, then hands off to pr_handler.js
 * which calls the Python backend's RAG pipeline and posts the
 * resulting comments back onto the PR via Octokit.
 *
 * Only point your GitHub App's webhook URL at ONE receiver — either
 * this service, or backend/app/github_webhook.py directly. Running
 * both against the same repo posts duplicate comments.
 */

import express from 'express'
import crypto from 'crypto'
import dotenv from 'dotenv'
import { handlePullRequestEvent } from './pr_handler.js'

dotenv.config()

const app = express()
const PORT = process.env.PORT || 3001
const WEBHOOK_SECRET = process.env.GITHUB_WEBHOOK_SECRET || ''

// Need the raw body (not parsed JSON) to verify the HMAC signature,
// so capture it before express.json() parses it.
app.use(express.json({
  verify: (req, res, buf) => {
    req.rawBody = buf
  },
}))

function verifySignature(rawBody, signatureHeader) {
  if (!WEBHOOK_SECRET) return true // signature check skipped if no secret configured
  if (!signatureHeader) return false
  const expected = 'sha256=' + crypto
    .createHmac('sha256', WEBHOOK_SECRET)
    .update(rawBody)
    .digest('hex')
  return crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(signatureHeader))
}

app.get('/health', (req, res) => res.json({ status: 'ok' }))

app.post('/webhook', async (req, res) => {
  const signature = req.headers['x-hub-signature-256']

  if (!verifySignature(req.rawBody, signature)) {
    return res.status(401).json({ error: 'Invalid webhook signature' })
  }

  const event = req.headers['x-github-event']
  const payload = req.body

  // Ack GitHub immediately — it times out webhook deliveries after 10s,
  // and a full RAG review can take longer than that.
  res.status(202).json({ status: 'accepted' })

  if (event === 'pull_request' && ['opened', 'synchronize'].includes(payload.action)) {
    const fullName = payload.repository.full_name
    const prNumber = payload.pull_request.number
    console.log(`[webhook] reviewing ${fullName}#${prNumber}`)

    try {
      await handlePullRequestEvent(fullName, prNumber)
    } catch (err) {
      console.error(`[webhook] failed to review ${fullName}#${prNumber}:`, err.message)
    }
  } else {
    console.log(`[webhook] ignored event=${event} action=${payload.action || 'n/a'}`)
  }
})

app.listen(PORT, () => {
  console.log(`github-bot listening on port ${PORT}`)
})
