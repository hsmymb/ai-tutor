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

    <!-- Export Buttons -->
    <ElRow :gutter="20">
      <ElCol :span="24">
        <div class="art-card export-row">
          <ElButton type="primary" @click="handleExportStudents">导出学生CSV</ElButton>
          <ElButton type="primary" @click="handleExportQuestions">导出问题CSV</ElButton>
        </div>
      </ElCol>
    </ElRow>

    <!-- Students Table -->
    <ElRow :gutter="20">
      <ElCol :span="24">
        <div class="art-card">
          <ElTable :data="students" stripe>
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

  // ── Students ─────────────────────────────────────
  const students = ref<any[]>([])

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

  // ── Init ─────────────────────────────────────────
  onMounted(() => {
    loadStats()
    loadTrends()
    loadTopics()
    loadTimeDist()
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
    @apply flex gap-2;
  }

  .analytics-page {
    @apply flex flex-col gap-5;
  }
</style>
