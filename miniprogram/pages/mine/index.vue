<template>
  <view class="mine-page">
    <!-- 用户头像区 -->
    <view class="mine-header">
      <view class="mine-avatar">
        <text class="mine-avatar-text">AI</text>
      </view>
      <text class="mine-name">AI智控学生</text>
      <text class="mine-desc">《自动控制原理》答疑助手</text>
    </view>

    <!-- 统计 -->
    <view class="mine-stats">
      <view class="mine-stat-item">
        <text class="mine-stat-num">{{ stats.totalQuestions }}</text>
        <text class="mine-stat-label">提问总数</text>
      </view>
      <view class="mine-stat-item">
        <text class="mine-stat-num">{{ stats.usefulFeedback }}</text>
        <text class="mine-stat-label">有用反馈</text>
      </view>
      <view class="mine-stat-item">
        <text class="mine-stat-num">{{ stats.topTopic || '-' }}</text>
        <text class="mine-stat-label">常问话题</text>
      </view>
    </view>

    <!-- 学习打卡 -->
    <view class="mine-streak">
      <view class="streak-header">
        <text class="streak-title">🔥 学习打卡</text>
      </view>
      <view class="streak-grid">
        <view class="streak-item">
          <text class="streak-num">{{ streak.currentStreak }}</text>
          <text class="streak-label">连续天数</text>
        </view>
        <view class="streak-item">
          <text class="streak-num">{{ streak.totalActiveDays }}</text>
          <text class="streak-label">活跃天数</text>
        </view>
        <view class="streak-item">
          <text class="streak-num">{{ streak.thisWeekQuestions }}</text>
          <text class="streak-label">本周提问</text>
        </view>
        <view class="streak-item">
          <text class="streak-num">{{ streak.thisWeekTopics }}</text>
          <text class="streak-label">本周话题</text>
        </view>
      </view>
    </view>

    <!-- 功能列表 -->
    <view class="mine-menu">
      <view class="mine-menu-item" @tap="onClearCache">
        <text class="mine-menu-text">清除缓存</text>
        <text class="mine-menu-arrow">›</text>
      </view>
      <view class="mine-menu-item" @tap="onAbout">
        <text class="mine-menu-text">关于AI智控</text>
        <text class="mine-menu-arrow">›</text>
      </view>
    </view>

    <view class="mine-footer">
      <text class="mine-version">AI智控 v0.3.0</text>
    </view>
  </view>
</template>

<script setup>
import { reactive } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { getUserStats, getUserStreak } from '@/api/index'

const stats = reactive({
  totalQuestions: 0,
  usefulFeedback: 0,
  topTopic: '',
})

const streak = reactive({
  currentStreak: 0,
  totalActiveDays: 0,
  thisWeekQuestions: 0,
  thisWeekTopics: 0,
})

onShow(async () => {
  try {
    const [statsData, streakData] = await Promise.all([
      getUserStats().catch(() => null),
      getUserStreak().catch(() => null),
    ])
    if (statsData) {
      stats.totalQuestions = statsData.total_questions ?? 0
      stats.usefulFeedback = statsData.useful_feedback ?? 0
      stats.topTopic = statsData.top_topic ?? ''
    }
    if (streakData) {
      streak.currentStreak = streakData.current_streak ?? 0
      streak.totalActiveDays = streakData.total_active_days ?? 0
      streak.thisWeekQuestions = streakData.this_week_questions ?? 0
      streak.thisWeekTopics = streakData.this_week_topics ?? 0
    }
  } catch (e) {
    console.warn('加载用户数据失败', e)
  }
})

const onClearCache = () => {
  uni.showModal({
    title: '清除缓存',
    content: '清除后需要重新登录，确定继续？',
    success: (res) => {
      if (res.confirm) {
        // 保留登录 token，清除其他缓存
        const token = uni.getStorageSync('token')
        uni.clearStorageSync()
        if (token) uni.setStorageSync('token', token)
        uni.showToast({ title: '已清除', icon: 'success' })
      }
    },
  })
}

const onAbout = () => {
  uni.showModal({
    title: 'AI智控',
    content: '《自动控制原理》AI答疑助手\n\n基于课程资料库，结合大语言模型为学生提供智能答疑服务。',
    showCancel: false,
    confirmText: '知道了',
  })
}
</script>

<style lang="scss" scoped>
.mine-page {
  min-height: 100vh;
  background: #f5f5f5;
}

.mine-header {
  display: flex; flex-direction: column; align-items: center;
  padding: 40px 0 30px; background: #fff;
}
.mine-avatar {
  width: 64px; height: 64px; border-radius: 12px;
  background: linear-gradient(135deg, #2979ff, #5c6bc0);
  display: flex; align-items: center; justify-content: center; margin-bottom: 12px;
}
.mine-avatar-text { color: #fff; font-size: 22px; font-weight: 600; }
.mine-name { font-size: 18px; font-weight: 600; color: #333; }
.mine-desc { font-size: 13px; color: #999; margin-top: 4px; }

.mine-stats {
  display: flex; background: #fff; margin-top: 12px; padding: 20px 0;
}
.mine-stat-item {
  flex: 1; display: flex; flex-direction: column; align-items: center;
}
.mine-stat-num { font-size: 20px; font-weight: 600; color: #2979ff; }
.mine-stat-label { font-size: 12px; color: #999; margin-top: 4px; }

.mine-streak {
  background: #fff; margin-top: 12px; padding: 16px;
}
.streak-header {
  margin-bottom: 12px;
}
.streak-title {
  font-size: 16px; font-weight: 600; color: #333;
}
.streak-grid {
  display: flex; justify-content: space-between;
}
.streak-item {
  flex: 1; display: flex; flex-direction: column; align-items: center;
  padding: 10px 0;
}
.streak-num {
  font-size: 24px; font-weight: 700; color: #ff6b35;
}
.streak-label {
  font-size: 12px; color: #999; margin-top: 4px;
}

.mine-menu { margin-top: 12px; background: #fff; }
.mine-menu-item {
  display: flex; justify-content: space-between; align-items: center;
  padding: 16px; border-bottom: 1px solid #f5f5f5;
}
.mine-menu-text { font-size: 15px; color: #333; }
.mine-menu-arrow { font-size: 18px; color: #ccc; }

.mine-footer { text-align: center; padding: 30px 0; }
.mine-version { font-size: 12px; color: #ccc; }
</style>
