import request from '@/utils/http'
import type {
  DashboardStats,
  TrendItem,
  StudentOverview,
  HeatmapData,
  TimeDistItem,
  CoverageItem,
  WarningItem,
  UnansweredItem,
  MaterialItem,
  ChunkItem,
  AskResult,
  SupplementResult,
  IngestResult
} from '@/types/api/ai-tutor'

// ── Dashboard Stats ──────────────────────────────────
export function fetchDashboardStats(params?: { from?: string; to?: string }) {
  return request.get<DashboardStats>({ url: '/api/v1/dashboard/stats', params })
}

export function fetchDashboardTrends(params?: { from?: string; to?: string }) {
  return request.get<TrendItem[]>({ url: '/api/v1/dashboard/trends', params })
}

export function fetchDashboardStudents() {
  return request.get<StudentOverview[]>({ url: '/api/v1/dashboard/students' })
}

export function fetchDashboardHeatmap() {
  return request.get<HeatmapData>({ url: '/api/v1/dashboard/heatmap' })
}

export function fetchDashboardTimeDist() {
  return request.get<TimeDistItem[]>({ url: '/api/v1/dashboard/time-dist' })
}

export function fetchDashboardCoverage() {
  return request.get<CoverageItem[]>({ url: '/api/v1/dashboard/coverage' })
}

export function fetchDashboardWarnings() {
  return request.get<WarningItem[]>({ url: '/api/v1/dashboard/warnings' })
}

// ── Review ───────────────────────────────────────────
export function fetchUnanswered(topic?: string) {
  const params: Record<string, string> = {}
  if (topic) params.topic = topic
  return request.get<UnansweredItem[]>({ url: '/api/v1/review/unanswered', params })
}

export function submitSupplement(questionId: number, text: string) {
  return request.post<SupplementResult>({
    url: '/api/v1/review/supplement',
    data: { question_id: questionId, text }
  })
}

export function batchDismiss(questionIds: number[]) {
  return request.post<{ ok: boolean; dismissed: number }>({
    url: '/api/v1/review/batch-dismiss',
    data: { question_ids: questionIds }
  })
}

export function fetchNegativeFeedback() {
  return request.get<UnansweredItem[]>({ url: '/api/v1/review/negative-feedback' })
}

export function updateFeedbackNotes(questionId: number, notes: string) {
  return request.post<{ ok: boolean }>({
    url: '/api/v1/review/feedback-notes',
    data: { question_id: questionId, notes }
  })
}

export function fetchFeedbackByTopic() {
  return request.get<{ topic: string; useful: number; not_useful: number }[]>({
    url: '/api/v1/dashboard/feedback-by-topic'
  })
}

// ── Materials ────────────────────────────────────────
export function fetchMaterials() {
  return request.get<MaterialItem[]>({ url: '/api/v1/materials' })
}

export function fetchMaterialChunks(materialId: number) {
  return request.get<ChunkItem[]>({ url: `/api/v1/materials/${materialId}/chunks` })
}

export function deleteMaterial(materialId: number) {
  return request.del<{ deleted: boolean; material_id: number }>({ url: `/api/v1/materials/${materialId}` })
}

export function uploadMaterial(file: File) {
  return request.post<IngestResult>({
    url: '/api/v1/materials',
    data: file,
    headers: {
      'Content-Type': 'application/octet-stream',
      'X-Filename': encodeURIComponent(file.name),
      'X-Material-Name': encodeURIComponent(file.name.replace(/\.[^.]+$/, ''))
    }
  })
}

// ── Ask ──────────────────────────────────────────────
export function askQuestion(question: string, userId = 'web-user') {
  return request.post<AskResult>({ url: '/api/v1/ask', data: { question, user_id: userId } })
}

// ── Export ───────────────────────────────────────────
export function exportStudentsCsv() {
  window.open('/api/v1/export/students.csv', '_blank')
}

export function exportQuestionsCsv() {
  window.open('/api/v1/export/questions.csv', '_blank')
}

export function fetchTeachingReport(from: string, to: string) {
  return request.get<{
    period: { from: string; to: string }
    active_students: number
    total_questions: number
    low_confidence_count: number
    material_hit_rate: number
    topic_distribution: { topic: string; count: number }[]
    top_questions: { question: string; count: number }[]
    feedback_summary: { useful: number; not_useful: number; missing: number }
  }>({ url: '/api/v1/export/report', params: { from, to } })
}
