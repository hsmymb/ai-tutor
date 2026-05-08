<template>
  <div class="art-full-height">
    <!-- Header Row -->
    <div class="art-card flex items-center justify-between mb-4">
      <h2 class="text-lg font-semibold">资料管理</h2>
      <ElUpload
        drag
        :http-request="handleUpload"
        :show-file-list="false"
        accept=".pdf,.doc,.docx,.txt,.md"
      >
        <ElButton type="primary">上传资料</ElButton>
        <template #tip>
          <div class="el-upload__tip">支持 PDF、Word、TXT、Markdown 格式</div>
        </template>
      </ElUpload>
    </div>

    <!-- Materials Table -->
    <div class="art-card">
      <ElTable :data="tableData" stripe v-loading="loading">
        <ElTableColumn prop="id" label="ID" width="80" />
        <ElTableColumn prop="name" label="名称" min-width="160" />
        <ElTableColumn prop="source_file" label="文件" min-width="200" />
        <ElTableColumn prop="type" label="类型" width="120" />
        <ElTableColumn prop="chunk_count" label="切片数" width="100" />
        <ElTableColumn label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <ElButton type="primary" link @click="openChunksDialog(row)">查看切片</ElButton>
            <ElPopconfirm
              title="确定要删除该资料吗？"
              confirm-button-text="确定"
              cancel-button-text="取消"
              @confirm="handleDelete(row)"
            >
              <template #reference>
                <ElButton type="danger" link>删除</ElButton>
              </template>
            </ElPopconfirm>
          </template>
        </ElTableColumn>
      </ElTable>
    </div>

    <!-- Chunks Dialog -->
    <ElDialog v-model="chunksDialogVisible" title="切片详情" width="800px" destroy-on-close>
      <ElTable :data="chunksData" stripe v-loading="chunksLoading" max-height="500">
        <ElTableColumn prop="id" label="ID" width="80" />
        <ElTableColumn prop="title" label="标题" min-width="140" />
        <ElTableColumn prop="topic" label="话题" width="120" />
        <ElTableColumn prop="source_file" label="来源" min-width="140" />
        <ElTableColumn prop="locator" label="位置" width="100" />
        <ElTableColumn prop="text" label="内容" min-width="200">
          <template #default="{ row }">
            {{ row.text?.length > 80 ? row.text.slice(0, 80) + '...' : row.text }}
          </template>
        </ElTableColumn>
      </ElTable>
    </ElDialog>
  </div>
</template>

<script setup lang="ts">
  import { fetchMaterials, fetchMaterialChunks, deleteMaterial } from '@/api/ai-tutor'
  import type { UploadRequestOptions } from 'element-plus'

  defineOptions({ name: 'AiTutorMaterials' })

  interface Material {
    id: number
    name: string
    source_file: string
    type: string
    chunk_count: number
    created_at: string
  }

  interface Chunk {
    id: number
    title: string
    topic: string
    source_file: string
    locator: string
    text: string
  }

  const loading = ref(false)
  const tableData = ref<Material[]>([])

  const chunksDialogVisible = ref(false)
  const chunksLoading = ref(false)
  const chunksData = ref<Chunk[]>([])

  async function loadData() {
    loading.value = true
    try {
      const res = await fetchMaterials()
      tableData.value = res
    } catch {
      ElMessage.error('获取资料列表失败')
    } finally {
      loading.value = false
    }
  }

  async function openChunksDialog(row: Material) {
    chunksDialogVisible.value = true
    chunksLoading.value = true
    try {
      const res = await fetchMaterialChunks(row.id)
      chunksData.value = res
    } catch {
      ElMessage.error('获取切片列表失败')
    } finally {
      chunksLoading.value = false
    }
  }

  async function handleDelete(row: Material) {
    try {
      await deleteMaterial(row.id)
      ElMessage.success('删除成功')
      loadData()
    } catch {
      ElMessage.error('删除失败')
    }
  }

  async function handleUpload(options: UploadRequestOptions) {
    const { file } = options
    try {
      const resp = await fetch('/api/v1/materials', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-Filename': encodeURIComponent(file.name),
          'Authorization': localStorage.getItem('user') ? JSON.parse(localStorage.getItem('user')!).accessToken : ''
        },
        body: file
      })
      if (!resp.ok) throw new Error('Upload failed')
      ElMessage.success('上传成功')
      loadData()
    } catch {
      ElMessage.error('上传失败')
    }
  }

  onMounted(() => {
    loadData()
  })
</script>

<style scoped>
  @reference '@styles/core/tailwind.css';
  .art-card {
    @apply p-5;
  }
</style>
