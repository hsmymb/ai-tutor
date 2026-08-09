<!-- 预警管理页面 -->
<template>
  <div>
    <div class="mb-5">
      <h2 class="text-xl font-bold text-g-800">预警管理</h2>
      <p class="mt-1 text-sm text-g-500">监控用户提问行为，识别高风险学生并及时干预</p>
    </div>

    <div class="art-card">
      <ElTable :data="warningsList" stripe v-loading="loading">
        <ElTableColumn prop="user_hash" label="用户哈希" min-width="160" />
        <ElTableColumn prop="total_questions" label="提问总数" width="100" align="center" />
        <ElTableColumn label="低置信比例" width="130" align="center">
          <template #default="{ row }">
            <ElTag :type="getTagType(row.low_confidence_pct)" size="small">
              {{ row.low_confidence_pct }}%
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="负反馈比例" width="130" align="center">
          <template #default="{ row }">
            <ElTag :type="getTagType(row.bad_feedback_pct)" size="small">
              {{ row.bad_feedback_pct }}%
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="top_topic" label="最常问话题" min-width="180" show-overflow-tooltip />
        <ElTableColumn prop="last_ask" label="最近提问" width="180" />
      </ElTable>
    </div>
  </div>
</template>

<script setup lang="ts">
  import { fetchDashboardWarnings } from '@/api/ai-tutor'
  import { ElMessage } from 'element-plus'

  defineOptions({ name: 'AiTutorWarnings' })

  interface WarningItem {
    user_hash: string
    total_questions: number
    low_confidence_pct: number
    bad_feedback_pct: number
    top_topic: string
    last_ask: string
  }

  const loading = ref(false)
  const warningsList = ref<WarningItem[]>([])

  function getTagType(pct: number): 'danger' | 'warning' | 'success' {
    if (pct > 50) return 'danger'
    if (pct > 30) return 'warning'
    return 'success'
  }

  async function fetchWarnings() {
    loading.value = true
    try {
      const res = await fetchDashboardWarnings()
      warningsList.value = res
    } catch (error) {
      console.error('获取预警数据失败:', error)
      ElMessage.error('获取预警数据失败')
    } finally {
      loading.value = false
    }
  }

  onMounted(() => {
    fetchWarnings()
  })
</script>

<style scoped>
  @reference '@styles/core/tailwind.css';
  .art-card {
    @apply p-5;
  }
</style>
