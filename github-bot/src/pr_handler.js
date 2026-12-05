/**
 * Bridges GitHub and the Python backend:
 *   1. Ask the backend to run the RAG review (retrieval + LLM) for this PR.
 *   2. Take the structured issues it returns and post them as real
 *      review comments on the PR using Octokit.
 *
 * All the actual intelligence (chunking, embeddings, retrieval, the
 * LLM call) lives in the Python backend — this file is intentionally
 * "dumb": GitHub in, GitHub out.
 */

import { Octokit } from '@octokit/rest'
import axios from 'axios'
import dotenv from 'dotenv'

dotenv.config()

const BACKEND_URL = process.env.BACKEND_URL || 'http://localhost:8000'
const INTERNAL_API_TOKEN = process.env.INTERNAL_API_TOKEN || ''
const GITHUB_TOKEN = process.env.GITHUB_TOKEN || ''

const octokit = new Octokit({ auth: GITHUB_TOKEN })

/**
 * @param {string} fullName - "owner/repo"
 * @param {number} prNumber
 */
export async function handlePullRequestEvent(fullName, prNumber) {
  const [owner, repo] = fullName.split('/')

  // 1. Run the RAG review on the Python backend.
  let analysis
  try {
    const response = await axios.post(
      `${BACKEND_URL}/api/pr/analyze`,
      { full_name: fullName, pr_number: prNumber },
      { headers: { 'X-Internal-Token': INTERNAL_API_TOKEN }, timeout: 120_000 }
    )
    analysis = response.data
  } catch (err) {
    if (err.response?.status === 400) {
      console.warn(`[pr_handler] ${fullName} isn't indexed yet — index it via the Knowledgebase page or POST /api/repos/index first.`)
      return
    }
    throw err
  }

  console.log(`[pr_handler] ${fullName}#${prNumber}: ${analysis.issues_found} issue(s) found`)

  if (!GITHUB_TOKEN) {
    console.warn('[pr_handler] GITHUB_TOKEN not set — skipping comment posting, review is stored in the backend DB only.')
    return
  }

  // 2. Get the latest commit SHA on the PR — required to attach line comments.
  const { data: commits } = await octokit.pulls.listCommits({ owner, repo, pull_number: prNumber })
  const latestCommit = commits[commits.length - 1]

  // 3. Post each issue as a review comment.
  for (const issue of analysis.issues) {
    if (issue.line == null) continue // can't attach a line comment without a line number

    try {
      await octokit.pulls.createReviewComment({
        owner,
        repo,
        pull_number: prNumber,
        commit_id: latestCommit.sha,
        path: issue.file,
        line: issue.line,
        body: `**[${issue.severity}]** ${issue.issue}\n\n**Suggestion:** ${issue.suggestion}` +
              (issue.reference ? `\n\n<sub>Reference: ${issue.reference}</sub>` : ''),
      })
    } catch (err) {
      // Commenting on a line outside the diff's context throws a 422 from
      // GitHub — log and move on rather than failing the whole review.
      console.error(`[pr_handler] failed to comment on ${issue.file}:${issue.line}:`, err.message)
    }
  }
}
