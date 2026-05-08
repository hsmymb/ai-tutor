<template>
  <div class="pt-5">
    <ElRow :gutter="20" class="mb-5">
      <ElCol :span="6">
        <div class="art-card stat-card">
          <div class="stat-value">{{ stats.total_questions ?? '-' }}</div>
          <div class="stat-label">总问题数</div>
        </div>
      </ElCol>
      <ElCol :span="6">
        <div class="art-card stat-card">
          <div class="stat-value">{{ stats.low_confidence_count ?? '-' }}</div>
          <div class="stat-label">低置信问题</div>
        </div>
      </ElCol>
      <ElCol :span="6">
        <div class="art-card stat-card">
          <div class="stat-value">{{ hitRate }}</div>
          <div class="stat-label">资料命中率</div>
        </div>
      </ElCol>
      <ElCol :span="6">
        <div class="art-card stat-card">
          <div class="stat-value">{{ feedbackRate }}</div>
          <div class="stat-label">反馈好评率</div>
        </div>
      </ElCol>
    </ElRow>

    <ElRow :gutter="20" class="mb-5">
      <ElCol :span="12">
        <div class="art-card">
          <h4 class="mb-4">上传课程资料</h4>
          <ElUpload
            drag
            :http-request="handleUpload"
            accept=".pptx,.pdf,.docx,.txt,.md"
            :show-file-list="false"
          >
            <div class="el-upload__text">将文件拖到此处，或<em>点击上传</em></div>
            <template #tip>
              <div class="el-upload__tip">支持 pptx / pdf / docx / txt / md 格式</div>
            </template>
          </ElUpload>
        </div>
      </ElCol>
      <ElCol :span="12">
        <div class="art-card">
          <h4 class="mb-4">内部试问</h4>
          <ElInput
            v-model="askQuestion"
            type="textarea"
            :rows="3"
            placeholder="输入问题，测试答疑效果..."
          />
          <ElButton class="mt-3" type="primary" @click="handleAsk" :loading="asking">
            发送
          </ElButton>
          <div v-if="askAnswer" class="ask-answer mt-4">
            <div class="answer-label">AI 回答：</div>
            <div class="answer-text" v-html="renderedAnswer"></div>
          </div>
        </div>
      </ElCol>
    </ElRow>

    <ElRow :gutter="20" class="mb-5">
      <ElCol :span="8">
        <div class="art-card">
          <h4 class="mb-4">话题分布</h4>
          <div v-for="(count, topic) in stats.topic_counts" :key="topic" class="topic-item">
            <span>{{ topic }}</span>
            <ElTag type="info" size="small">{{ count }}</ElTag>
          </div>
          <div v-if="!stats.topic_counts" class="text-gray-400 text-sm">暂无数据</div>
        </div>
      </ElCol>
      <ElCol :span="16">
        <div class="art-card">
          <h4 class="mb-4">待复核问题</h4>
          <ElTable :data="unanswered" stripe max-height="400">
            <ElTableColumn prop="question" label="问题" min-width="200" show-overflow-tooltip />
            <ElTableColumn prop="topic" label="话题" width="100" />
            <ElTableColumn prop="created_at" label="时间" width="180">
              <template #default="{ row }">
                {{ formatTime(row.created_at) }}
              </template>
            </ElTableColumn>
          </ElTable>
        </div>
      </ElCol>
    </ElRow>
  </div>
</template>

<script setup lang="ts">
  import { fetchDashboardStats, fetchUnanswered, askQuestion as askApi, uploadMaterial } from '@/api/ai-tutor'
  import { ElMessage } from 'element-plus'
  import { renderMarkdown } from '@/utils/markdown'

  defineOptions({ name: 'AiTutorQa' })

  const stats = ref<Record<string, any>>({})
  const unanswered = ref<any[]>([])
  const askQuestion = ref('')
  const askAnswer = ref('')
  const asking = ref(false)

  const renderedAnswer = computed(() => renderMarkdown(askAnswer.value))

  const hitRate = computed(() => {
    const rate = stats.value.material_hit_rate
    if (rate == null) return '-'
    return `${(rate * 100).toFixed(1)}%`
  })

  const feedbackRate = computed(() => {
    const fb = stats.value.feedback
    if (!fb) return '-'
    const total = (fb.useful || 0) + (fb.not_useful || 0)
    if (total === 0) return '-'
    return `${((fb.useful / total) * 100).toFixed(1)}%`
  })

  const formatTime = (t: string) => {
    if (!t) return ''
    return t.replace('T', ' ').substring(0, 19)
  }

  const loadData = async () => {
    try {
      const [statsData, unansweredData] = await Promise.all([
        fetchDashboardStats(),
        fetchUnanswered()
      ])
      stats.value = statsData
      unanswered.value = unansweredData
    } catch (e) {
      console.error('Failed to load QA data:', e)
    }
  }

  const handleUpload = async (options: any) => {
    const file = options.file
    try {
      const result = await uploadMaterial(file)
      ElMessage.success(`上传成功：${result.name || file.name}，${result.chunks || 0} 个切片`)
      loadData()
    } catch (e: any) {
      ElMessage.error(e?.message || '上传失败')
    }
  }

  const handleAsk = async () => {
    if (!askQuestion.value.trim()) return
    asking.value = true
    askAnswer.value = ''
    try {
      const result = await askApi(askQuestion.value.trim())
      askAnswer.value = result.answer || '无回答'
    } catch (e: any) {
      ElMessage.error('提问失败')
    } finally {
      asking.value = false
    }
  }

  onMounted(loadData)
</script>

<style scoped>
  @reference '@styles/core/tailwind.css';

  .art-card {
    @apply p-5;
  }

  .stat-card {
    @apply text-center;
  }

  .stat-value {
    @apply text-3xl font-bold mb-1;
    color: var(--el-color-primary);
  }

  .stat-label {
    @apply text-sm text-gray-500;
  }

  .topic-item {
    @apply flex justify-between items-center py-2 border-b border-gray-100 last:border-0;
  }

  .ask-answer {
    @apply p-4 rounded-lg;
    background: var(--el-fill-color-light);
  }

  .answer-label {
    @apply text-sm font-medium mb-2 text-gray-600;
  }

  .answer-text {
    @apply text-sm leading-relaxed;

    :deep(p) {
      @apply mb-3 last:mb-0;
    }

    :deep(ul), :deep(ol) {
      @apply pl-5 mb-3;
    }

    :deep(li) {
      @apply mb-1;
    }

    :deep(h1), :deep(h2), :deep(h3), :deep(h4) {
      @apply font-semibold mt-4 mb-2;
    }

    :deep(code) {
      @apply px-1.5 py-0.5 rounded text-xs;
      background: var(--el-fill-color);
    }

    :deep(pre) {
      @apply p-3 rounded-lg mb-3 overflow-x-auto;
      background: var(--el-fill-color-darker);

      code {
        @apply p-0 bg-transparent;
      }
    }

    :deep(blockquote) {
      @apply pl-3 mb-3 border-l-3 border-gray-300 text-gray-500;
    }

    :deep(table) {
      @apply mb-3 border-collapse;

      th, td {
        @apply px-3 py-1.5 border border-gray-200;
      }

      th {
        background: var(--el-fill-color-light);
      }
    }

    :deep(.katex) {
      font-size: 1.05em;
    }

    :deep(.katex-display) {
      @apply my-3 overflow-x-auto;
    }
  }
</style>
