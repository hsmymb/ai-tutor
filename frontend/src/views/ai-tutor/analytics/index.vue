<template>
  <div class="analytics-page">
    <!-- Stats Cards Row -->
    <ElRow :gutter="20">
      <ElCol :span="6">
        <div class="art-card">
          <div class="card-number">{{ stats.totalQuestions }}</div>
          <div class="card-label">总问题数</div>
        </div>
      </ElCol>
      <ElCol :span="6">
        <div class="art-card">
          <div class="card-number">{{ stats.lowConfidence }}</div>
          <div class="card-label">低置信问题</div>
        </div>
      </ElCol>
      <ElCol :span="6">
        <div class="art-card">
          <div class="card-number">{{ stats.hitRate }}%</div>
          <div class="card-label">资料命中率</div>
        </div>
      </ElCol>
      <ElCol :span="6">
        <div class="art-card">
          <div class="card-number">{{ stats.positiveRate }}%</div>
          <div class="card-label">反馈好评率</div>
        </div>
      </ElCol>
    </ElRow>

    <!-- Charts Row -->
    <ElRow :gutter="20">
      <ElCol :span="16">
        <div class="art-card">
          <ArtLineChart
            :data="trendSeries"
            :x-axis-data="trendDates"
            :show-legend="true"
            :show-area-color="true"
            height="360px"
          />
        </div>
      </ElCol>
      <ElCol :span="8">
        <div class="art-card">
          <ArtRingChart
            :data="topicData"
            :radius="['40%', '70%']"
            :show-legend="true"
            legend-position="bottom"
            center-text="话题分布"
          />
        </div>
      </ElCol>
    </ElRow>

    <!-- Time Distribution Bar -->
    <ElRow :gutter="20">
      <ElCol :span="24">
        <div class="art-card">
          <ArtBarChart
            :data="timeDistData"
            :x-axis-data="timeHours"
            bar-width="60%"
            height="300px"
          />
        </div>
      </ElCol>
    </ElRow>

    <!-- Topic Coverage Analysis -->
    <ElRow :gutter="20">
      <ElCol :span="24">
        <div class="art-card">
          <h4 class="mb-4">课程资料覆盖度分析</h4>
          <ElTable :data="coverageData" stripe>
            <ElTableColumn prop="topic" label="话题" min-width="120" />
            <ElTableColumn prop="total" label="问题总数" width="90" align="center" />
            <ElTableColumn label="资料支撑（好）" width="110" align="center">
              <template #default="{ row }">
                <ElTag type="success" size="small">{{ row.from_materials_good }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="资料支撑（低）" width="110" align="center">
              <template #default="{ row }">
                <ElTag type="warning" size="small">{{ row.from_materials_low }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="无资料" width="80" align="center">
              <template #default="{ row }">
                <ElTag type="danger" size="small">{{ row.no_material }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="覆盖率" width="160" align="center">
              <template #default="{ row }">
                <ElProgress
                  :percentage="row.coverage_rate"
                  :color="row.coverage_rate >= 70 ? '#67c23a' : row.coverage_rate >= 40 ? '#e6a23c' : '#f56c6c'"
                  :stroke-width="14"
                  :text-inside="true"
                />
              </template>
            </ElTableColumn>
          </ElTable>
          <div v-if="coverageData.length === 0" class="text-gray-400 text-sm text-center py-4">暂无数据</div>
        </div>
      </ElCol>
    </ElRow>

    <!-- Feedback by Topic -->
    <ElRow :gutter="20">
      <ElCol :span="24">
        <div class="art-card">
          <h4 class="mb-4">按话题反馈统计</h4>
          <ElTable :data="feedbackByTopic" stripe>
            <ElTableColumn prop="topic" label="话题" min-width="120" />
            <ElTableColumn label="👍 有用" width="100" align="center">
              <template #default="{ row }">
                <ElTag type="success" size="small">{{ row.useful }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="👎 没用" width="100" align="center">
              <template #default="{ row }">
                <ElTag type="danger" size="small">{{ row.not_useful }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="好评率" width="120" align="center">
              <template #default="{ row }">
                {{ row.useful + row.not_useful > 0 ? Math.round(row.useful / (row.useful + row.not_useful) * 100) : '-' }}%
              </template>
            </ElTableColumn>
          </ElTable>
          <div v-if="feedbackByTopic.length === 0" class="text-gray-400 text-sm text-center py-4">暂无反馈数据</div>
        </div>
      </ElCol>
    </ElRow>

    <!-- Export Buttons -->
    <ElRow :gutter="20">
      <ElCol :span="24">
        <div class="art-card export-row">
          <ElButton type="primary" @click="handleExportStudents">导出学生CSV</ElButton>
          <ElButton type="primary" @click="handleExportQuestions">导出问题CSV</ElButton>
          <ElDatePicker
            v-model="reportDateRange"
            type="daterange"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
            size="default"
            style="margin-left: 12px;"
          />
          <ElButton type="success" @click="handleExportReport" :disabled="!reportDateRange">
            生成教学周报
          </ElButton>
        </div>
      </ElCol>
    </ElRow>

    <!-- Teaching Report Dialog -->
    <ElDialog v-model="reportDialogVisible" title="教学周报" width="700px">
      <div v-if="reportData" class="report-content">
        <div class="report-header">
          <h3>{{ reportData.period.from }} 至 {{ reportData.period.to }} 教学周报</h3>
        </div>
        <ElRow :gutter="16" class="report-stats">
          <ElCol :span="6">
            <div class="report-stat-item">
              <div class="report-stat-num">{{ reportData.active_students }}</div>
              <div class="report-stat-label">活跃学生</div>
            </div>
          </ElCol>
          <ElCol :span="6">
            <div class="report-stat-item">
              <div class="report-stat-num">{{ reportData.total_questions }}</div>
              <div class="report-stat-label">总问题数</div>
            </div>
          </ElCol>
          <ElCol :span="6">
            <div class="report-stat-item">
              <div class="report-stat-num">{{ reportData.material_hit_rate }}%</div>
              <div class="report-stat-label">资料命中率</div>
            </div>
          </ElCol>
          <ElCol :span="6">
            <div class="report-stat-item">
              <div class="report-stat-num">{{ reportData.feedback_summary.useful }}</div>
              <div class="report-stat-label">正面反馈</div>
            </div>
          </ElCol>
        </ElRow>
        <h4 class="mt-4 mb-2">话题分布</h4>
        <ElTable :data="reportData.topic_distribution" stripe size="small">
          <ElTableColumn prop="topic" label="话题" />
          <ElTableColumn prop="count" label="问题数" width="80" align="center" />
        </ElTable>
        <h4 class="mt-4 mb-2">高频问题 Top10</h4>
        <ElTable :data="reportData.top_questions" stripe size="small">
          <ElTableColumn prop="question" label="问题" min-width="200" show-overflow-tooltip />
          <ElTableColumn prop="count" label="次数" width="80" align="center" />
        </ElTable>
      </div>
      <template #footer>
        <ElButton @click="reportDialogVisible = false">关闭</ElButton>
      </template>
    </ElDialog>

    <!-- Students Table -->
    <ElRow :gutter="20">
      <ElCol :span="24">
        <div class="art-card">
          <ElTable :data="paginatedStudents" stripe>
            <ElTableColumn prop="user_hash" label="用户哈希" />
            <ElTableColumn prop="total_questions" label="提问总数" />
            <ElTableColumn prop="top_topic" label="最常问话题" />
            <ElTableColumn prop="low_confidence_pct" label="低置信比例%">
              <template #default="{ row }">
                {{ row.low_confidence_pct }}%
              </template>
            </ElTableColumn>
            <ElTableColumn prop="bad_feedback_pct" label="负反馈比例%">
              <template #default="{ row }">
                {{ row.bad_feedback_pct }}%
              </template>
            </ElTableColumn>
            <ElTableColumn prop="last_ask" label="最近提问" />
          </ElTable>
          <div class="pagination-wrap">
            <ElPagination
              v-model:current-page="studentPage"
              v-model:page-size="studentPageSize"
              :total="students.length"
              :page-sizes="[10, 20, 50]"
              layout="total, sizes, prev, pager, next"
              background
            />
          </div>
        </div>
      </ElCol>
    </ElRow>
  </div>
</template>

<script setup lang="ts">
  import type { LineDataItem } from '@/types/component/chart'
  import {
    fetchDashboardStats,
    fetchDashboardTrends,
    fetchDashboardStudents,
    fetchDashboardTimeDist,
    fetchDashboardCoverage,
    fetchFeedbackByTopic,
    fetchTeachingReport,
    exportStudentsCsv,
    exportQuestionsCsv
  } from '@/api/ai-tutor'

  defineOptions({ name: 'AiTutorAnalytics' })

  // ── Stats ────────────────────────────────────────
  const stats = reactive({
    totalQuestions: 0,
    lowConfidence: 0,
    hitRate: 0,
    positiveRate: 0
  })

  async function loadStats() {
    const res = await fetchDashboardStats()
    stats.totalQuestions = res.total_questions ?? 0
    stats.lowConfidence = res.low_confidence_count ?? 0
    stats.hitRate = res.material_hit_rate != null ? parseFloat((res.material_hit_rate * 100).toFixed(1)) : 0
    const fb = res.feedback ?? {}
    const total = (fb.useful || 0) + (fb.not_useful || 0)
    stats.positiveRate = total > 0 ? parseFloat(((fb.useful / total) * 100).toFixed(1)) : 0
  }

  // ── Daily Trends ─────────────────────────────────
  const trendDates = ref<string[]>([])
  const trendSeries = ref<LineDataItem[]>([])

  async function loadTrends() {
    const res = await fetchDashboardTrends()
    trendDates.value = res.map((d: any) => d.date)
    trendSeries.value = [
      { name: '总问题', data: res.map((d: any) => d.total), showAreaColor: true },
      { name: '低置信', data: res.map((d: any) => d.low_confidence), showAreaColor: true }
    ]
  }

  // ── Topic Distribution ───────────────────────────
  const topicData = ref<{ value: number; name: string }[]>([])

  async function loadTopics() {
    const res = await fetchDashboardStats()
    const counts = res.topic_counts ?? {}
    topicData.value = Object.entries(counts).map(([name, value]) => ({
      name,
      value: value as number
    }))
  }

  // ── Time Distribution ────────────────────────────
  const timeHours = ref<string[]>(Array.from({ length: 24 }, (_, i) => `${i}`))
  const timeDistData = ref<number[]>(Array(24).fill(0))

  async function loadTimeDist() {
    const res = await fetchDashboardTimeDist()
    const hourMap: Record<number, number> = {}
    for (const item of res) {
      hourMap[item.hour] = item.count
    }
    timeDistData.value = Array.from({ length: 24 }, (_, i) => hourMap[i] ?? 0)
  }

  // ── Topic Coverage ──────────────────────────────
  const coverageData = ref<any[]>([])

  async function loadCoverage() {
    coverageData.value = await fetchDashboardCoverage()
  }

  // ── Feedback by Topic ──────────────────────────
  const feedbackByTopic = ref<any[]>([])

  async function loadFeedbackByTopic() {
    feedbackByTopic.value = await fetchFeedbackByTopic()
  }

  // ── Students ─────────────────────────────────────
  const students = ref<any[]>([])
  const studentPage = ref(1)
  const studentPageSize = ref(10)

  const paginatedStudents = computed(() => {
    const start = (studentPage.value - 1) * studentPageSize.value
    return students.value.slice(start, start + studentPageSize.value)
  })
  async function loadStudents() {
    const res = await fetchDashboardStudents()
    students.value = res
  }

  // ── Export ───────────────────────────────────────
  function handleExportStudents() {
    exportStudentsCsv()
  }

  function handleExportQuestions() {
    exportQuestionsCsv()
  }

  // ── Teaching Report ─────────────────────────────
  const reportDateRange = ref<[string, string] | null>(null)
  const reportDialogVisible = ref(false)
  const reportData = ref<any>(null)

  async function handleExportReport() {
    if (!reportDateRange.value) return
    const [from, to] = reportDateRange.value
    try {
      reportData.value = await fetchTeachingReport(from, to)
      reportDialogVisible.value = true
    } catch (e: any) {
      console.error('Failed to load report:', e)
    }
  }

  // ── Init ─────────────────────────────────────────
  onMounted(() => {
    loadStats()
    loadTrends()
    loadTopics()
    loadTimeDist()
    loadCoverage()
    loadFeedbackByTopic()
    loadStudents()
  })
</script>

<style scoped>
  @reference '@styles/core/tailwind.css';

  .art-card {
    @apply p-5;
  }

  .card-number {
    @apply text-2xl font-bold text-center;
  }

  .card-label {
    @apply text-sm text-center mt-1;
  }

  .export-row {
    @apply flex gap-2 items-center;
  }

  .report-header {
    @apply mb-4 pb-3 border-b border-gray-200;
  }

  .report-header h3 {
    @apply text-lg font-bold;
  }

  .report-stats {
    @apply mb-4;
  }

  .report-stat-item {
    @apply text-center p-3 bg-gray-50 rounded;
  }

  .report-stat-num {
    @apply text-xl font-bold text-blue-600;
  }

  .report-stat-label {
    @apply text-xs text-gray-500 mt-1;
  }

  .pagination-wrap {
    @apply flex justify-end mt-4;
  }

  .analytics-page {
    @apply flex flex-col gap-5;
  }
</style>
