<template>
  <div class="series">
    <div class="series-tools">
      <el-switch v-model="otrOnly" active-text="Только OTR" />
      <span class="meta" aria-live="polite">Серий СПФИ {{ shown }} из {{ total }}<template v-if="models"> · Только модель ({{ models }})</template></span>
      <span class="legend"><i />On-the-run</span>
      <span class="meta">Жирным выделен PUF при стандартном купоне</span>
    </div>
    <div v-if="shown || models" class="scroll">
      <table aria-label="Модельные котировки квартальных контрактов CDS">
        <thead>
          <tr>
            <th>Тикер</th><th>Погашение</th><th>Статус</th>
            <th v-for="cp in coupons" :key="cp" class="number" title="Единоразовая премия в процентах номинала. Плюс означает, что платит покупатель защиты.">PUF {{ cp }} б.п., %</th>
            <th class="number" title="Котируемый спред при стандартном купоне">QS, б.п.</th><th class="number">Par, б.п.</th>
            <th class="number">Дожитие</th><th class="number">RPV01 чист.</th>
            <template v-if="detail">
              <th class="number">Par облигаций, б.п.</th><th class="number">Базис, б.п.</th><th class="number">λ участка, %</th>
            </template>
          </tr>
        </thead>
        <tbody v-for="group in sections" :key="group.code">
          <tr v-if="!detail" class="group">
            <th :colspan="7 + coupons.length" scope="rowgroup">
              <router-link :to="`/credit/cds/${encodeURIComponent(group.code)}`">{{ group.code }} · {{ group.name }}</router-link>
              <span :class="{ stale: today && group.date !== today }">Кривая на {{ formatDate(group.date) }}</span>
              <span>Купон {{ group.coupon }} б.п.</span>
              <span>{{ rollTitle(group.roll) }} ролл</span>
              <span v-if="group.inactive" class="stale">Неактивно</span>
              <el-tooltip v-if="group.warnings.length" placement="top">
                <template #content><div v-for="w of group.warnings" :key="w">{{ w }}</div></template>
                <span class="stale">⚠ {{ group.warnings.length }}</span>
              </el-tooltip>
            </th>
          </tr>
          <tr v-for="row in group.rows" :key="row.maturity" :class="{ otr: row.on_the_run }">
            <td>
              <router-link :to="calculator(group, row)" :title="`Открыть ${row.ticker || group.code} в калькуляторе`">
                <span v-if="row.model_only" class="model" title="Срок за пределами сетки СПФИ">Только модель</span>
                <template v-else>{{ row.ticker }}</template>
              </router-link>
            </td>
            <td>{{ formatDate(row.maturity) }}</td>
            <td>
              <span v-if="row.on_the_run" class="tag">OTR · {{ row.tenor }}</span>
              <span v-if="row.dropped" class="stale" title="Узел исключён из калибровки"> ⚠</span>
            </td>
            <td v-for="cp in coupons" :key="cp" class="number" :class="{ standard: cp === group.coupon }">
              {{ row.puf[cp] == null ? '—' : num(row.puf[cp] * 100, 4) }}
            </td>
            <td class="number">{{ num(row.qs_bp, 2) }}</td>
            <td class="number">{{ num(row.par_spread_bp, 2) }}</td>
            <td class="number">{{ num(row.survival * 100, 2) }}%</td>
            <td class="number">{{ num(row.rpv01_clean, 4) }}</td>
            <template v-if="detail">
              <td class="number">{{ num(row.par_bond_bp, 2) }}</td>
              <td class="number">{{ row.basis_bp == null ? '—' : num(row.basis_bp, 1) }}</td>
              <td class="number">{{ row.dropped ? 'искл.' : row.lambda == null ? '—' : num(row.lambda * 100, 3) }}</td>
            </template>
          </tr>
        </tbody>
      </table>
    </div>
    <el-empty v-else :image-size="64" :description="otrOnly ? 'Нет подходящих серий OTR' : 'Для выбранных контрольных лиц ещё нет котировок'" />
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { formatDate } from '@cds/platform'
import { num } from '../format'
import type { CdsSeriesGroup, CdsSeriesQuote } from '../types'

const props = defineProps<{ groups: CdsSeriesGroup[]; detail?: boolean; today?: string }>()
const otrOnly = defineModel<boolean>('otrOnly', { default: false })
const rollTitle = (roll: CdsSeriesGroup['roll']) => roll === 'quarterly' ? 'Квартальный' : 'Полугодовой'
const coupons = computed(() => [...new Set(props.groups.flatMap(g => Object.keys(g.rows[0]?.puf ?? {}).map(Number)))].sort((a, b) => a - b))
const total = computed(() => props.groups.reduce((n, g) => n + g.rows.filter(r => r.ticker).length, 0))
const sections = computed(() => props.groups.map(group => ({
  ...group, rows: group.rows.filter(r => !otrOnly.value || r.on_the_run),
})).filter(group => group.rows.length))
const shown = computed(() => sections.value.reduce((n, g) => n + g.rows.filter(r => !r.model_only).length, 0))
const models = computed(() => sections.value.reduce((n, g) => n + g.rows.filter(r => r.model_only).length, 0))

function calculator(group: CdsSeriesGroup, row: CdsSeriesQuote) {
  return { path: '/credit/cds/calculator', query: {
    entity: group.code, maturity: row.maturity, coupon: group.coupon, as_of_date: group.date,
    version: group.version ?? undefined, ticker: row.ticker ?? undefined,
  } }
}
</script>

<style scoped>
.series-tools { display: flex; align-items: center; gap: 6px 18px; flex-wrap: wrap; margin-bottom: 9px; }
.meta, .legend { color: var(--el-text-color-regular); font-size: 12px; }
.legend { display: inline-flex; align-items: center; gap: 6px; }
.legend i { width: 13px; height: 12px; background: #eaf4ff; border-left: 3px solid #2779c4; }
.scroll { overflow: auto; max-height: 68vh; border: 1px solid var(--el-border-color-lighter); border-radius: 5px; }
table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 13px; font-variant-numeric: tabular-nums; }
th, td { text-align: left; padding: 6px 11px; white-space: nowrap; border-bottom: 1px solid var(--el-border-color-lighter); }
th { font-weight: 600; color: #495a70; }
thead th { position: sticky; top: 0; background: #f6f8fb; z-index: 3; height: 34px; box-sizing: border-box; }
td { background: var(--el-bg-color); }
td:first-child, thead th:first-child { position: sticky; left: 0; }
td:first-child { z-index: 1; }
thead th:first-child { z-index: 4; }
.number { text-align: right; }
.group th { position: sticky; top: 34px; z-index: 2; background: #eff2f6; white-space: normal; }
.group span { margin-right: 18px; font-size: 12px; font-weight: 400; white-space: nowrap; }
.group a { margin-right: 18px; font-weight: 650; }
a { color: #1f4e79; text-decoration: none; }
a:hover { text-decoration: underline; }
.otr td { background: #eaf4ff; }
.otr td:first-child { box-shadow: inset 3px 0 #2779c4; }
.otr a, .tag, .otr .standard { color: #115da6; font-weight: 700; }
.standard { font-weight: 650; }
.stale, .model { color: #945210; font-weight: 600; }
tbody tr:hover td { background: #dfeefd; }
</style>
