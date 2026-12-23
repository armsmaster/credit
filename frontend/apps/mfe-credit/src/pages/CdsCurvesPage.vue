<template>
  <div>
    <div class="page-toolbar">
      <h2>CDS-кривые</h2>
      <div class="spacer" />
      <el-date-picker v-model="exportDate" type="date" value-format="YYYY-MM-DD" style="width: 150px" :clearable="false" />
      <el-tooltip content="Итоги дня для position keeping системы: дисконт-факторы, дожитие и hazard rate по месяцам, CDS-котировки по срокам">
        <el-button :loading="exporting" @click="exportDaily"><el-icon><Download /></el-icon>&nbsp;Файл для position keeping</el-button>
      </el-tooltip>
      <el-tooltip content="Котировки по срокам и квартальным сериям СПФИ. Описание открытого API и проверка запросов в Swagger">
        <el-button tag="a" href="/api/credit/public/docs" target="_blank" rel="noopener"><el-icon><Link /></el-icon>&nbsp;API модельных цен</el-button>
      </el-tooltip>
      <el-button v-if="isOperator" type="primary" @click="openDialog(null)"><el-icon><Plus /></el-icon>&nbsp;Контрольное лицо</el-button>
    </div>
    <div class="toolbar">
      <el-radio-group v-model="view" size="default" aria-label="Вид котировок">
        <el-radio-button value="series">Квартальная сетка</el-radio-button>
        <el-radio-button value="summary">Сводка</el-radio-button>
      </el-radio-group>
      <span class="muted small">Модельные цены · {{ roll === 'quarterly' ? 'квартальный' : 'полугодовой' }} ролл</span>
      <div class="spacer" />
      <el-button size="small" :loading="loading" @click="load"><el-icon><Refresh /></el-icon>&nbsp;Обновить</el-button>
    </div>
    <div v-if="items.length" class="entities" role="group" aria-label="Фильтр по контрольным лицам">
      <button type="button" :aria-pressed="!selected.length" @click="selected = []">Все</button>
      <el-tooltip v-for="e in items" :key="e.code" :content="e.name + (e.state ? '' : ' · нет расчёта')" placement="top">
        <button type="button" :aria-pressed="selected.includes(e.code)" @click="toggle(e.code)">
          {{ e.exchange_code || e.code }}<span v-if="!e.state || !e.is_active"> · {{ !e.state ? 'нет цен' : 'неактивно' }}</span>
        </button>
      </el-tooltip>
    </div>
    <el-alert v-if="!loading && !items.length" type="info" :closable="false" show-icon class="mb"
      title="Добавьте контрольное лицо и выберите кредитную кривую, по которой оно оценивается." />
    <div v-show="view === 'series'" v-loading="loading" class="board">
      <div v-if="missing.length" class="missing">
        Нет расчёта
        <router-link v-for="e in missing" :key="e.code" :to="`/credit/cds/${encodeURIComponent(e.code)}`">{{ e.code }}</router-link>
      </div>
      <CdsSeriesTable v-if="items.length" v-model:otr-only="otrOnly" :groups="groups" :today="today" />
    </div>
    <el-table v-if="view === 'summary'" v-loading="loading" :data="filtered" stripe @row-click="(r: CdsEntity) => router.push(`/credit/cds/${encodeURIComponent(r.code)}`)">
      <el-table-column label="Контрольное лицо" min-width="200">
        <template #default="{ row }">
          <b>{{ row.code }}</b> <span class="muted">{{ row.name }}</span>
          <el-tag v-if="!row.is_active" size="small" type="info">неактивно</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="credit_curve_code" label="Кредитная кривая" width="140" />
      <el-table-column label="Купон" width="70" align="right"><template #default="{ row }">{{ row.standard_coupon_bp }}</template></el-table-column>
      <el-table-column label="RR" width="70" align="right">
        <template #default="{ row }">{{ row.state ? Math.round(row.state.recovery * 100) + '%' : '—' }}</template>
      </el-table-column>
      <el-table-column label="Кривая на" width="170">
        <template #default="{ row }">
          <template v-if="row.state">
            {{ formatDate(row.state.as_of_date) }}
            <el-tag v-if="row.state.as_of_date === today" size="small" type="success">сегодня</el-tag>
            <div class="muted small">{{ row.state.trigger_title }}</div>
          </template>
          <span v-else class="muted">не рассчитана</span>
        </template>
      </el-table-column>
      <el-table-column v-for="t in shownTenors" :key="t" :label="`${t} par / PUF`" width="125" align="right">
        <template #header>
          <el-tooltip :content="`Par spread, б.п. / PUF при стандартном купоне, %`"><span>{{ t }} par / PUF</span></el-tooltip>
        </template>
        <template #default="{ row }">
          <template v-if="tenorOf(row, t)">
            <b>{{ num(tenorOf(row, t)!.par_spread_bp, 1) }}</b>
            <div class="muted small">{{ num((tenorOf(row, t)!.puf[String(row.state?.standard_coupon_bp ?? row.standard_coupon_bp)] ?? 0) * 100, 4) }}%</div>
            <span v-if="isModelOnly(row, t)" class="small model">Только модель</span>
          </template>
        </template>
      </el-table-column>
      <el-table-column label="" width="90" align="center">
        <template #default="{ row }">
          <el-tooltip v-if="row.state?.warnings?.length" placement="top">
            <template #content><div v-for="w in row.state.warnings" :key="w">{{ w }}</div></template>
            <el-icon color="var(--el-color-warning)"><WarningFilled /></el-icon>
          </el-tooltip>
          <el-button v-if="isOperator" size="small" circle @click.stop="openDialog(row)"><el-icon><EditPen /></el-icon></el-button>
        </template>
      </el-table-column>
    </el-table>
    <CdsEntityDialog :open="dialogOpen" :entity="editing" :tenors="tenors" @close="dialogOpen = false" @saved="load" />
  </div>
</template>

<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { formatDate, getPlatform, Role } from '@cds/platform'

import { api } from '../api'
import CdsEntityDialog from '../components/CdsEntityDialog.vue'
import CdsSeriesTable from '../components/CdsSeriesTable.vue'
import { num } from '../format'
import type { CdsEntity, CdsSeriesGroup, CdsSettings } from '../types'

const router = useRouter()
const route = useRoute()
const isOperator = getPlatform().hasRole(Role.Operator)
const items = ref<CdsEntity[]>([])
const view = ref<'series' | 'summary'>(route.query.view === 'summary' ? 'summary' : 'series')
const selected = ref<string[]>([route.query.entity].flat().filter((x): x is string => !!x))
const otrOnly = ref(route.query.otr === '1')
watch([selected, otrOnly, view], () => {
  // Replace the current history entry so Back from the calculator restores the same board.
  void router.replace({ query: { ...route.query, entity: selected.value.length ? selected.value : undefined,
    otr: otrOnly.value ? '1' : undefined, view: view.value === 'summary' ? 'summary' : undefined } })
})
const roll = ref<CdsSettings['roll']>('semiannual')
const filtered = computed(() => items.value.filter(e => !selected.value.length || selected.value.includes(e.code)))
const missing = computed(() => filtered.value.filter(e => !e.state))
const groups = computed<CdsSeriesGroup[]>(() => filtered.value.flatMap(e => {
  const state = e.state
  if (!state?.series) return []
  return [{ code: e.code, name: e.name, date: state.as_of_date, rows: state.series, inactive: !e.is_active,
    coupon: state.standard_coupon_bp ?? e.standard_coupon_bp, roll: state.roll ?? roll.value, warnings: state.warnings }]
}))

function toggle(code: string) {
  selected.value = selected.value.includes(code) ? selected.value.filter(c => c !== code) : [...selected.value, code]
}
const loading = ref(false)
const today = ref('')
const tenors = ref<string[]>(['6M', '1Y', '2Y', '3Y', '4Y', '5Y'])
const shownTenors = ['1Y', '3Y', '5Y']
const exportDate = ref('')
const exporting = ref(false)
const dialogOpen = ref(false)
const editing = ref<CdsEntity | null>(null)

const tenorOf = (row: CdsEntity, t: string) => row.state?.tenors.find((x) => x.tenor === t)
const isModelOnly = (row: CdsEntity, t: string) => row.state?.series?.some(r => r.tenor === t && r.model_only)

async function load() {
  loading.value = true
  try {
    const [meta, list] = await Promise.all([api.cds.meta(), api.cds.entities(true)])
    today.value = meta.today
    roll.value = meta.settings.roll
    if (selected.value.some(code => !list.some(e => e.code === code))) {
      selected.value = selected.value.filter(code => list.some(e => e.code === code))
    }
    tenors.value = meta.settings.tenors
    if (!exportDate.value) exportDate.value = meta.today
    items.value = list
  } catch (e: any) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function openDialog(e: CdsEntity | null) {
  editing.value = e
  dialogOpen.value = true
}

async function exportDaily() {
  exporting.value = true
  try {
    await api.cds.excel.daily(exportDate.value)
  } catch (e: any) {
    ElMessage.error(e.message)
  } finally {
    exporting.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.toolbar, .entities, .missing { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-bottom: 12px; }
.board { background: var(--el-bg-color); padding: 6px 14px 14px; border: 1px solid var(--el-border-color-lighter); border-radius: 6px; }
.missing { margin-top: 8px; font-size: 13px; color: var(--el-text-color-regular); }
.entities { gap: 6px; }
.entities button { font: inherit; font-size: 13px; font-weight: 500; border: 1px solid var(--el-border-color); border-radius: 5px; padding: 6px 12px; background: var(--el-bg-color); color: var(--el-text-color-regular); cursor: pointer; }
.entities button:hover { border-color: var(--el-color-primary); }
.entities button[aria-pressed=true] { border-color: #2468a3; color: #fff; background: #2468a3; }
.entities button span { font-size: 11px; }
.model { color: #945210; }
.page-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}
.page-toolbar h2 {
  margin: 0;
}
.spacer {
  flex: 1;
}
.muted {
  color: var(--el-text-color-secondary);
}
.small {
  font-size: 12px;
}
.mb {
  margin-bottom: 12px;
}
:deep(.el-table__row) {
  cursor: pointer;
}
</style>
