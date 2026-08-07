<template>
  <view class="chat-page">
    <!-- 自定义导航栏 -->
    <view class="chat-navbar" :style="{ paddingTop: statusBarHeight + 'px' }">
      <view class="chat-navbar-content">
        <text class="chat-navbar-title">AI智控答疑</text>
        <text class="chat-navbar-subtitle">《自动控制原理》</text>
      </view>
    </view>

    <!-- 消息列表 -->
    <scroll-view
      class="chat-messages"
      scroll-y
      :scroll-top="scrollTop"
      :style="{ top: navbarHeight + 'px' }"
      @scrolltoupper="onScrollToUpper"
    >
      <view v-if="messages.length === 0" class="chat-empty">
        <text class="chat-empty-icon">📚</text>
        <text class="chat-empty-title">自动控制原理答疑助手</text>
        <text class="chat-empty-desc">试试这些问题：</text>
        <view class="chat-examples">
          <view
            v-for="(q, idx) in exampleQuestions"
            :key="idx"
            class="chat-example-item"
            @tap="sendExample(q.question)"
          >
            <text class="chat-example-text">{{ q.question }}</text>
            <text v-if="q.reason && q.reason !== '推荐'" class="chat-example-reason">{{ q.reason }}</text>
          </view>
        </view>
      </view>

      <view v-for="(msg, idx) in messages" :key="idx" class="chat-message-wrap">
        <!-- AI 消息 -->
        <view v-if="msg.role === 'ai'" class="chat-message-ai">
          <view class="chat-avatar-ai">AI</view>
          <view class="chat-bubble-ai">
            <!-- 低置信警告 -->
            <view v-if="msg.confidence === 'low' && !msg.answeredFromMaterials" class="chat-warning">
              <text class="chat-warning-text">⚠ 此回答非来自课程资料，请与老师确认</text>
            </view>
            <rich-text v-if="msg.html" :nodes="msg.html"></rich-text>
            <text v-else>{{ msg.content }}</text>
            <!-- 参考来源 -->
            <view v-if="msg.sources && msg.sources.length > 0" class="chat-sources">
              <view class="chat-sources-toggle" @tap="msg.showSources = !msg.showSources">
                <text class="chat-sources-label">📚 参考来源 ({{ msg.sources.length }})</text>
                <text class="chat-sources-arrow">{{ msg.showSources ? '▲' : '▼' }}</text>
              </view>
              <view v-if="msg.showSources" class="chat-sources-list">
                <view v-for="(src, si) in msg.sources" :key="si" class="chat-source-item">
                  <text class="chat-source-file">{{ src.source_file }}</text>
                  <text v-if="src.locator" class="chat-source-locator">{{ src.locator }}</text>
                  <text v-if="src.title" class="chat-source-title">{{ src.title }}</text>
                </view>
              </view>
            </view>
            <!-- 相似问题推荐 -->
            <view v-if="msg.similarQuestions && msg.similarQuestions.length > 0" class="chat-similar">
              <text class="chat-similar-label">💡 其他同学还问了：</text>
              <view
                v-for="(sq, si) in msg.similarQuestions"
                :key="si"
                class="chat-similar-item"
                @tap="sendExample(sq.question)"
              >
                <text class="chat-similar-text">{{ sq.question }}</text>
                <text class="chat-similar-topic">{{ sq.topic }}</text>
              </view>
            </view>
            <!-- 反馈按钮 -->
            <view v-if="msg.questionId && msg.showFeedback" class="chat-feedback">
              <text class="chat-feedback-hint">这个回答对你有帮助吗？</text>
              <view class="chat-feedback-btns">
                <view
                  class="chat-feedback-btn"
                  :class="{ 'chat-feedback-active': msg.feedback === 'useful' }"
                  @tap="onFeedback(msg, true)"
                >
                  👍 有用
                </view>
                <view
                  class="chat-feedback-btn"
                  :class="{ 'chat-feedback-active': msg.feedback === 'not_useful' }"
                  @tap="onFeedback(msg, false)"
                >
                  👎 没用
                </view>
              </view>
            </view>
          </view>
        </view>
        <!-- 用户消息 -->
        <view v-else class="chat-message-user">
          <view class="chat-bubble-user">{{ msg.content }}</view>
        </view>
      </view>

      <!-- 加载中 -->
      <view v-if="loading" class="chat-loading">
        <view class="chat-loading-dots">
          <view class="dot"></view>
          <view class="dot"></view>
          <view class="dot"></view>
        </view>
      </view>
    </scroll-view>

    <!-- 底部输入区 -->
    <view class="chat-input-bar" :style="{ bottom: keyboardHeight + 'px' }">
      <input
        class="chat-input"
        v-model="inputText"
        placeholder="输入自动控制原理问题..."
        confirm-type="send"
        :adjust-position="false"
        @confirm="onSend"
        @focus="onFocus"
        @blur="onBlur"
      />
      <button
        class="chat-send-btn"
        :disabled="!inputText.trim() || loading"
        @tap="onSend"
      >
        发送
      </button>
    </view>
  </view>
</template>

<script setup>
import { ref, computed } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { ask, submitFeedback, getSuggestions } from '../../api/index.js'
import { wxLogin } from '../../utils/auth.js'

const statusBarHeight = ref(20)
const navbarHeight = computed(() => statusBarHeight.value + 44)
const keyboardHeight = ref(0)

const messages = ref([])
const inputText = ref('')
const loading = ref(false)
const scrollTop = ref(0)
const THREAD_STORAGE_KEY = 'ai_tutor_thread_id'
const storedThreadId = uni.getStorageSync(THREAD_STORAGE_KEY)
const threadId = ref(storedThreadId || `mini:${Date.now()}:${Math.random().toString(36).slice(2)}`)
if (!storedThreadId) {
  uni.setStorageSync(THREAD_STORAGE_KEY, threadId.value)
}

// 个性化推荐（默认值，加载后替换）
const exampleQuestions = ref([
  { question: '根轨迹是什么？', reason: '推荐' },
  { question: '如何判断系统稳定性？', reason: '推荐' },
  { question: 'PID控制器各参数的作用？', reason: '推荐' },
  { question: '什么是频率响应？', reason: '推荐' },
])

// 初始化
uni.getSystemInfo({
  success: (info) => {
    statusBarHeight.value = info.statusBarHeight || 20
  },
})

// 自动登录并加载推荐
wxLogin().then(() => {
  loadSuggestions()
}).catch(() => {})

const loadSuggestions = async () => {
  try {
    const data = await getSuggestions()
    if (data && data.length > 0) {
      exampleQuestions.value = data
    }
  } catch (e) {
    // 使用默认推荐
  }
}

// 滚动到底部
const scrollToBottom = () => {
  scrollTop.value = Date.now()
}

// 发送消息
const onSend = async () => {
  const text = inputText.value.trim()
  if (!text || loading.value) return

  messages.value.push({ role: 'user', content: text })
  inputText.value = ''
  loading.value = true
  scrollToBottom()

  try {
    const data = await ask(text, undefined, threadId.value)
    if (data.thread_id && data.thread_id !== threadId.value) {
      threadId.value = data.thread_id
      uni.setStorageSync(THREAD_STORAGE_KEY, threadId.value)
    }
    const answer = data.answer || '抱歉，暂时无法回答这个问题。'
    const questionId = data.question_id
    const confidence = data.confidence || 'low'
    const answeredFromMaterials = data.answered_from_materials || false
    const sources = data.sources || []
    const similarQuestions = data.similar_questions || []

    messages.value.push({
      role: 'ai',
      content: answer,
      html: formatText(answer),
      questionId: questionId,
      showFeedback: true,
      confidence: confidence,
      answeredFromMaterials: answeredFromMaterials,
      sources: sources,
      showSources: false,
      similarQuestions: similarQuestions,
    })
  } catch (err) {
    messages.value.push({
      role: 'ai',
      content: '网络错误，请重试。',
    })
  } finally {
    loading.value = false
    scrollToBottom()
  }
}

// 点击示例问题
const sendExample = (question) => {
  inputText.value = question
  onSend()
}

// 反馈
const onFeedback = async (msg, useful) => {
  if (msg.feedback) return
  if (msg.questionId) {
    try {
      await submitFeedback(msg.questionId, useful)
      msg.feedback = useful ? 'useful' : 'not_useful'
    } catch (err) {
      console.error('反馈失败', err)
    }
  }
}

// 键盘事件
const onFocus = (e) => {
  keyboardHeight.value = (e.detail && e.detail.height) || 300
  scrollToBottom()
}
const onBlur = () => {
  keyboardHeight.value = 0
}

const onScrollToUpper = () => {}

// 文本格式化（Markdown + LaTeX → rich-text HTML）
const formatText = (text) => {
  let html = text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')

  // LaTeX 公式预处理：转换常见控制理论符号
  const convertLatex = (formula) => {
    let f = formula
    // \frac{a}{b} → a/b
    f = f.replace(/\\frac\{([^{}]+)\}\{([^{}]+)\}/g, '($1)/($2)')
    // \frac ab → a/b
    f = f.replace(/\\frac\s+(\S)\s+(\S)/g, '$1/$2')
    // 上标 ^{...} 或 ^x
    f = f.replace(/\^\{([^{}]+)\}/g, '<sup>$1</sup>')
    f = f.replace(/\^(\w)/g, '<sup>$1</sup>')
    // 下标 _{...} 或 _x
    f = f.replace(/_\{([^{}]+)\}/g, '<sub>$1</sub>')
    f = f.replace(/_(\w)/g, '<sub>$1</sub>')
    // \sqrt{x} → √(x)
    f = f.replace(/\\sqrt\{([^{}]+)\}/g, '√($1)')
    // \cdot → ·
    f = f.replace(/\\cdot/g, '·')
    // \times → ×
    f = f.replace(/\\times/g, '×')
    // \leq \geq \neq
    f = f.replace(/\\leq/g, '≤')
    f = f.replace(/\\geq/g, '≥')
    f = f.replace(/\\neq/g, '≠')
    // \rightarrow → →
    f = f.replace(/\\rightarrow/g, '→')
    // \leftarrow → ←
    f = f.replace(/\\leftarrow/g, '←')
    // 希腊字母
    const greek = {
      '\\alpha': 'α', '\\beta': 'β', '\\gamma': 'γ', '\\delta': 'δ',
      '\\epsilon': 'ε', '\\zeta': 'ζ', '\\eta': 'η', '\\theta': 'θ',
      '\\lambda': 'λ', '\\mu': 'μ', '\\omega': 'ω', '\\pi': 'π',
      '\\sigma': 'σ', '\\tau': 'τ', '\\phi': 'φ', '\\psi': 'ψ',
      '\\Delta': 'Δ', '\\Theta': 'Θ', '\\Omega': 'Ω', '\\Phi': 'Φ',
    }
    for (const [k, v] of Object.entries(greek)) {
      f = f.replace(new RegExp(k.replace(/\\/g, '\\\\'), 'g'), v)
    }
    // \left \right 去掉
    f = f.replace(/\\left|\\right/g, '')
    // \text{...} → ...
    f = f.replace(/\\text\{([^{}]+)\}/g, '$1')
    // 去掉剩余反斜杠命令
    f = f.replace(/\\[a-zA-Z]+/g, '')
    return f
  }

  // 块级公式 $$...$$
  html = html.replace(/\$\$([\s\S]+?)\$\$/g, (_, formula) => {
    return `<div style="background:#f0f4f8;padding:10px 14px;margin:8px 0;border-radius:8px;font-size:14px;line-height:1.6;word-break:break-all;border-left:3px solid #2979ff;">${convertLatex(formula)}</div>`
  })
  // 行内公式 $...$
  html = html.replace(/\$([^$]+?)\$/g, (_, formula) => {
    return `<span style="background:#f0f4f8;padding:2px 6px;border-radius:4px;font-size:13px;color:#1a1a1a;">${convertLatex(formula)}</span>`
  })

  // 标题
  html = html.replace(/^####\s+(.+)$/gm, '<div style="font-weight:600;font-size:14px;margin:10px 0 4px;">$1</div>')
  html = html.replace(/^###\s+(.+)$/gm, '<div style="font-weight:600;font-size:15px;margin:12px 0 6px;">$1</div>')
  html = html.replace(/^##\s+(.+)$/gm, '<div style="font-weight:600;font-size:16px;margin:14px 0 6px;">$1</div>')

  // 加粗 / 斜体
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
  html = html.replace(/(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)/g, '<em>$1</em>')

  // 行内代码
  html = html.replace(/`([^`]+)`/g, '<span style="background:#f0f4f8;padding:1px 4px;border-radius:3px;font-family:monospace;font-size:13px;">$1</span>')

  // 无序列表
  html = html.replace(/^[-·]\s+(.+)$/gm, '<div style="padding-left:16px;">• $1</div>')

  // 有序列表
  html = html.replace(/^\d+\.\s+(.+)$/gm, '<div style="padding-left:16px;">$1</div>')

  // 引用
  html = html.replace(/^&gt;\s?(.+)$/gm, '<div style="border-left:3px solid #ccc;padding-left:10px;color:#666;margin:4px 0;">$1</div>')

  // 分割线
  html = html.replace(/^[-*_]{3,}\s*$/gm, '<div style="border-top:1px solid #e0e0e0;margin:8px 0;"></div>')

  // 步骤折叠（以"解："或"步骤"开头的段落标记为可折叠）
  html = html.replace(/(解[：:].+?)(?=\n\n|\n#|$)/gs, '<details style="margin:8px 0;"><summary style="cursor:pointer;color:#2979ff;font-weight:500;">点击展开详细解答</summary><div style="padding:8px 0;">$1</div></details>')

  // 换行
  html = html.replace(/\n/g, '<br/>')
  html = html.replace(/(<br\/>){3,}/g, '<br/><br/>')

  return html
}
</script>

<style lang="scss" scoped>
.chat-page {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: #ededed;
}

.chat-navbar {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 100;
  background: #fff;
  border-bottom: 1px solid #e5e5e5;
}
.chat-navbar-content {
  height: 44px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}
.chat-navbar-title {
  font-size: 17px;
  font-weight: 600;
  color: #333;
}
.chat-navbar-subtitle {
  font-size: 11px;
  color: #999;
}

.chat-messages {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 56px;
  overflow-y: auto;
  padding: 16px;
}

.chat-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding-top: 80px;
}
.chat-empty-icon { font-size: 48px; margin-bottom: 16px; }
.chat-empty-title { font-size: 18px; font-weight: 600; color: #333; margin-bottom: 8px; }
.chat-empty-desc { font-size: 14px; color: #999; margin-bottom: 16px; }
.chat-examples { display: flex; flex-wrap: wrap; justify-content: center; gap: 10px; }
.chat-example-item {
  background: #fff;
  padding: 10px 16px;
  border-radius: 20px;
  font-size: 13px;
  color: #2979ff;
  border: 1px solid #2979ff33;
  display: flex;
  align-items: center;
  gap: 6px;
}
.chat-example-text { flex: 1; }
.chat-example-reason {
  font-size: 10px;
  color: #999;
  background: #f5f5f5;
  padding: 2px 6px;
  border-radius: 8px;
}

.chat-message-wrap { margin-bottom: 16px; }

// AI 消息
.chat-message-ai { display: flex; align-items: flex-start; }
.chat-avatar-ai {
  width: 36px; height: 36px; border-radius: 4px;
  background: #2979ff; color: #fff; font-size: 12px;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0; margin-right: 10px;
}
.chat-bubble-ai {
  background: #fff; border-radius: 4px 12px 12px 12px;
  padding: 12px 14px; max-width: 75%; font-size: 15px;
  line-height: 1.6; word-break: break-all;
}

// 用户消息
.chat-message-user { display: flex; justify-content: flex-end; }
.chat-bubble-user {
  background: #2979ff; color: #fff; border-radius: 12px 4px 12px 12px;
  padding: 12px 14px; max-width: 75%; font-size: 15px;
  line-height: 1.6; word-break: break-all;
}

// 反馈
.chat-feedback { margin-top: 10px; padding-top: 10px; border-top: 1px solid #eee; }
.chat-feedback-hint { font-size: 12px; color: #999; display: block; margin-bottom: 8px; }
.chat-feedback-btns { display: flex; gap: 12px; }
.chat-feedback-btn {
  font-size: 13px; padding: 6px 14px; border-radius: 16px;
  background: #f5f5f5; color: #666;
}
.chat-feedback-active { background: #e3f2fd; color: #2979ff; }

// 低置信警告
.chat-warning {
  background: #fff3e0; padding: 8px 12px; border-radius: 8px;
  margin-bottom: 8px; border-left: 3px solid #ff9800;
}
.chat-warning-text { font-size: 12px; color: #e65100; }

// 参考来源
.chat-sources { margin-top: 10px; padding-top: 8px; border-top: 1px dashed #e0e0e0; }
.chat-sources-toggle {
  display: flex; align-items: center; justify-content: space-between;
  padding: 4px 0; cursor: pointer;
}
.chat-sources-label { font-size: 12px; color: #666; font-weight: 500; }
.chat-sources-arrow { font-size: 10px; color: #999; }
.chat-sources-list { margin-top: 6px; }
.chat-source-item {
  display: flex; flex-wrap: wrap; gap: 6px; align-items: center;
  padding: 4px 8px; background: #f8f9fa; border-radius: 6px; margin-bottom: 4px;
}
.chat-source-file { font-size: 11px; color: #2979ff; font-weight: 500; }
.chat-source-locator { font-size: 11px; color: #999; }
.chat-source-title { font-size: 11px; color: #666; }

// 相似问题推荐
.chat-similar { margin-top: 10px; padding-top: 8px; border-top: 1px dashed #e0e0e0; }
.chat-similar-label { font-size: 12px; color: #666; font-weight: 500; display: block; margin-bottom: 6px; }
.chat-similar-item {
  display: flex; justify-content: space-between; align-items: center;
  padding: 6px 10px; background: #f0f7ff; border-radius: 8px; margin-bottom: 4px;
}
.chat-similar-text { font-size: 12px; color: #2979ff; flex: 1; }
.chat-similar-topic { font-size: 10px; color: #999; margin-left: 8px; }

// Loading
.chat-loading { display: flex; justify-content: flex-start; padding-left: 56px; }
.chat-loading-dots { display: flex; gap: 4px; }
.chat-loading-dots .dot {
  width: 8px; height: 8px; border-radius: 50%; background: #999;
  animation: bounce 0.6s infinite alternate;
}
.chat-loading-dots .dot:nth-child(2) { animation-delay: 0.2s; }
.chat-loading-dots .dot:nth-child(3) { animation-delay: 0.4s; }

@keyframes bounce {
  from { transform: translateY(0); opacity: 0.5; }
  to { transform: translateY(-6px); opacity: 1; }
}

// 输入栏
.chat-input-bar {
  position: fixed; bottom: 0; left: 0; right: 0;
  display: flex; align-items: center; padding: 8px 12px;
  background: #f7f7f7; border-top: 1px solid #e0e0e0;
}
.chat-input {
  flex: 1; height: 36px; padding: 0 12px;
  background: #fff; border-radius: 18px; border: 1px solid #ddd;
  font-size: 15px;
}
.chat-send-btn {
  margin-left: 8px; height: 36px; padding: 0 16px;
  background: #2979ff; color: #fff; border-radius: 18px;
  font-size: 14px; border: none; line-height: 36px;
}
.chat-send-btn[disabled] { background: #ccc; }
</style>
