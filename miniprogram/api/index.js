// API 配置 — 指向 AI智控 FastAPI 后端
// 开发阶段使用本地地址，发布前在 miniprogram/manifest.json 的 mp-weixin 中配置 "urlCheck": false
// 或将 BASE_URL 改为你的生产域名（需 HTTPS + 已在微信后台配置白名单）
// #ifdef H5
const BASE_URL = 'http://localhost:8001'
// #endif
// #ifndef H5
const BASE_URL = 'https://your-domain.com'
// #endif

const request = async (url, options = {}) => {
  const token = uni.getStorageSync('token')
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }

  const res = await uni.request({
    url: BASE_URL + url,
    method: options.method || 'GET',
    data: options.data,
    header: headers,
  })
  const body = res.data
  if (body && body.code !== undefined) {
    if (body.code === 200) return body.data
    throw new Error(body.msg || '请求失败')
  }
  return body
}

// 提问
export const ask = (question, userId, threadId) =>
  request('/api/v1/ask', {
    method: 'POST',
    data: {
      question: question,
      user_id: userId || 'miniprogram-user',
      ...(threadId ? { thread_id: threadId } : {}),
    },
  })

// 历史记录
export const getHistory = (page = 1, pageSize = 20) =>
  request(`/api/v1/history?page=${page}&page_size=${pageSize}`)

// 反馈
export const submitFeedback = (questionId, useful) =>
  request('/api/v1/feedback', {
    method: 'POST',
    data: { question_id: questionId, useful: useful },
  })

// 小程序登录
export const miniprogramLogin = (code) =>
  request('/api/v1/miniprogram/auth', {
    method: 'POST',
    data: { code: code },
  })

// 用户统计（我的页面）
export const getUserStats = () =>
  request('/api/v1/user/stats')

// 学习打卡数据
export const getUserStreak = () =>
  request('/api/v1/user/streak')

// 个性化问题推荐
export const getSuggestions = () =>
  request('/api/v1/suggestions')
