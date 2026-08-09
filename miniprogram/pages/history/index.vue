<template>
  <view class="history-page">
    <view v-if="items.length === 0" class="history-empty">
      <text class="history-empty-text">暂无提问记录</text>
      <text class="history-empty-desc">去对话页面向AI智控提问吧</text>
    </view>

    <view v-for="item in items" :key="item.id" class="history-item" @tap="onTap(item)">
      <view class="history-item-top">
        <text class="history-item-question">{{ item.question }}</text>
        <text class="history-item-badge" :class="'badge-' + item.confidence">
          {{ labelForConfidence(item.confidence) }}
        </text>
      </view>
      <view class="history-item-meta">
        <text class="history-item-topic">{{ item.topic }}</text>
        <text class="history-item-time">{{ item.created_at?.slice(0, 10) }}</text>
      </view>
    </view>

    <view v-if="loading" class="history-loading">加载中...</view>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { getHistory } from '../../api/index.js'

const items = ref([])
const loading = ref(false)

const labelForConfidence = (c) => {
  switch (c) {
    case 'high': return '高置信'
    case 'medium': return '中置信'
    case 'low': return '低置信'
    default: return c
  }
}

onShow(async () => {
  loading.value = true
  try {
    const data = await getHistory()
    items.value = data || []
  } catch (err) {
    console.error('加载历史失败', err)
    uni.showToast({ title: '加载失败', icon: 'none' })
  } finally {
    loading.value = false
  }
})

const onTap = (item) => {
  uni.showModal({
    title: item.question,
    content: item.answer.length > 200 ? item.answer.slice(0, 200) + '...' : item.answer,
    showCancel: false,
    confirmText: '关闭',
  })
}
</script>

<style lang="scss" scoped>
.history-page {
  min-height: 100vh;
  background: #f5f5f5;
  padding: 16px;
}

.history-empty {
  display: flex; flex-direction: column; align-items: center;
  padding-top: 120px;
}
.history-empty-text { font-size: 16px; color: #666; }
.history-empty-desc { font-size: 13px; color: #999; margin-top: 8px; }

.history-item {
  background: #fff; border-radius: 10px; padding: 14px 16px; margin-bottom: 10px;
}
.history-item-top { display: flex; justify-content: space-between; align-items: flex-start; }
.history-item-question { font-size: 15px; color: #333; flex: 1; margin-right: 10px; }
.history-item-badge {
  font-size: 11px; padding: 2px 8px; border-radius: 10px; flex-shrink: 0;
}
.badge-high { background: #e8f5e9; color: #4caf50; }
.badge-medium { background: #fff3e0; color: #ff9800; }
.badge-low { background: #ffebee; color: #f44336; }

.history-item-meta {
  display: flex; justify-content: space-between; margin-top: 8px;
}
.history-item-topic { font-size: 12px; color: #2979ff; background: #e3f2fd; padding: 2px 8px; border-radius: 4px; }
.history-item-time { font-size: 12px; color: #999; }

.history-loading { text-align: center; padding: 20px; color: #999; }
</style>
