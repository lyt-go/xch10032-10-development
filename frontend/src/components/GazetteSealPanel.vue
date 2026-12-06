<template>
  <section class="wf-panel" data-testid="gazette-seal-panel">
    <header class="wf-head">
      <div>
        <h3>公报签章采用与凭据核对</h3>
        <p>水资源公报完成编制时消费流域调查复核签章：核验东江实际代审范围、记录进入本期的报告号；同一调查报告在同一期公报只可采用一份现行签章。采用凭据固化签章快照，刷新或重开旧公报仍能出示原签章。</p>
      </div>
      <button class="btn" type="button" data-testid="gazette-panel-refresh" @click="reloadAll">刷新</button>
    </header>

    <p v-if="banner.text" class="wf-banner" :class="banner.ok ? 'ok' : 'bad'" data-testid="gazette-banner">{{ banner.text }}</p>

    <div class="wf-block">
      <div class="gazette-bar">
        <label class="wf-field gazette-select-field"><span>选择公报档案</span>
          <select v-model="gazetteId" data-testid="gazette-select" @change="loadCredentials">
            <option v-for="g in gazettes" :key="g.id" :value="g.id">
              #{{ g.id }}｜{{ g.公报年份 }}年度｜{{ g.公报范围 }}｜{{ g.status }}
            </option>
          </select>
        </label>
        <div class="gazette-create">
          <span class="wf-muted">没有本期公报？快速登记：</span>
          <input v-model="newGazette.公报年份" data-testid="gazette-year" placeholder="2026" />
          <input v-model="newGazette.公报范围" data-testid="gazette-range" placeholder="珠江流域" />
          <input v-model="newGazette.编制人" data-testid="gazette-editor" placeholder="编制人" />
          <button class="btn" type="button" data-testid="gazette-create" :disabled="busy === 'gazette'" @click="createGazette">
            {{ busy === 'gazette' ? '登记中…' : '登记公报' }}
          </button>
        </div>
      </div>
      <p v-if="currentGazette" class="gazette-meta">
        当前公报：{{ currentGazette.公报年份 }}年度 {{ currentGazette.公报范围 }}
        （状态 {{ currentGazette.status }}，编制人 {{ currentGazette.编制人 || '—' }}）
        <template v-if="enteredReportNos.length">
          ｜进入本期报告号：
          <span v-for="no in enteredReportNos" :key="no" class="tag tag-ok" style="margin-right:4px">{{ no }}</span>
        </template>
      </p>
    </div>

    <div class="wf-grid">
      <div class="wf-card">
        <h4>确认采用现行复核签章</h4>
        <div class="wf-field"><span>采用人（公报编制人）</span>
          <input v-model="adoptForm.采用人" data-testid="adopt-editor" :placeholder="String(currentGazette?.编制人 || '编制人')" />
        </div>
        <div class="wf-field"><span>勾选本期采用的现行签章（东江代审签章由接班人出具）</span>
          <div class="wf-checks" data-testid="adopt-seal-options">
            <label v-for="s in currentSeals" :key="s.id" class="wf-check">
              <input type="checkbox" :value="s.id" v-model="selectedSealIds" :data-testid="`adopt-seal-${s.id}`" />
              <span>
                {{ s.签章号 }}｜{{ s.报告号 || `报告#${s.报告id}` }}｜签章人 {{ s.签章人 }}
                <span class="tag" :class="s.代审 ? 'tag-proxy' : 'tag-original'">{{ s.代审 ? `代审：${fmtList(s.实际代审范围)}` : '原经办人' }}</span>
              </span>
            </label>
            <p v-if="!currentSeals.length" class="wf-empty">暂无「现行」签章；请先在流域调查工作台出具复核签章</p>
          </div>
        </div>
        <label class="wf-field"><span>或直接按报告号采用（逗号分隔，自动取该报告唯一现行签章）</span>
          <input v-model="adoptForm.报告号" data-testid="adopt-report-nos" placeholder="DC-DJ-2026-009" />
        </label>
        <button class="btn primary" type="button" data-testid="adopt-submit" :disabled="busy === 'adopt' || gazetteId == null" @click="adopt">
          {{ busy === 'adopt' ? '核验并消费中…' : '确认采用 · 完成编制' }}
        </button>

        <h5 class="wf-sub">采用后范围核对（移交东江 / 留存西江）</h5>
        <div class="table-scroll">
          <table class="data-table">
            <thead><tr><th>报告号</th><th>当前经办人</th><th>审理归属</th><th>签章号</th><th>本期采用</th><th>代审核验</th></tr></thead>
            <tbody data-testid="scope-audit-table">
              <tr v-for="a in scopeAudit" :key="`${a.报告id}-${a.报告号}`" :data-testid="`scope-row-${a.报告id}`">
                <td>{{ a.报告号 || `报告#${a.报告id}` }}</td>
                <td>{{ a.当前经办人 }}</td>
                <td><span class="tag" :class="a.审理归属 === '代审' ? 'tag-proxy' : 'tag-original'">{{ a.审理归属 }}</span></td>
                <td>{{ a.签章号 || '—' }}</td>
                <td><span class="tag" :class="a.本期采用 ? 'tag-ok' : 'tag-bad'">{{ a.本期采用 ? '已采用' : '未采用' }}</span></td>
                <td class="audit-cell">{{ a.代审核验 }}</td>
              </tr>
              <tr v-if="!scopeAudit.length"><td colspan="6" class="empty-state">执行采用后显示范围核对</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="wf-card">
        <h4>本公报签章采用凭据（刷新重开仍可核对原签章）</h4>
        <div class="table-scroll">
          <table class="data-table">
            <thead><tr><th>采用编号</th><th>报告号</th><th>签章号 / 签章人</th><th>代审</th><th>采用时间</th><th>摘要</th></tr></thead>
            <tbody data-testid="credential-list">
              <tr v-for="c in credentials" :key="c.id" :data-testid="`credential-${c.id}`">
                <td>{{ c.采用编号 }}</td>
                <td>{{ c.报告号 }}</td>
                <td>{{ c.签章号 }}<br /><span class="wf-muted">{{ c.签章人 }}</span></td>
                <td>{{ c.代审 ? `是（${c.回执号}）` : '否' }}</td>
                <td>{{ c.采用时间 }}</td>
                <td>
                  <button class="link" type="button" :data-testid="`credential-verify-${c.id}`" @click="verify(c)">核对摘要</button>
                  <span v-if="verifyState[c.id] === true" class="tag tag-ok">摘要一致</span>
                  <span v-else-if="verifyState[c.id] === false" class="tag tag-bad">摘要不符</span>
                </td>
              </tr>
              <tr v-if="!credentials.length"><td colspan="6" class="empty-state">该公报尚未采用调查复核签章</td></tr>
            </tbody>
          </table>
        </div>
        <p v-if="verifyDetail" class="wf-muted verify-detail" data-testid="credential-verify-detail">{{ verifyDetail }}</p>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { createEntry, listEntries } from '@/api/backend-service'
import { surveyFlowApi } from '@/api/survey-flow'
import type { EntryRow } from '@/data/types'

const gazettes = ref<EntryRow[]>([])
const gazetteId = ref<number | null>(null)
const credentials = ref<Record<string, any>[]>([])
const allSeals = ref<Record<string, any>[]>([])
const selectedSealIds = ref<number[]>([])
const scopeAudit = ref<Record<string, any>[]>([])
const verifyState = ref<Record<number, boolean>>({})
const verifyDetail = ref('')
const busy = ref('')
const banner = ref<{ ok: boolean; text: string }>({ ok: true, text: '' })
const newGazette = ref({ 公报年份: '2026', 公报范围: '珠江流域', 编制人: '陈珠江' })
const adoptForm = ref({ 采用人: '', 报告号: '' })

const currentGazette = computed(() => gazettes.value.find((g) => Number(g.id) === gazetteId.value) || null)
const currentSeals = computed(() => allSeals.value.filter((s) => s.status === '现行'))
const enteredReportNos = computed<string[]>(() => {
  const value = currentGazette.value?.进入本期报告号
  return Array.isArray(value) ? (value as unknown as string[]) : []
})

function fmtList(value: unknown): string {
  if (Array.isArray(value)) return value.filter((v) => v !== '' && v != null).join('、')
  return value ? String(value) : ''
}

function notify(ok: boolean, text: string) {
  banner.value = { ok, text }
}

async function loadGazettes(preferId?: number) {
  const page = await listEntries('water_resource')
  gazettes.value = page.items.sort((a, b) => Number(b.id) - Number(a.id))
  if (preferId && gazettes.value.some((g) => Number(g.id) === preferId)) {
    gazetteId.value = preferId
  } else if (gazetteId.value == null && gazettes.value.length) {
    // 默认选中最近的珠江流域公报
    const zhujiang = gazettes.value.find((g) => String(g.公报范围).includes('珠江'))
    gazetteId.value = zhujiang ? Number(zhujiang.id) : Number(gazettes.value[0].id)
  }
  await loadCredentials()
}

async function loadCredentials() {
  scopeAudit.value = []
  if (gazetteId.value == null) {
    credentials.value = []
    return
  }
  const data = await surveyFlowApi.gazetteSeals(gazetteId.value)
  credentials.value = data.credentials || []
  adoptForm.value.采用人 = (data.gazette?.编制人 as string) || ''
}

async function reloadAll() {
  const seals = await surveyFlowApi.listSeals()
  allSeals.value = seals.items
  await loadGazettes()
}

async function createGazette() {
  busy.value = 'gazette'
  banner.value = { ok: true, text: '' }
  try {
    const result = await createEntry('water_resource', { ...newGazette.value, 水资源量: '' })
    if (!result.ok) throw new Error(result.message)
    const createdId = Number((result as any).entry?.id)
    notify(true, `公报已登记：${newGazette.value.公报年份}年度${newGazette.value.公报范围}（#${createdId}），可在下方确认采用签章`)
    await loadGazettes(createdId || undefined)
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '公报登记失败')
  } finally {
    busy.value = ''
  }
}

async function adopt() {
  if (gazetteId.value == null) {
    notify(false, '请先选择公报档案')
    return
  }
  busy.value = 'adopt'
  banner.value = { ok: true, text: '' }
  try {
    const body: Record<string, unknown> = { 采用人: adoptForm.value.采用人 }
    const reportNos = adoptForm.value.报告号.split(/[,，、\s]+/).map((s) => s.trim()).filter(Boolean)
    if (selectedSealIds.value.length) body.签章ids = selectedSealIds.value
    if (reportNos.length) body.报告号 = reportNos.length === 1 ? reportNos[0] : reportNos
    if (!selectedSealIds.value.length && !reportNos.length) {
      notify(false, '请勾选现行签章或填写要采用的报告号')
      return
    }
    const result = await surveyFlowApi.adoptSeals(gazetteId.value, body)
    notify(result.ok, result.message)
    if (result.ok) {
      scopeAudit.value = result.范围核对 || []
      selectedSealIds.value = []
      adoptForm.value.报告号 = ''
      await reloadAll()
      // reloadAll 会重置 scopeAudit，用本次返回再填回
      scopeAudit.value = result.范围核对 || []
    }
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '签章采用失败')
  } finally {
    busy.value = ''
  }
}

async function verify(c: Record<string, any>) {
  try {
    const result = await surveyFlowApi.verifyCredential(Number(c.id))
    verifyState.value[Number(c.id)] = result.digest_valid
    verifyDetail.value = result.digest_valid
      ? `凭据 #${c.id}（${c.采用编号}）摘要校验一致：签章快照未被篡改。`
      : `凭据 #${c.id} 摘要不符，需核对存储。`
  } catch (error) {
    verifyState.value[Number(c.id)] = false
    verifyDetail.value = error instanceof Error ? error.message : '摘要核验失败'
  }
}

onMounted(() => {
  reloadAll().catch((error) => notify(false, error instanceof Error ? error.message : '公报签章数据读取失败'))
})
</script>

<style scoped>
.wf-panel {
  background: #f8fafc;
  border: 1px solid var(--border, #e5e7eb);
  border-radius: 12px;
  padding: 14px 16px;
  margin: 12px 0 16px;
}
.wf-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.wf-head h3 { margin: 0; font-size: 16px; }
.wf-head p { margin: 4px 0 0; font-size: 12px; color: var(--muted, #6b7280); max-width: 820px; }
.wf-banner { margin: 10px 0; padding: 8px 12px; border-radius: 8px; font-size: 13px; }
.wf-banner.ok { background: #ecfdf3; color: #067647; border: 1px solid #abefc6; }
.wf-banner.bad { background: #fef3f2; color: #b42318; border: 1px solid #fecdca; }
.wf-block { background: #fff; border: 1px solid var(--border, #e5e7eb); border-radius: 10px; padding: 12px; margin-bottom: 12px; }
.wf-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
@media (max-width: 1100px) { .wf-grid { grid-template-columns: 1fr; } }
.wf-card { background: #fff; border: 1px solid var(--border, #e5e7eb); border-radius: 10px; padding: 12px; min-width: 0; }
.wf-card h4 { margin: 0 0 10px; font-size: 14px; }
.wf-sub { margin: 14px 0 8px; font-size: 13px; color: #374151; }
.wf-field { display: block; margin-bottom: 10px; }
.wf-field > span { display: block; font-size: 12px; color: var(--muted, #6b7280); margin-bottom: 4px; }
.wf-field input, .wf-field select { width: 100%; box-sizing: border-box; border: 1px solid var(--border, #d1d5db); border-radius: 6px; padding: 7px 9px; font-size: 13px; }
.gazette-bar { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; }
.gazette-select-field { flex: 1; min-width: 280px; margin-bottom: 0; }
.gazette-create { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.gazette-create input { width: 130px; border: 1px solid var(--border, #d1d5db); border-radius: 6px; padding: 7px 9px; font-size: 13px; }
.gazette-meta { font-size: 12px; color: #374151; margin: 10px 0 0; }
.wf-checks { display: flex; flex-direction: column; gap: 6px; max-height: 180px; overflow: auto; border: 1px dashed var(--border, #d1d5db); border-radius: 8px; padding: 8px; background: #fafbfc; }
.wf-check { display: flex; gap: 8px; align-items: flex-start; font-size: 12px; cursor: pointer; }
.wf-check input { margin-top: 2px; }
.wf-empty { color: var(--muted, #9ca3af); font-size: 12px; margin: 4px 0; }
.wf-muted { color: var(--muted, #9ca3af); }
.verify-detail { margin-top: 8px; }
.audit-cell { font-size: 12px; color: #475467; min-width: 180px; }
.tag { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 11px; white-space: nowrap; }
.tag-ok { background: #ecfdf3; color: #067647; border: 1px solid #abefc6; }
.tag-bad { background: #fef3f2; color: #b42318; border: 1px solid #fecdca; }
.tag-proxy { background: #eff8ff; color: #175cd3; border: 1px solid #b2ddff; }
.tag-original { background: #f4f3ff; color: #5925dc; border: 1px solid #d9d6fe; }
</style>
