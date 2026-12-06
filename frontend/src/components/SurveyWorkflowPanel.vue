<template>
  <section class="wf-panel" data-testid="survey-workflow-panel">
    <header class="wf-head">
      <div>
        <h3>代审交接工作台</h3>
        <p>只移交一部分调查范围：开立代审交接单 → 接班人按实际领到范围签回执 → 迟到补件随旧复核单归位 → 出具复核签章。</p>
      </div>
      <button class="btn" type="button" data-testid="workflow-refresh" @click="refresh()">刷新交接数据</button>
    </header>

    <p v-if="banner.text" class="wf-banner" :class="banner.ok ? 'ok' : 'bad'" data-testid="workflow-banner">
      {{ banner.text }}
    </p>

    <!--  custody 总览：移交与仍由原人办理一目了然 -->
    <div class="wf-block">
      <h4>报告审理范围（区分代审移交 / 原经办人留存）</h4>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>报告号</th><th>调查内容</th><th>原复核人</th><th>当前经办人</th><th>审理归属</th>
              <th>交接单 / 回执</th><th>现行签章</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="it in custody?.items ?? []" :key="it.报告id" :data-testid="`custody-row-${it.报告id}`">
              <td>{{ it.报告号 || `报告#${it.报告id}` }}</td>
              <td>{{ it.调查内容 }}</td>
              <td>{{ it.原复核人 || '—' }}</td>
              <td><strong>{{ it.当前经办人 || '—' }}</strong></td>
              <td>
                <span class="tag" :class="it.审理归属 === '代审' ? 'tag-proxy' : 'tag-original'">{{ it.审理归属 }}</span>
              </td>
              <td>{{ it.交接单号 || '—' }}<template v-if="it.回执号"> / {{ it.回执号 }}</template></td>
              <td>
                <template v-if="it.现行签章">
                  {{ it.现行签章.签章号 }}（{{ it.现行签章.签章人 }}<template v-if="it.现行签章.代审">·代审</template>）
                </template>
                <template v-else>—</template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="wf-grid">
      <!-- 开立交接单 -->
      <div class="wf-card">
        <h4>① 新增代审交接单（仅勾选要移交的报告）</h4>
        <label class="wf-field"><span>原复核人（移交人）</span>
          <input v-model="orderForm.原复核人" data-testid="order-original" placeholder="如：高启明" />
        </label>
        <label class="wf-field"><span>接班人（代审接收人）</span>
          <input v-model="orderForm.接班人" data-testid="order-successor" placeholder="如：林继审" />
        </label>
        <div class="wf-field"><span>移交范围（可只选东江，不选西江）</span>
          <div class="wf-checks">
            <label v-for="it in custody?.items ?? []" :key="it.报告id" class="wf-check">
              <input type="checkbox" :value="it.报告id" v-model="selectedReportIds" :data-testid="`order-report-${it.报告id}`" />
              <span>{{ it.报告号 || `报告#${it.报告id}` }}｜{{ it.调查内容 }}｜现经办人 {{ it.当前经办人 || '未领取' }}</span>
            </label>
          </div>
        </div>
        <label class="wf-field"><span>交接说明</span>
          <input v-model="orderForm.交接说明" data-testid="order-note" placeholder="离班代审、范围说明等" />
        </label>
        <button class="btn primary" type="button" data-testid="order-submit" :disabled="busy === 'order'" @click="submitOrder">
          {{ busy === 'order' ? '提交中…' : '开立交接单' }}
        </button>

        <h5 class="wf-sub">已开立交接单</h5>
        <ul class="wf-doc-list" data-testid="order-list">
          <li v-for="o in orders" :key="o.id" class="wf-doc" :data-testid="`order-card-${o.id}`">
            <div class="wf-doc-title">
              <strong>{{ o.交接单号 }}</strong>
              <span class="tag" :class="orderTagClass(o.status)">{{ o.status }}</span>
            </div>
            <div>移交人：{{ o.原复核人 }} → 接班人：{{ o.接班人 }}</div>
            <div>移交报告：{{ fmtList(o.移交报告号) || '（见范围）' }}</div>
            <div>留存仍由原人：{{ fmtList(o.留存报告号) || '无' }}</div>
            <div v-if="o.回执编号">回执：{{ o.回执编号 }}</div>
            <button v-if="o.status === '已开立'" class="link" type="button"
              :data-testid="`receipt-pick-${o.id}`" @click="pickOrderForReceipt(o)">去签收回执 →</button>
          </li>
          <li v-if="!orders.length" class="wf-empty">暂无交接单</li>
        </ul>
      </div>

      <!-- 签收回执 -->
      <div class="wf-card">
        <h4>② 代审交接回执（确认实际领到范围）</h4>
        <label class="wf-field"><span>选择待回执交接单</span>
          <select v-model="receiptOrderId" data-testid="receipt-order-select" @change="syncReceiptForm">
            <option :value="null">请选择交接单</option>
            <option v-for="o in openOrders" :key="o.id" :value="o.id">{{ o.交接单号 }}（{{ o.原复核人 }}→{{ o.接班人 }}）</option>
          </select>
        </label>
        <label class="wf-field"><span>签收人（须为交接单指定接班人）</span>
          <input v-model="receiptSuccessor" data-testid="receipt-successor" placeholder="接班人姓名" />
        </label>
        <div class="wf-field"><span>实际领到的报告（以实际领取为准，可少于移交范围）</span>
          <div class="wf-checks">
            <label v-for="snap in receiptScope" :key="snap.id" class="wf-check">
              <input type="checkbox" :value="snap.id" v-model="receiptActualIds" :data-testid="`receipt-report-${snap.id}`" />
              <span>{{ snap.报告号 || `报告#${snap.id}` }}｜{{ snap.调查内容 }}</span>
            </label>
            <p v-if="receiptOrderId && !receiptScope.length" class="wf-empty">该交接单没有结构化移交范围</p>
          </div>
        </div>
        <label class="wf-field"><span>签收说明</span>
          <input v-model="receiptNote" data-testid="receipt-note" placeholder="实际收到材料情况" />
        </label>
        <button class="btn primary" type="button" data-testid="receipt-submit" :disabled="busy === 'receipt'" @click="submitReceipt">
          {{ busy === 'receipt' ? '提交中…' : '签收回执' }}
        </button>

        <h5 class="wf-sub">回执记录</h5>
        <ul class="wf-doc-list" data-testid="receipt-list">
          <li v-for="r in receipts" :key="r.id" class="wf-doc" :data-testid="`receipt-card-${r.id}`">
            <div class="wf-doc-title">
              <strong>{{ r.回执编号 }}</strong>
              <span class="tag" :class="r.范围核验 === '一致' ? 'tag-ok' : 'tag-bad'">范围{{ r.范围核验 }}</span>
            </div>
            <div>对应交接单：{{ r.交接单号 }}｜签收人：{{ r.接班人 }}</div>
            <div>实际领到：{{ fmtList(r.实际领到报告号) }}</div>
            <div v-if="r.未领到报告号 && r.未领到报告号.length">未领到：{{ fmtList(r.未领到报告号) }}</div>
            <div class="wf-muted">{{ r.签收时间 }}</div>
          </li>
          <li v-if="!receipts.length" class="wf-empty">暂无回执</li>
        </ul>
      </div>
    </div>

    <div class="wf-grid">
      <!-- 补充报告 -->
      <div class="wf-card">
        <h4>③ 迟到补充报告（随旧复核单传来，按当前经办人去重受理）</h4>
        <div class="wf-form-grid">
          <label class="wf-field"><span>关联报告号 / ID</span>
            <input v-model="suppForm.报告号" list="survey-report-nos" data-testid="supplement-report" placeholder="DC-DJ-2026-009" />
            <datalist id="survey-report-nos">
              <option v-for="it in custody?.items ?? []" :key="it.报告id" :value="it.报告号 || String(it.报告id)" />
            </datalist>
          </label>
          <label class="wf-field"><span>提交人（经办人名）</span>
            <input v-model="suppForm.提交人" data-testid="supplement-submitter" placeholder="高启明 / 林继审" />
          </label>
          <label class="wf-field"><span>补件编号（同一补件相同）</span>
            <input v-model="suppForm.补件编号" data-testid="supplement-no" placeholder="BC-DJ-LATE-001" />
          </label>
          <label class="wf-field"><span>旧复核单号</span>
            <input v-model="suppForm.旧复核单号" data-testid="supplement-old-sheet" placeholder="FH-DJ-2026-009" />
          </label>
          <label class="wf-field wf-wide"><span>补件内容</span>
            <input v-model="suppForm.补件内容" data-testid="supplement-content" placeholder="迟到到达的补充监测页/附图" />
          </label>
        </div>
        <button class="btn primary" type="button" data-testid="supplement-submit" :disabled="busy === 'supp'" @click="submitSupplement">
          {{ busy === 'supp' ? '提交中…' : '提交补充报告' }}
        </button>

        <h5 class="wf-sub">补件提交留痕（同一补件仅一份有效）</h5>
        <div class="table-scroll">
          <table class="data-table">
            <thead><tr><th>补件编号</th><th>报告</th><th>提交人</th><th>归属经办人</th><th>受理状态</th><th>有效</th></tr></thead>
            <tbody data-testid="supplement-list">
              <tr v-for="s in supplements" :key="s.id" :data-testid="`supplement-row-${s.id}`">
                <td>{{ s.补件编号 }}</td>
                <td>{{ s.报告号 || `#${s.报告id}` }}</td>
                <td>{{ s.提交人 }}</td>
                <td>{{ s.归属经办人 }}<span class="wf-muted">（{{ s.审理归属 }}）</span></td>
                <td>{{ s.受理状态 }}</td>
                <td><span class="tag" :class="s.有效 ? 'tag-ok' : 'tag-bad'">{{ s.有效 ? '有效' : '无效/拦截' }}</span></td>
              </tr>
              <tr v-if="!supplements.length"><td colspan="6" class="empty-state">暂无补件提交</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- 复核签章 -->
      <div class="wf-card">
        <h4>④ 出具调查复核签章（同一报告仅一份现行签章）</h4>
        <div class="wf-form-grid">
          <label class="wf-field"><span>报告号 / ID</span>
            <input v-model="sealForm.报告号" list="survey-report-nos" data-testid="seal-report" placeholder="DC-DJ-2026-009" />
          </label>
          <label class="wf-field"><span>签章人（留空取当前经办人）</span>
            <input v-model="sealForm.复核人" data-testid="seal-signer" placeholder="林继审" />
          </label>
          <label class="wf-field"><span>签章号（可留空自动生成）</span>
            <input v-model="sealForm.签章号" data-testid="seal-no" placeholder="QZ-DJ-2026-009" />
          </label>
          <label class="wf-field"><span>依据补件编号</span>
            <input v-model="sealForm.补件编号" data-testid="seal-supplement" placeholder="BC-DJ-LATE-001" />
          </label>
        </div>
        <button class="btn primary" type="button" data-testid="seal-submit" :disabled="busy === 'seal'" @click="submitSeal">
          {{ busy === 'seal' ? '出具中…' : '出具复核签章' }}
        </button>

        <h5 class="wf-sub">复核签章台账</h5>
        <div class="table-scroll">
          <table class="data-table">
            <thead><tr><th>签章号</th><th>报告</th><th>签章人</th><th>代审范围</th><th>状态</th><th>消费公报</th></tr></thead>
            <tbody data-testid="seal-list">
              <tr v-for="s in seals" :key="s.id" :data-testid="`seal-row-${s.id}`">
                <td>{{ s.签章号 }}</td>
                <td>{{ s.报告号 || `#${s.报告id}` }}</td>
                <td>{{ s.签章人 }}</td>
                <td>{{ s.代审 ? fmtList(s.实际代审范围) : '原经办人' }}</td>
                <td><span class="tag" :class="sealTagClass(s.status)">{{ s.status }}</span></td>
                <td>{{ s.消费公报id ? `公报#${s.消费公报id}` : '—' }}</td>
              </tr>
              <tr v-if="!seals.length"><td colspan="6" class="empty-state">暂无签章</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { surveyFlowApi, type CustodyOverview } from '@/api/survey-flow'

const custody = ref<CustodyOverview | null>(null)
const orders = ref<Record<string, any>[]>([])
const receipts = ref<Record<string, any>[]>([])
const supplements = ref<Record<string, any>[]>([])
const seals = ref<Record<string, any>[]>([])
const busy = ref('')
const banner = ref<{ ok: boolean; text: string }>({ ok: true, text: '' })

const orderForm = ref({ 原复核人: '高启明', 接班人: '林继审', 交接说明: '' })
const selectedReportIds = ref<number[]>([])

const receiptOrderId = ref<number | null>(null)
const receiptSuccessor = ref('')
const receiptActualIds = ref<number[]>([])
const receiptNote = ref('')

const suppForm = ref({ 报告号: 'DC-DJ-2026-009', 提交人: '林继审', 补件编号: 'BC-DJ-LATE-2026-001', 旧复核单号: 'FH-DJ-2026-009', 补件内容: '' })
const sealForm = ref({ 报告号: 'DC-DJ-2026-009', 复核人: '林继审', 签章号: 'QZ-DJ-2026-009', 补件编号: 'BC-DJ-LATE-2026-001' })

const openOrders = computed(() => orders.value.filter((o) => o.status === '已开立'))
const receiptOrder = computed(() => orders.value.find((o) => o.id === receiptOrderId.value) || null)
const receiptScope = computed<Record<string, any>[]>(() => {
  const o = receiptOrder.value
  if (!o) return []
  if (Array.isArray(o.移交范围) && o.移交范围.length) return o.移交范围
  return (o.移交报告号 || []).map((no: string) => ({ id: null, 报告号: no, 调查内容: '' }))
})

function fmtList(value: unknown): string {
  if (Array.isArray(value)) return value.filter((v) => v !== '' && v != null).join('、')
  return value ? String(value) : ''
}

function orderTagClass(status: string): string {
  if (status === '已回执') return 'tag-ok'
  if (status === '已撤销') return 'tag-bad'
  return 'tag-warn'
}
function sealTagClass(status: string): string {
  if (status === '现行') return 'tag-warn'
  if (status === '已消费') return 'tag-ok'
  return 'tag-bad'
}

function notify(ok: boolean, text: string) {
  banner.value = { ok, text }
}

async function refresh(selectDefaultDongjiang = false) {
  const [c, o, r, s, se] = await Promise.all([
    surveyFlowApi.custody(),
    surveyFlowApi.listOrders(),
    surveyFlowApi.listReceipts(),
    surveyFlowApi.listSupplements(),
    surveyFlowApi.listSeals(),
  ])
  custody.value = c
  orders.value = o.items
  receipts.value = r.items
  supplements.value = s.items
  seals.value = se.items
  if (selectDefaultDongjiang || selectedReportIds.value.length === 0) {
    const dongjiang = c.items.find((it) => it.报告号.includes('DJ') || it.调查内容.includes('东江'))
    if (dongjiang) selectedReportIds.value = [dongjiang.报告id]
  }
}

function pickOrderForReceipt(o: Record<string, any>) {
  receiptOrderId.value = o.id
  syncReceiptForm()
}

function syncReceiptForm() {
  const o = receiptOrder.value
  if (!o) return
  receiptSuccessor.value = o.接班人 || ''
  receiptActualIds.value = (o.移交范围 || []).map((s: Record<string, any>) => s.id).filter((id: unknown) => typeof id === 'number')
}

async function submitOrder() {
  busy.value = 'order'
  banner.value = { ok: true, text: '' }
  try {
    const result = await surveyFlowApi.createOrder({
      原复核人: orderForm.value.原复核人,
      接班人: orderForm.value.接班人,
      报告id: selectedReportIds.value,
      交接说明: orderForm.value.交接说明,
    })
    notify(result.ok, result.message)
    if (result.ok) {
      orderForm.value.交接说明 = ''
      await refresh()
    }
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '交接单创建失败')
  } finally {
    busy.value = ''
  }
}

async function submitReceipt() {
  if (receiptOrderId.value == null) {
    notify(false, '请先选择交接单')
    return
  }
  busy.value = 'receipt'
  banner.value = { ok: true, text: '' }
  try {
    const result = await surveyFlowApi.createReceipt(receiptOrderId.value, {
      接班人: receiptSuccessor.value,
      实际领到报告id: receiptActualIds.value,
      签收说明: receiptNote.value,
    })
    notify(result.ok, result.message)
    if (result.ok) {
      receiptNote.value = ''
      receiptOrderId.value = null
      receiptActualIds.value = []
      await refresh()
    }
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '回执提交失败')
  } finally {
    busy.value = ''
  }
}

async function submitSupplement() {
  busy.value = 'supp'
  banner.value = { ok: true, text: '' }
  try {
    const result = await surveyFlowApi.submitSupplement({ ...suppForm.value })
    notify(result.ok, result.message)
    await refresh()
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '补件提交失败')
  } finally {
    busy.value = ''
  }
}

async function submitSeal() {
  busy.value = 'seal'
  banner.value = { ok: true, text: '' }
  try {
    const result = await surveyFlowApi.issueSeal({ ...sealForm.value })
    notify(result.ok, result.message)
    await refresh()
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '签章出具失败')
  } finally {
    busy.value = ''
  }
}

onMounted(() => {
  refresh(true).catch((error) => notify(false, error instanceof Error ? error.message : '交接数据读取失败'))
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
.wf-head p { margin: 4px 0 0; font-size: 12px; color: var(--muted, #6b7280); max-width: 760px; }
.wf-banner { margin: 10px 0; padding: 8px 12px; border-radius: 8px; font-size: 13px; }
.wf-banner.ok { background: #ecfdf3; color: #067647; border: 1px solid #abefc6; }
.wf-banner.bad { background: #fef3f2; color: #b42318; border: 1px solid #fecdca; }
.wf-block { background: #fff; border: 1px solid var(--border, #e5e7eb); border-radius: 10px; padding: 12px; margin-bottom: 12px; }
.wf-block h4, .wf-card h4 { margin: 0 0 10px; font-size: 14px; }
.wf-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 12px; }
@media (max-width: 1100px) { .wf-grid { grid-template-columns: 1fr; } }
.wf-card { background: #fff; border: 1px solid var(--border, #e5e7eb); border-radius: 10px; padding: 12px; min-width: 0; }
.wf-sub { margin: 14px 0 8px; font-size: 13px; color: #374151; }
.wf-field { display: block; margin-bottom: 10px; }
.wf-field > span { display: block; font-size: 12px; color: var(--muted, #6b7280); margin-bottom: 4px; }
.wf-field input, .wf-field select { width: 100%; box-sizing: border-box; border: 1px solid var(--border, #d1d5db); border-radius: 6px; padding: 7px 9px; font-size: 13px; }
.wf-form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0 10px; }
.wf-wide { grid-column: 1 / -1; }
.wf-checks { display: flex; flex-direction: column; gap: 6px; max-height: 168px; overflow: auto; border: 1px dashed var(--border, #d1d5db); border-radius: 8px; padding: 8px; background: #fafbfc; }
.wf-check { display: flex; gap: 8px; align-items: flex-start; font-size: 12px; cursor: pointer; }
.wf-check input { margin-top: 2px; }
.wf-doc-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; max-height: 320px; overflow: auto; }
.wf-doc { border: 1px solid var(--border, #e5e7eb); border-radius: 8px; padding: 8px 10px; font-size: 12px; display: flex; flex-direction: column; gap: 3px; }
.wf-doc-title { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.wf-empty { color: var(--muted, #9ca3af); font-size: 12px; margin: 4px 0; }
.wf-muted { color: var(--muted, #9ca3af); }
.tag { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 11px; white-space: nowrap; }
.tag-ok { background: #ecfdf3; color: #067647; border: 1px solid #abefc6; }
.tag-bad { background: #fef3f2; color: #b42318; border: 1px solid #fecdca; }
.tag-warn { background: #fffaeb; color: #b54708; border: 1px solid #fedf89; }
.tag-proxy { background: #eff8ff; color: #175cd3; border: 1px solid #b2ddff; }
.tag-original { background: #f4f3ff; color: #5925dc; border: 1px solid #d9d6fe; }
</style>
