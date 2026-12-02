<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-head">
        <b>Детализация оценки</b>
        <el-select :model-value="modelValue ?? undefined" placeholder="последняя оценка" clearable style="width: 300px"
          @update:model-value="(v: number | undefined) => emit('update:modelValue', v ?? null)">
          <el-option v-for="v in options" :key="v.id" :value="v.id" :label="optionLabel(v)" />
        </el-select>
        <div class="spacer" />
        <el-tooltip content="Тот же расчёт в Excel с живыми формулами и сверкой каждой величины — для сверки с другими системами (Front Arena)">
          <el-button :disabled="!bd" :loading="exporting" @click="exportExcel"><el-icon><Download /></el-icon>&nbsp;Excel</el-button>
        </el-tooltip>
      </div>
    </template>
    <div v-loading="loading">
      <el-alert v-if="error" type="info" :title="error" :closable="false" show-icon />
      <template v-if="bd">
        <el-alert v-if="!bd.exact && bd.note" type="warning" :title="bd.note" :closable="false" show-icon class="mb" />
        <div class="grid">
          <div>
            <div class="section">Исходные данные</div>
            <dl class="terms">
              <dt>Дата оценки D</dt><dd>{{ formatDate(bd.valuation_date) }} · {{ bd.valuation.kind === 'eod' ? 'итог дня' : 'внутри дня' }},
                {{ dateTime(bd.valuation.calculated_at) }} ({{ bd.valuation.trigger_title }}), версия сделки {{ bd.trade.version }}</dd>
              <dt>CDS-кривая</dt><dd>на {{ formatDate(bd.curve_date) }}<template v-if="bd.stale_days > 0">, перенесена на D ({{ bd.stale_days }} дн.):
                Q<sub>D</sub> = Q<sub>C</sub>/Q<sub>C</sub>(D), DF<sub>D</sub> = DF<sub>C</sub>/DF<sub>C</sub>(D)</template></dd>
              <dt>Дисконтирование</dt><dd>{{ bd.discount_curve?.code ?? '—' }}</dd>
              <dt>Recovery R</dt><dd>{{ pct(bd.recovery, 2) }}</dd>
              <dt>Номинал N · купон c</dt><dd>{{ money(bd.notional) }} ₽ · {{ num(bd.coupon * 1e4, 2) }} б.п.; знак {{ bd.sign > 0 ? '+1 (покупатель)' : '−1 (продавец)' }}</dd>
              <dt>Конвенции</dt><dd>купон {{ bd.conventions.day_count }}; последний период {{ bd.conventions.last_period_inclusive ? 'включает' : 'не включает' }} дату экспирации</dd>
              <dt>Защита</dt><dd>с {{ formatDate(bd.protection_start) }} (конец дня) до {{ formatDate(bd.maturity) }}; step-in {{ formatDate(bd.step_in) }}</dd>
              <dt>Накопленный купон</dt><dd>{{ bd.accrual.kind === 'rebate' ? 'ребейт' : 'текущий период' }}:
                {{ formatDate(bd.accrual.start) }} → {{ formatDate(bd.accrual.end) }} (искл.), α = {{ num(bd.accrual.year_frac, 6) }};
                DF({{ formatDate(bd.settle_date) }}) = {{ num(bd.df_settle, 9) }}</dd>
            </dl>
          </div>
          <div>
            <div class="section">Сборка стоимости</div>
            <table class="assembly">
              <tbody>
                <tr v-for="r in assembly" :key="r.label" :class="{ total: r.total }">
                  <td>{{ r.label }}</td><td class="formula">{{ r.formula }}</td><td class="val" :class="r.money ? sign(r.value) : ''">{{ r.text }}</td>
                </tr>
              </tbody>
            </table>
            <div class="muted small mt">
              Расхождение пересчёта с сохранённой оценкой: NPV {{ diffText(bd.check.npv.diff) }} ₽, par spread {{ diffText(bd.check.par_spread_bp.diff, 'б.п.') }}
            </div>
          </div>
        </div>

        <el-tabs v-model="tab" class="mt">
          <el-tab-pane :label="`Купонная нога (${bd.periods.length})`" name="premium">
            <el-table :data="bd.periods" size="small" border max-height="420" :row-class-name="periodClass" show-summary :summary-method="premiumSummary">
              <el-table-column label="№" prop="n" width="44" />
              <el-table-column label="Начало" min-width="92"><template #default="{ row }">{{ formatDate(row.accrual_start) }}</template></el-table-column>
              <el-table-column label="Конец (искл.)" min-width="100"><template #default="{ row }">{{ formatDate(row.end_excl) }}</template></el-table-column>
              <el-table-column label="Платёж" min-width="92"><template #default="{ row }">{{ formatDate(row.pay_date) }}</template></el-table-column>
              <el-table-column label="Дней" prop="days" width="56" align="right" />
              <el-table-column label="α" min-width="80" align="right">
                <template #default="{ row }">{{ num(row.year_frac, 6) }}<el-tooltip v-if="row.manual" content="Сумма введена вручную: α = сумма/(N·c)"><el-icon class="manual"><EditPen /></el-icon></el-tooltip></template>
              </el-table-column>
              <el-table-column label="Купон, ₽" min-width="110" align="right"><template #default="{ row }">{{ money(row.amount) }}</template></el-table-column>
              <el-table-column label="DF платежа" min-width="92" align="right"><template #default="{ row }">{{ opt(row.df_pay, 6) }}</template></el-table-column>
              <el-table-column label="Q конца" min-width="86" align="right"><template #default="{ row }">{{ opt(row.survival, 6) }}</template></el-table-column>
              <el-table-column label="α·DF·Q" min-width="86" align="right"><template #default="{ row }">{{ opt(row.pv_unit, 6) }}</template></el-table-column>
              <el-table-column label="AoD" min-width="86" align="right"><template #default="{ row }">{{ opt(row.aod_unit, 6) }}</template></el-table-column>
              <el-table-column label="PV купона, ₽" min-width="110" align="right"><template #default="{ row }">{{ row.pv_amount == null ? '' : money(row.pv_amount) }}</template></el-table-column>
              <el-table-column label="PV AoD, ₽" min-width="96" align="right"><template #default="{ row }">{{ row.aod_amount == null ? '' : money(row.aod_amount) }}</template></el-table-column>
            </el-table>
            <div class="muted small mt">
              Купон = α·DF(платёж)·Q(последний день периода); AoD — купон, начисленный до момента дефолта на периоде (точный интеграл).
              Прошедшие периоды (серые) в оценку не входят; текущий выделен.
            </div>
          </el-tab-pane>
          <el-tab-pane :label="`Нога защиты (${bd.protection_pieces.length})`" name="protection">
            <el-table :data="bd.protection_pieces" size="small" border max-height="420" show-summary :summary-method="protectionSummary">
              <el-table-column label="С" min-width="92"><template #default="{ row }">{{ formatDate(row.date_a) }}</template></el-table-column>
              <el-table-column label="По" min-width="92"><template #default="{ row }">{{ formatDate(row.date_b) }}</template></el-table-column>
              <el-table-column label="a, лет" min-width="80" align="right"><template #default="{ row }">{{ num(row.a, 6) }}</template></el-table-column>
              <el-table-column label="b, лет" min-width="80" align="right"><template #default="{ row }">{{ num(row.b, 6) }}</template></el-table-column>
              <el-table-column label="λ" min-width="86" align="right"><template #default="{ row }">{{ num(row.lam, 6) }}</template></el-table-column>
              <el-table-column label="f" min-width="86" align="right"><template #default="{ row }">{{ num(row.f, 6) }}</template></el-table-column>
              <el-table-column label="Q(a)" min-width="86" align="right"><template #default="{ row }">{{ num(row.q_a, 6) }}</template></el-table-column>
              <el-table-column label="P(a)" min-width="86" align="right"><template #default="{ row }">{{ num(row.p_a, 6) }}</template></el-table-column>
              <el-table-column label="∫PλQ" min-width="96" align="right"><template #default="{ row }">{{ num(row.value, 9) }}</template></el-table-column>
              <el-table-column label="Вклад, ₽" min-width="110" align="right"><template #default="{ row }">{{ money(row.amount) }}</template></el-table-column>
            </el-table>
            <div class="muted small mt">
              На подотрезке [a, b] λ и форвард f постоянны: ∫PλQ = Q(a)·P(a)·λ/μ·(1 − e<sup>−μΔ</sup>), μ = λ + f. Вклад = знак·N·(1 − R)·∫PλQ.
              Сетка — узлы обеих кривых; время — ACT/365F от даты оценки.
            </div>
          </el-tab-pane>
          <el-tab-pane label="Кривые на дату оценки" name="curves">
            <div class="grid">
              <el-table :data="bd.hazard" size="small" border max-height="360">
                <el-table-column label="Узел λ" min-width="92"><template #default="{ row }">{{ row.t > 59 ? 'далее' : formatDate(row.date) }}</template></el-table-column>
                <el-table-column label="t, лет" min-width="80" align="right"><template #default="{ row }">{{ row.t > 59 ? '∞' : num(row.t, 6) }}</template></el-table-column>
                <el-table-column label="λ на отрезке" min-width="96" align="right"><template #default="{ row }">{{ num(row.lambda, 6) }}</template></el-table-column>
                <el-table-column label="Q в узле" min-width="90" align="right"><template #default="{ row }">{{ row.t > 59 ? '' : num(row.survival, 6) }}</template></el-table-column>
              </el-table>
              <el-table :data="bd.discount_nodes" size="small" border max-height="360">
                <el-table-column label="Узел DF" min-width="92"><template #default="{ row }">{{ formatDate(row.date) }}</template></el-table-column>
                <el-table-column label="DF от D" min-width="110" align="right"><template #default="{ row }">{{ num(row.df, 9) }}</template></el-table-column>
              </el-table>
            </div>
          </el-tab-pane>
        </el-tabs>
      </template>
    </div>
  </el-card>
</template>

<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, ref, watch } from 'vue'

import { formatDate } from '@cds/platform'

import { api } from '../api'
import { num } from '../format'
import type { TradeBreakdown, TradeBreakdownPeriod, TradeValuation } from '../types'

const props = defineProps<{ tradeId: string; valuations: TradeValuation[]; modelValue: number | null; reloadKey?: number }>()
const emit = defineEmits<{ 'update:modelValue': [value: number | null] }>()

const bd = ref<TradeBreakdown | null>(null)
const loading = ref(false)
const exporting = ref(false)
const error = ref('')
const tab = ref('premium')

const money = (v: number) => v.toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const pct = (v: number, d = 2) => `${num(v * 100, d)}%`
const opt = (v: number | undefined, d: number) => (v == null ? '' : num(v, d))
const sign = (v: number) => (v > 0 ? 'pos' : v < 0 ? 'neg' : '')
const dateTime = (iso: string) => new Date(iso).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
const diffText = (v: number, unit = '') => `${Math.abs(v) < 1e-6 ? '0' : v.toExponential(1)}${unit ? ' ' + unit : ''}`

const options = computed(() => [...props.valuations].sort((a, b) => (a.calculated_at < b.calculated_at ? 1 : -1)))
function optionLabel(v: TradeValuation) {
  return `${formatDate(v.valuation_date)} · ${v.kind === 'eod' ? 'итог дня' : 'внутри дня'} · ${new Date(v.calculated_at).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })}`
}

const assembly = computed(() => {
  const b = bd.value
  if (!b) return []
  const t = b.totals
  const n6 = (v: number) => num(v, 9)
  return [
    { label: 'Нога защиты на ед. номинала', formula: '(1 − R) · Σ ∫PλQ', value: t.v_prot, text: n6(t.v_prot) },
    { label: 'RPV01 грязный', formula: `Σ α·DF·Q (${num(t.rpv01_coupons, 6)}) + Σ AoD (${num(t.rpv01_aod, 6)})`, value: t.rpv01_dirty, text: n6(t.rpv01_dirty) },
    { label: 'Премиальная нога на ед.', formula: 'c · RPV01 грязный', value: t.premium_unit, text: n6(t.premium_unit) },
    { label: 'PV грязная на ед.', formula: 'V_prot − c · RPV01', value: t.pv_dirty_unit, text: n6(t.pv_dirty_unit) },
    { label: 'Нога защиты, ₽', formula: 'знак · N · V_prot', value: t.protection_pv, text: money(t.protection_pv), money: true },
    { label: 'Премиальная нога, ₽', formula: '−знак · N · c · RPV01', value: t.premium_pv, text: money(t.premium_pv), money: true },
    { label: 'NPV, ₽', formula: 'знак · N · PV', value: t.npv, text: money(t.npv), money: true, total: true },
    { label: 'Накопленный купон, ₽', formula: '−знак · N · c · α · DF(расчёты)', value: t.accrued, text: money(t.accrued), money: true },
    { label: 'Чистая стоимость, ₽', formula: 'NPV − накопленный купон', value: t.clean, text: money(t.clean), money: true, total: true },
    { label: 'RPV01 чистый', formula: 'RPV01 грязный − α · DF(расчёты)', value: t.rpv01_clean, text: n6(t.rpv01_clean) },
    { label: 'Par spread остатка, б.п.', formula: 'V_prot / RPV01 чистый', value: t.par_spread_bp, text: num(t.par_spread_bp, 4) },
    { label: 'CS01, ₽', formula: 'знак · N · RPV01 чистый · 1 б.п.', value: t.cs01, text: money(t.cs01), money: true },
  ]
})

function periodClass({ row }: { row: TradeBreakdownPeriod }) {
  return row.state === 'past' ? 'past-row' : row.state === 'current' ? 'current-row' : ''
}

function premiumSummary({ columns }: { columns: unknown[] }) {
  const b = bd.value!
  const s = (k: keyof TradeBreakdownPeriod) => b.periods.reduce((a, r) => a + ((r[k] as number | undefined) ?? 0), 0)
  return columns.map((_, i) =>
    i === 0 ? 'Итого' : i === 9 ? num(s('pv_unit'), 6) : i === 10 ? num(s('aod_unit'), 6) : i === 11 ? money(s('pv_amount')) : i === 12 ? money(s('aod_amount')) : '')
}

function protectionSummary({ columns }: { columns: unknown[] }) {
  const b = bd.value!
  return columns.map((_, i) => (i === 0 ? 'Итого' : i === 8 ? num(b.totals.protection_integral, 9) : i === 9 ? money(b.totals.protection_pv) : ''))
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    bd.value = await api.trades.breakdown(props.tradeId, props.modelValue)
  } catch (e: any) {
    bd.value = null
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function exportExcel() {
  exporting.value = true
  try {
    await api.trades.breakdownExcel(props.tradeId, bd.value?.valuation.id ?? props.modelValue)
  } catch (e: any) {
    ElMessage.error(e.message)
  } finally {
    exporting.value = false
  }
}

watch(() => [props.tradeId, props.modelValue, props.reloadKey], load, { immediate: true })
</script>

<style scoped>
.card-head {
  display: flex;
  align-items: center;
  gap: 10px;
}
.spacer {
  flex: 1;
}
.grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}
.section {
  font-weight: 600;
  margin-bottom: 8px;
}
.terms {
  display: grid;
  grid-template-columns: 150px 1fr;
  gap: 6px 12px;
  margin: 0;
  font-size: 13px;
}
.terms dt {
  color: var(--el-text-color-secondary);
}
.terms dd {
  margin: 0;
}
.assembly {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.assembly td {
  padding: 4px 6px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.assembly .formula {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.assembly .val {
  text-align: right;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.assembly tr.total td {
  font-weight: 600;
}
.muted {
  color: var(--el-text-color-secondary);
}
.small {
  font-size: 12px;
}
.mt {
  margin-top: 10px;
}
.mb {
  margin-bottom: 10px;
}
.pos {
  color: var(--el-color-success);
}
.neg {
  color: var(--el-color-danger);
}
.manual {
  margin-left: 4px;
  color: var(--el-color-warning);
}
:deep(.past-row) td {
  color: var(--el-text-color-placeholder);
}
:deep(.current-row) td {
  background: var(--el-color-primary-light-9) !important;
}
</style>
