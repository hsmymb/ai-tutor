/**
 * AI智控 API 响应类型定义
 */

/** 反馈统计 */
export interface FeedbackStats {
  useful: number
  not_useful: number
  missing: number
}

/** 仪表盘总览统计 */
export interface DashboardStats {
  total_questions: number
  topic_counts: Record<string, number>
  low_confidence_count: number
  material_hit_rate: number
  feedback: FeedbackStats
}

/** 每日趋势数据 */
export interface TrendItem {
  date: string
  total: number
  low_confidence: number
  students: number
}

/** 学生概览 */
export interface StudentOverview {
  user_hash: string
  total_questions: number
  top_topic: string
  low_confidence_pct: number
  bad_feedback_pct: number
  first_ask: string
  last_ask: string
}

/** 时段分布 */
export interface TimeDistItem {
  hour: number
  count: number
}

/** 话题覆盖率 */
export interface CoverageItem {
  topic: string
  total: number
  from_materials_good: number
  from_materials_low: number
  no_material: number
  coverage_rate: number
}

/** 话题热力图数据 */
export interface HeatmapData {
  students: string[]
  topics: string[]
  matrix: number[][]
}

/** 预警项（复用学生概览 + warning 字段） */
export interface WarningItem extends StudentOverview {
  warning: string
}

/** 待复核问题 */
export interface UnansweredItem {
  id: number
  question: string
  answer: string
  topic: string
  confidence: string
  sources: SourceItem[]
  feedback: string | null
  created_at: string
}

/** 来源引用 */
export interface SourceItem {
  source_file: string
  locator: string
  title?: string
}

/** 资料列表项 */
export interface MaterialItem {
  id: number
  name: string
  source_file: string
  file_type: string
  type: string
  chunk_count: number
  uploaded_at: string
  created_at: string
}

/** 资料切片 */
export interface ChunkItem {
  id: number
  text: string
  locator: string
  title: string
  topic: string
  source_file: string
}

/** 提问回答 */
export interface AskResult {
  answer: string
  topic: string
  confidence: string
  answered_from_materials: boolean
  sources: SourceItem[]
  question_id: number
}

/** 补充答案结果 */
export interface SupplementResult {
  ok: boolean
  message: string
}

/** 资料导入结果 */
export interface IngestResult {
  material_id: number
  sections: number
  chunks: number
  source_file: string
  name?: string
}
