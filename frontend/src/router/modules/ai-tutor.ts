import { AppRouteRecord } from '@/types/router'

export const aiTutorRoutes: AppRouteRecord = {
  name: 'AiTutor',
  path: '/ai-tutor',
  component: '/index/index',
  meta: {
    title: 'AI智控',
    icon: 'ri:robot-2-line',
    roles: ['R_SUPER', 'R_ADMIN']
  },
  children: [
    {
      path: 'qa',
      name: 'AiTutorQa',
      component: '/ai-tutor/qa',
      meta: {
        title: '答疑管理',
        icon: 'ri:question-answer-line',
        keepAlive: false
      }
    },
    {
      path: 'materials',
      name: 'AiTutorMaterials',
      component: '/ai-tutor/materials',
      meta: {
        title: '资料管理',
        icon: 'ri:file-list-3-line',
        keepAlive: false
      }
    },
    {
      path: 'analytics',
      name: 'AiTutorAnalytics',
      component: '/ai-tutor/analytics',
      meta: {
        title: '学情分析',
        icon: 'ri:bar-chart-grouped-line',
        keepAlive: false
      }
    },
    {
      path: 'warnings',
      name: 'AiTutorWarnings',
      component: '/ai-tutor/warnings',
      meta: {
        title: '预警',
        icon: 'ri:alarm-warning-line',
        keepAlive: false
      }
    }
  ]
}
