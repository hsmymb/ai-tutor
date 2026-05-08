import request from '@/utils/http'

// ── Dashboard Stats ──────────────────────────────────
export function fetchDashboardStats(params?: { from?: string; to?: string }) {
  return request.get<any>({ url: '/api/v1/dashboard/stats', params })
}

export function fetchDashboardTrends(params?: { from?: string; to?: string }) {
  return request.get<any[]>({ url: '/api/v1/dashboard/trends', params })
}

export function fetchDashboardStudents() {
  return request.get<any[]>({ url: '/api/v1/dashboard/students' })
}

export function fetchDashboardHeatmap() {
  return request.get<any>({ url: '/api/v1/dashboard/heatmap' })
}

export function fetchDashboardTimeDist() {
  return request.get<any[]>({ url: '/api/v1/dashboard/time-dist' })
}

export function fetchDashboardWarnings() {
  return request.get<any[]>({ url: '/api/v1/dashboard/warnings' })
}

// ── Review ───────────────────────────────────────────
export function fetchUnanswered() {
  return request.get<any[]>({ url: '/api/v1/review/unanswered' })
}

// ── Materials ────────────────────────────────────────
export function fetchMaterials() {
  return request.get<any[]>({ url: '/api/v1/materials' })
}

export function fetchMaterialChunks(materialId: number) {
  return request.get<any[]>({ url: `/api/v1/materials/${materialId}/chunks` })
}

export function deleteMaterial(materialId: number) {
  return request.del<any>({ url: `/api/v1/materials/${materialId}` })
}

export function uploadMaterial(formData: FormData) {
  return request.post<any>({
    url: '/api/v1/materials',
    data: formData,
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

// ── Ask ──────────────────────────────────────────────
export function askQuestion(question: string, userId = 'web-user') {
  return request.post<any>({ url: '/api/v1/ask', params: { question, user_id: userId } })
}

// ── Export ───────────────────────────────────────────
export function exportStudentsCsv() {
  window.open('/api/v1/export/students.csv', '_blank')
}

export function exportQuestionsCsv() {
  window.open('/api/v1/export/questions.csv', '_blank')
}
