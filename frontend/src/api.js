import axios from 'axios'

const client = axios.create({
  baseURL: 'http://localhost:8000',
})

export const api = {
  listRepos: () => client.get('/api/repos').then(r => r.data),
  indexRepo: (full_name) => client.post('/api/repos/index', { full_name }).then(r => r.data),

  searchKnowledgebase: (full_name, query, top_k = 5) =>
    client.post('/api/knowledgebase/search', { full_name, query, top_k }).then(r => r.data),

  analyzePR: (full_name, pr_number) =>
    client.post('/api/pr/analyze', { full_name, pr_number }).then(r => r.data),

  listPRs: () => client.get('/api/prs').then(r => r.data),
  getPRComments: (prId) => client.get(`/api/pr/${prId}/comments`).then(r => r.data),

  getStats: () => client.get('/api/dashboard/stats').then(r => r.data),
  getSettings: () => client.get('/api/settings').then(r => r.data),
}
