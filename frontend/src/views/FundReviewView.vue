<template>
  <section class="page" data-module="fund_review">
    <header class="page-head">
      <div>
        <h2>经费复核转交（接办）</h2>
        <p class="page-desc">
          值班会计凭经费接办凭证处理经费单：管理接办资格、补件接手、复核签认与分项付款，并核对预留核销与退款归属。
        </p>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="reloadAll">
      <label class="filter-item">
        <span>经费单ID</span>
        <input v-model.number="fundId" data-testid="fund-id" type="number" min="1" />
      </label>
      <button class="btn primary" data-testid="load-fund" type="submit">加载经费单</button>
      <span v-if="fund" class="legend-item">
        {{ fund['登记编号'] }} ｜ 总额 ¥{{ fund['金额'] }} ｜ 接办会计：{{ handover?.accountant ?? '—' }}
      </span>
    </form>

    <p v-if="message" class="status-legend" :class="{ 'error-text': !lastOk }">{{ message }}</p>

    <template v-if="fund">
      <!-- 1. 接办凭证 -->
      <div class="panel">
        <h3>① 经费接办凭证（转交复核）</h3>
        <p class="page-desc">凭证只授权本经费单与单一接办会计；改派后旧凭证失效；已签发复核不可再转交。</p>
        <div class="form-grid">
          <label><span>接办会计</span><input v-model="handoverForm.accountant" placeholder="如：值班会计乙" /></label>
          <label><span>材料查看权限</span><input v-model="handoverForm.material_scope" /></label>
          <label><span>签认归属</span><input v-model="handoverForm.sign_owner" placeholder="默认同接办会计" /></label>
        </div>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="onIssueHandover">转交 / 改派</button>
          <button class="btn" type="button" @click="onClaimLegacy">按原编号补领（旧经费单）</button>
        </div>
        <table v-if="handover" class="data-table compact">
          <tbody>
            <tr><th>凭证号</th><td>{{ handover['凭证号'] }}</td><th>状态</th><td>{{ handover['状态'] }}</td></tr>
            <tr><th>接办会计</th><td>{{ handover.accountant }}</td><th>授权经费单</th><td>{{ asArray(handover['授权经费单']).join('、') }}</td></tr>
            <tr><th>材料查看权限</th><td>{{ handover['材料查看权限'] }}</td><th>签认归属</th><td>{{ handover['签认归属'] }}</td></tr>
          </tbody>
        </table>
      </div>

      <!-- 2. 补件 -->
      <div class="panel">
        <h3>② 补件与接手确认</h3>
        <p class="page-desc">保存前校验接办凭证；填写中的补件需实际会计确认接手；纸质授权与电子补件同项只占一笔预留。</p>
        <div class="form-grid">
          <label><span>费用项</span><input v-model="suppForm.item" placeholder="如：上门费30" /></label>
          <label><span>渠道</span>
            <select v-model="suppForm.channel">
              <option value="return">退回补件</option>
              <option value="paper">随件纸质授权</option>
              <option value="electronic">电子补件</option>
            </select>
          </label>
          <label><span>金额</span><input v-model.number="suppForm.amount" type="number" /></label>
          <label><span>会计</span><input v-model="suppForm.accountant" /></label>
          <label><span>关联评价ID</span><input v-model.number="suppForm.eval_id" type="number" /></label>
          <label><span>退回原因</span><input v-model="suppForm.return_reason" /></label>
          <label class="check"><input v-model="suppForm.material_ready" type="checkbox" /> 材料已齐备</label>
          <label class="check"><input v-model="suppForm.received_before_reassign" type="checkbox" /> 改派前已签收</label>
        </div>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="onSaveSupplement">保存补件（补件号回传原经费/评价）</button>
        </div>
        <table class="data-table compact">
          <thead>
            <tr><th>补件号</th><th>费用项</th><th>渠道</th><th>填写状态</th><th>材料</th><th>预留</th><th>签收归属</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="s in supplements" :key="String(s.id)">
              <td>{{ s['补件号'] }}</td><td>{{ s['费用项'] }}</td><td>{{ channelText(s.channel) }}</td>
              <td>{{ s['填写状态'] }}</td><td>{{ s['材料是否齐备'] ? '齐备' : '待补' }}</td>
              <td>{{ s['预留状态'] }}</td><td>{{ s['签收归属'] }}</td>
              <td class="row-actions">
                <button v-if="s['填写状态'] === '填写中' && !s['接手确认']" class="link" type="button" @click="onTakeover(Number(s.id))">确认接手</button>
                <button v-if="!s['材料是否齐备']" class="link" type="button" @click="onComplete(Number(s.id))">材料到齐</button>
              </td>
            </tr>
            <tr v-if="!supplements.length"><td colspan="8" class="empty-state">暂无补件</td></tr>
          </tbody>
        </table>
      </div>

      <!-- 3. 复核 -->
      <div class="panel">
        <h3>③ 经费复核</h3>
        <p class="page-desc">仅当前接办会计可提交；同一结论重交并入同一凭证；退回原因与原评价可追溯；签发后冻结。</p>
        <div class="form-grid">
          <label><span>复核结论</span><input v-model="reviewForm.conclusion" placeholder="如：核对无误 / 退回补件" /></label>
          <label><span>会计</span><input v-model="reviewForm.accountant" /></label>
          <label><span>关联评价ID</span><input v-model.number="reviewForm.eval_id" type="number" /></label>
          <label><span>退回原因</span><input v-model="reviewForm.return_reason" /></label>
        </div>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="onSubmitReview">提交复核</button>
        </div>
        <table class="data-table compact">
          <thead><tr><th>凭证号</th><th>结论</th><th>状态</th><th>原评价</th><th>退回原因</th><th>重交</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="r in reviews" :key="String(r.id)">
              <td>{{ r['凭证号'] }}</td><td>{{ r['结论'] }}</td><td>{{ r['状态'] }}</td>
              <td>{{ r['原评价编号'] || '—' }}</td>
              <td>{{ asArray(r['退回原因']).join('；') || '—' }}</td><td>{{ r['重交次数'] }}</td>
              <td class="row-actions">
                <button v-if="r['状态'] === '待签发'" class="link" type="button" @click="onIssueReview(Number(r.id))">签发</button>
              </td>
            </tr>
            <tr v-if="!reviews.length"><td colspan="7" class="empty-state">暂无复核凭证</td></tr>
          </tbody>
        </table>
      </div>

      <!-- 4. 签认与付款 -->
      <div class="panel">
        <h3>④ 经费签认与分项付款</h3>
        <p class="page-desc">待补项不得计入签认；已签认不重复付款；付款时同项预留只核销一笔。</p>
        <div class="form-grid">
          <label><span>费用项</span><input v-model="signForm.item" /></label>
          <label><span>金额</span><input v-model.number="signForm.amount" type="number" /></label>
          <label><span>会计</span><input v-model="signForm.accountant" /></label>
        </div>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="onSign">签认金额</button>
          <button class="btn" type="button" @click="onPay">办一次分项付款</button>
        </div>
        <table class="data-table compact">
          <thead><tr><th>单号</th><th>类型</th><th>费用项</th><th>金额</th><th>状态</th><th>归属</th></tr></thead>
          <tbody>
            <tr v-for="g in signoffs" :key="String(g.id)">
              <td>{{ g['签认号'] || g['付款号'] }}</td><td>{{ g['类型'] }}</td>
              <td>{{ g['费用项'] }}</td><td>¥{{ g['金额'] }}</td><td>{{ g['状态'] }}</td>
              <td>{{ g['签认归属'] || g.accountant }}</td>
            </tr>
            <tr v-if="!signoffs.length"><td colspan="6" class="empty-state">暂无签认/付款记录</td></tr>
          </tbody>
        </table>
      </div>

      <!-- 5. 对账 -->
      <div class="panel">
        <h3>⑤ 对账核对</h3>
        <button class="btn primary" type="button" @click="onReconcile">核对预留 / 退款 / 重复付款</button>
        <template v-if="reconcileData">
          <p class="legend-item">当前接办会计（可核销预留）：{{ reconcileData['当前接办会计'] ?? '—' }}</p>
          <table class="data-table compact">
            <thead><tr><th>补件号</th><th>费用项</th><th>渠道</th><th>预留状态</th><th>预留归属</th><th>可核销人</th></tr></thead>
            <tbody>
              <tr v-for="(r, i) in reconcileData['预留']" :key="i">
                <td>{{ r['补件号'] }}</td><td>{{ r['费用项'] }}</td><td>{{ channelText(r['渠道']) }}</td>
                <td>{{ r['预留状态'] }}</td><td>{{ r['预留归属'] }}</td><td>{{ r['可核销人'] }}</td>
              </tr>
            </tbody>
          </table>
          <table class="data-table compact">
            <thead><tr><th>应退费用项</th><th>应退给谁</th><th>依据</th></tr></thead>
            <tbody>
              <tr v-for="(r, i) in reconcileData['应退归属']" :key="i">
                <td>{{ r['费用项'] }}</td><td>{{ r['应退给'] }}</td><td>{{ r['依据'] }}</td>
              </tr>
            </tbody>
          </table>
          <table class="data-table compact">
            <thead><tr><th>签认号</th><th>费用项</th><th>金额</th><th>状态</th><th>是否会再次付款</th></tr></thead>
            <tbody>
              <tr v-for="(s, i) in reconcileData['签认明细']" :key="i">
                <td>{{ s['签认号'] }}</td><td>{{ s['费用项'] }}</td><td>¥{{ s['金额'] }}</td>
                <td>{{ s['状态'] }}</td><td>{{ s['是否会再次付款'] ? '是（待付）' : '否（已付/不再付）' }}</td>
              </tr>
            </tbody>
          </table>
          <p class="legend-item">已付款总额：¥{{ reconcileData['已付款总额'] }}</p>
        </template>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { fetchJson } from '@/api/client'
import {
  claimLegacyHandover,
  completeSupplement,
  confirmTakeover,
  getHandover,
  issueHandover,
  issueReview,
  listReviews,
  listSignoffs,
  listSupplements,
  payItems,
  reconcile as fetchReconcile,
  saveSupplement,
  signAmount,
  submitReview,
} from '@/api/fund-review'

type Row = Record<string, unknown>

const fundId = ref<number>(1)
const fund = ref<Row | null>(null)
const handover = ref<Row | null>(null)
const supplements = ref<Row[]>([])
const reviews = ref<Row[]>([])
const signoffs = ref<Row[]>([])
const reconcileData = ref<Record<string, unknown> | null>(null)
const message = ref('')
const lastOk = ref(true)

const handoverForm = reactive({ accountant: '', material_scope: '本经费单全部材料', sign_owner: '' })
const suppForm = reactive({
  item: '', channel: 'return', amount: 0, accountant: '', eval_id: undefined as number | undefined,
  return_reason: '', material_ready: false, received_before_reassign: false,
})
const reviewForm = reactive({ conclusion: '', accountant: '', eval_id: undefined as number | undefined, return_reason: '' })
const signForm = reactive({ item: '', amount: 0, accountant: '' })

function channelText(ch: unknown): string {
  return { paper: '纸质授权', electronic: '电子补件', return: '退回补件' }[String(ch)] ?? String(ch)
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

function currentAccountant(): string {
  return handover.value?.accountant ? String(handover.value.accountant) : ''
}

function notify(ok: boolean, text: string) {
  lastOk.value = ok
  message.value = text
}

async function reloadAll() {
  if (!fundId.value) return
  try {
    fund.value = await fetchJson<Row>(`/api/fund_use/${fundId.value}`)
    const [h, sup, rev, sign] = await Promise.all([
      getHandover(fundId.value),
      listSupplements(fundId.value),
      listReviews(fundId.value),
      listSignoffs(fundId.value),
    ])
    handover.value = h.handover
    supplements.value = sup.items
    reviews.value = rev.items
    signoffs.value = sign.items
    reconcileData.value = null
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '加载失败')
  }
}

async function runAndReload(task: () => Promise<{ ok: boolean; message: string }>) {
  try {
    const res = await task()
    notify(res.ok, res.message)
    await reloadAll()
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '操作失败')
  }
}

function onIssueHandover() {
  void runAndReload(() => issueHandover({
    fund_id: fundId.value, accountant: handoverForm.accountant,
    material_scope: handoverForm.material_scope,
    sign_owner: handoverForm.sign_owner || undefined,
  }))
}

function onClaimLegacy() {
  const code = String(fund.value?.['登记编号'] ?? '')
  void runAndReload(() => claimLegacyHandover({ fund_code: code, accountant: handoverForm.accountant }))
}

function onSaveSupplement() {
  void runAndReload(() => saveSupplement({
    fund_id: fundId.value, item: suppForm.item, channel: suppForm.channel,
    accountant: suppForm.accountant, amount: suppForm.amount || undefined,
    eval_id: suppForm.eval_id, return_reason: suppForm.return_reason || undefined,
    material_ready: suppForm.material_ready,
    received_before_reassign: suppForm.received_before_reassign,
  }))
}

function onTakeover(id: number) {
  void runAndReload(() => confirmTakeover(id, currentAccountant()))
}

function onComplete(id: number) {
  void runAndReload(() => completeSupplement(id, currentAccountant()))
}

function onSubmitReview() {
  void runAndReload(() => submitReview({
    fund_id: fundId.value, conclusion: reviewForm.conclusion,
    accountant: reviewForm.accountant, eval_id: reviewForm.eval_id,
    return_reason: reviewForm.return_reason || undefined,
  }))
}

function onIssueReview(reviewId: number) {
  void runAndReload(() => issueReview({
    fund_id: fundId.value, review_id: reviewId,
    accountant: currentAccountant(),
  }))
}

function onSign() {
  void runAndReload(() => signAmount({
    fund_id: fundId.value, item: signForm.item, amount: signForm.amount, accountant: signForm.accountant,
  }))
}

async function onPay() {
  const accountant = currentAccountant()
  await runAndReload(async () => {
    const res = await payItems({ fund_id: fundId.value, accountant })
    const skipped = (res.skipped as { 原因?: string }[] | undefined) ?? []
    return {
      ok: res.ok,
      message: skipped.length ? `${res.message}；跳过：${skipped.map((s) => s['原因']).join('、')}` : res.message,
    }
  })
}

async function onReconcile() {
  try {
    reconcileData.value = await fetchReconcile(fundId.value)
    notify(true, '对账结果已刷新')
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '对账失败')
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.panel {
  background: var(--card-bg, #fff);
  border: 1px solid var(--border-color, #e3e6ee);
  border-radius: 10px;
  padding: 16px;
  margin-bottom: 18px;
}
.form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 10px 16px;
  margin-bottom: 12px;
}
.form-grid label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.form-grid label.check { flex-direction: row; align-items: center; justify-content: flex-start; }
.compact { font-size: 13px; }
</style>
