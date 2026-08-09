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
            accept=".pdf,.pptx"
            :show-file-list="false"
          >
            <div class="el-upload__text">将文件拖到此处，或<em>点击上传</em></div>
            <template #tip>
              <div class="el-upload__tip">支持 PDF / PPTX 格式</div>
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
          <div class="flex justify-between items-center mb-4">
            <div class="flex gap-3">
              <h4
                :class="reviewTab === 'unanswered' ? 'text-blue-600' : 'text-gray-400 cursor-pointer'"
                @click="reviewTab = 'unanswered'"
              >
                低置信 ({{ unanswered.length }})
              </h4>
              <h4
                :class="reviewTab === 'negative' ? 'text-red-600' : 'text-gray-400 cursor-pointer'"
                @click="reviewTab = 'negative'; loadNegativeFeedback()"
              >
                负反馈 ({{ negativeFeedback.length }})
              </h4>
            </div>
            <div class="flex gap-2">
              <ElSelect v-if="reviewTab === 'unanswered'" v-model="reviewTopicFilter" placeholder="按话题筛选" clearable size="small" @change="loadUnanswered">
                <ElOption v-for="t in topicOptions" :key="t" :label="t" :value="t" />
              </ElSelect>
              <ElButton
                v-if="reviewTab === 'unanswered' && selectedIds.length > 0"
                type="danger"
                size="small"
                @click="handleBatchDismiss"
              >
                批量忽略 ({{ selectedIds.length }})
              </ElButton>
            </div>
          </div>
          <!-- 低置信表格 -->
          <ElTable v-if="reviewTab === 'unanswered'" :data="unanswered" stripe max-height="400" @selection-change="handleSelectionChange">
            <ElTableColumn type="selection" width="40" />
            <ElTableColumn prop="question" label="问题" min-width="200" show-overflow-tooltip />
            <ElTableColumn prop="topic" label="话题" width="100" />
            <ElTableColumn prop="confidence" label="置信度" width="90">
              <template #default="{ row }">
                <ElTag :type="row.confidence === 'low' ? 'danger' : 'warning'" size="small">
                  {{ row.confidence }}
                </ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn prop="created_at" label="时间" width="180">
              <template #default="{ row }">
                {{ formatTime(row.created_at) }}
              </template>
            </ElTableColumn>
            <ElTableColumn label="操作" width="100" align="center">
              <template #default="{ row }">
                <ElButton type="primary" link size="small" @click="openSupplement(row)">
                  补充答案
                </ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
          <!-- 负反馈表格 -->
          <ElTable v-if="reviewTab === 'negative'" :data="negativeFeedback" stripe max-height="400">
            <ElTableColumn prop="question" label="问题" min-width="180" show-overflow-tooltip />
            <ElTableColumn prop="topic" label="话题" width="90" />
            <ElTableColumn prop="feedback_notes" label="教师备注" min-width="150" show-overflow-tooltip />
            <ElTableColumn prop="created_at" label="时间" width="140">
              <template #default="{ row }">
                {{ formatTime(row.created_at) }}
              </template>
            </ElTableColumn>
            <ElTableColumn label="操作" width="100" align="center">
              <template #default="{ row }">
                <ElButton type="primary" link size="small" @click="openNotesDialog(row)">
                  添加备注
                </ElButton>
              </template>
            </ElTableColumn>
          </ElTable>

    <!-- 补充答案对话框 -->
    <ElDialog v-model="supplementVisible" title="补充答案" width="560px">
      <div class="mb-3">
        <div class="text-sm text-gray-500 mb-1">原始问题：</div>
        <div class="font-medium">{{ supplementTarget?.question }}</div>
      </div>
      <div class="mb-3">
        <div class="text-sm text-gray-500 mb-1">AI 回答（低置信）：</div>
        <div class="text-sm text-gray-600">{{ supplementTarget?.answer }}</div>
      </div>
      <ElInput
        v-model="supplementText"
        type="textarea"
        :rows="5"
        placeholder="输入正确的答案或补充知识点，提交后将自动入库供后续答疑引用..."
      />
      <template #footer>
        <ElButton @click="supplementVisible = false">取消</ElButton>
        <ElButton type="primary" @click="submitSupplementAnswer" :loading="supplementLoading">
          提交并入库
        </ElButton>
      </template>
    </ElDialog>

    <!-- 教师备注对话框 -->
    <ElDialog v-model="notesDialogVisible" title="添加教师备注" width="480px">
      <div class="mb-3">
        <div class="text-sm text-gray-500 mb-1">问题：</div>
        <div class="font-medium">{{ notesTarget?.question }}</div>
      </div>
      <ElInput
        v-model="notesText"
        type="textarea"
        :rows="4"
        placeholder="记录为什么这个回答不好，以及如何改进..."
      />
      <template #footer>
        <ElButton @click="notesDialogVisible = false">取消</ElButton>
        <ElButton type="primary" @click="submitNotes" :loading="notesLoading">保存备注</ElButton>
      </template>
    </ElDialog>
        </div>
      </ElCol>
    </ElRow>
  </div>
</template>

<script setup lang="ts">
  import { fetchDashboardStats, fetchUnanswered, askQuestion as askApi, uploadMaterial, submitSupplement, batchDismiss, fetchNegativeFeedback, updateFeedbackNotes } from '@/api/ai-tutor'
  import { ElMessage } from 'element-plus'
  import { renderMarkdown } from '@/utils/markdown'

  defineOptions({ name: 'AiTutorQa' })

  const stats = ref<Record<string, any>>({})
  const unanswered = ref<any[]>([])
  const negativeFeedback = ref<any[]>([])
  const reviewTab = ref<'unanswered' | 'negative'>('unanswered')
  const askQuestion = ref('')
  const askAnswer = ref('')
  const asking = ref(false)

  // ── 补充答案 ──
  const supplementVisible = ref(false)
  const supplementTarget = ref<any>(null)
  const supplementText = ref('')
  const supplementLoading = ref(false)

  function openSupplement(row: any) {
    supplementTarget.value = row
    supplementText.value = ''
    supplementVisible.value = true
  }

  async function submitSupplementAnswer() {
    if (!supplementText.value.trim()) {
      ElMessage.warning('请输入补充内容')
      return
    }
    supplementLoading.value = true
    try {
      await submitSupplement(supplementTarget.value.id, supplementText.value.trim())
      ElMessage.success('补充内容已入库，后续答疑将引用该知识点')
      supplementVisible.value = false
      loadData()
    } catch (e: any) {
      ElMessage.error(e?.message || '提交失败')
    } finally {
      supplementLoading.value = false
    }
  }

  // ── 批量审核 ──
  const selectedIds = ref<number[]>([])
  const reviewTopicFilter = ref('')
  const topicOptions = ref<string[]>([])

  function handleSelectionChange(rows: any[]) {
    selectedIds.value = rows.map((r: any) => r.id)
  }

  async function handleBatchDismiss() {
    if (selectedIds.value.length === 0) return
    try {
      const res = await batchDismiss(selectedIds.value)
      ElMessage.success(`已忽略 ${res.dismissed} 个问题`)
      selectedIds.value = []
      loadData()
    } catch (e: any) {
      ElMessage.error(e?.message || '操作失败')
    }
  }

  async function loadUnanswered() {
    const topic = reviewTopicFilter.value || undefined
    unanswered.value = await fetchUnanswered(topic)
    // 提取话题选项
    const topics = new Set(unanswered.value.map((r: any) => r.topic))
    topicOptions.value = [...topics].sort()
  }

  async function loadNegativeFeedback() {
    negativeFeedback.value = await fetchNegativeFeedback()
  }

  // ── 教师备注 ──
  const notesDialogVisible = ref(false)
  const notesTarget = ref<any>(null)
  const notesText = ref('')
  const notesLoading = ref(false)

  function openNotesDialog(row: any) {
    notesTarget.value = row
    notesText.value = row.feedback_notes || ''
    notesDialogVisible.value = true
  }

  async function submitNotes() {
    if (!notesTarget.value) return
    notesLoading.value = true
    try {
      await updateFeedbackNotes(notesTarget.value.id, notesText.value)
      ElMessage.success('备注已保存')
      notesDialogVisible.value = false
      loadNegativeFeedback()
    } catch (e: any) {
      ElMessage.error(e?.message || '保存失败')
    } finally {
      notesLoading.value = false
    }
  }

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
      const [statsData] = await Promise.all([
        fetchDashboardStats(),
        loadUnanswered()
      ])
      stats.value = statsData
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
