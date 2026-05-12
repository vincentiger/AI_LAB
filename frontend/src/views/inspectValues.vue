<template>
  <div class="p-3 sm:p-5 max-w-[1600px] mx-auto">
    <!-- 頁首 -->
    <div class="flex flex-col gap-3 md:flex-row md:items-start md:justify-between mb-4">
      <div>
        <div class="text-2xl font-bold tracking-wide">QET-15-01 尺寸原始記錄表</div>
        <div class="text-sm text-gray-500 mt-1">
          支援多個測試項目、20/30筆量測值、可匯出 Word
        </div>
      </div>

      <div class="flex flex-wrap gap-2">
        <el-button @click="newForm" plain>新增</el-button>
        <el-button :loading="state.saving" type="primary" @click="saveForm">儲存</el-button>
        <el-button :disabled="!state.formId" :loading="state.exporting" @click="exportDocx">
          匯出 Word
        </el-button>
        <el-button :disabled="!state.formId" @click="copyForm" plain>複製表單</el-button>
      </div>
    </div>

    <!-- 表單主資料 -->
    <el-card shadow="never" class="mb-4 rounded-2xl">
      <template #header>
        <div class="font-semibold">委託主檔</div>
      </template>

      <div class="grid grid-cols-1 md:grid-cols-[minmax(0,280px)_auto] gap-3 items-end">
        <el-form-item label="委託編號（lab_no）">
          <el-input v-model="state.header.entrust_no" placeholder="輸入 lab_no 後帶入" />
        </el-form-item>

        <div class="flex gap-2">
          <el-button @click="loadLabOrder" :loading="state.orderLoading">帶入委託資料</el-button>
          <el-button plain @click="state.searchDialogVisible = true">搜尋委託單</el-button>
          <el-button plain @click="clearLinkedOrder">清除帶入</el-button>
        </div>
      </div>

      <div v-if="state.linkedOrder.lab_no" class="mt-3 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
        <el-form-item label="委託顧客">
          <el-input :model-value="state.linkedOrder.customer_name" readonly />
        </el-form-item>
        <el-form-item label="聯絡人">
          <el-input :model-value="state.linkedOrder.contact_name" readonly />
        </el-form-item>
        <el-form-item label="聯絡電話">
          <el-input :model-value="state.linkedOrder.contact_tel" readonly />
        </el-form-item>
        <el-form-item label="E-mail">
          <el-input :model-value="state.linkedOrder.contact_email" readonly />
        </el-form-item>
        <el-form-item label="訂單號碼">
          <el-input :model-value="state.linkedOrder.order_no" readonly />
        </el-form-item>
        <el-form-item label="測試件品名">
          <el-input :model-value="state.linkedOrder.sample_desc" readonly />
        </el-form-item>
        <el-form-item label="測試件規格">
          <el-input :model-value="state.linkedOrder.sample_spec" readonly />
        </el-form-item>
        <el-form-item label="材質編號">
          <el-input :model-value="state.linkedOrder.material_no" readonly />
        </el-form-item>
      </div>
    </el-card>

    <el-card shadow="never" class="mb-4 rounded-2xl">
      <template #header>
        <div class="font-semibold">基本資料</div>
      </template>

      <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
        <el-form-item label="表單編號">
          <el-input v-model="state.header.form_no" placeholder="儲存後自動產生 / 或由後端帶回" />
        </el-form-item>

        <el-form-item label="委託編號">
          <el-input v-model="state.header.entrust_no" />
        </el-form-item>

        <el-form-item label="品名">
          <el-input v-model="state.header.product_name" />
        </el-form-item>

        <el-form-item label="規格">
          <el-input v-model="state.header.specification" />
        </el-form-item>

        <el-form-item label="鍍別">
          <el-input v-model="state.header.plating_type" />
        </el-form-item>

        <el-form-item label="尺寸依據標準">
          <el-input v-model="state.header.dimension_standard" />
        </el-form-item>

        <el-form-item label="圖號">
          <el-input v-model="state.header.drawing_no" />
        </el-form-item>

        <el-form-item label="法規">
          <el-input v-model="state.header.regulation" />
        </el-form-item>

        <el-form-item label="批號">
          <el-input v-model="state.header.lot_no" />
        </el-form-item>

        <el-form-item label="批量">
          <el-input-number v-model="state.header.lot_qty" :min="0" class="w-full" />
        </el-form-item>

        <el-form-item label="材質">
          <el-input v-model="state.header.material" />
        </el-form-item>

        <el-form-item label="製造廠商">
          <el-input v-model="state.header.manufacturer" />
        </el-form-item>

        <el-form-item label="尺寸單位">
          <el-select v-model="state.header.size_unit" class="w-full">
            <el-option label="mm" value="mm" />
            <el-option label="inch" value="inch" />
          </el-select>
        </el-form-item>

        <el-form-item label="溫度(°C)">
          <el-input-number v-model="state.header.env_temp" :precision="2" class="w-full" />
        </el-form-item>

        <el-form-item label="相對濕度(%)">
          <el-input-number v-model="state.header.env_humidity" :precision="2" class="w-full" />
        </el-form-item>

        <el-form-item label="抽樣計劃">
          <el-input v-model="state.header.sampling_plan" />
        </el-form-item>

        <el-form-item label="測試日期">
          <el-date-picker
            v-model="state.header.test_date"
            type="date"
            value-format="YYYY-MM-DD"
            format="YYYY-MM-DD"
            class="w-full"
          />
        </el-form-item>

        <el-form-item label="完成日期">
          <el-date-picker
            v-model="state.header.completed_date"
            type="date"
            value-format="YYYY-MM-DD"
            format="YYYY-MM-DD"
            class="w-full"
          />
        </el-form-item>

        <el-form-item label="填表日期">
          <el-date-picker
            v-model="state.header.filled_date"
            type="date"
            value-format="YYYY-MM-DD"
            format="YYYY-MM-DD"
            class="w-full"
          />
        </el-form-item>

        <el-form-item label="測試者">
          <el-input v-model="state.header.tester" />
        </el-form-item>

        <el-form-item label="審查者">
          <el-input v-model="state.header.reviewer" />
        </el-form-item>

        <el-form-item label="總判定">
          <el-select v-model="state.header.final_result" class="w-full">
            <el-option label="PENDING" value="PENDING" />
            <el-option label="PASS" value="PASS" />
            <el-option label="FAIL" value="FAIL" />
          </el-select>
        </el-form-item>
      </div>

      <div class="mt-3">
        <el-form-item label="備註">
          <el-input v-model="state.header.remarks" type="textarea" :rows="2" />
        </el-form-item>
      </div>
    </el-card>

    <!-- 測試項目工具列 -->
    <el-card shadow="never" class="mb-4 rounded-2xl">
      <div class="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div class="flex flex-wrap items-center gap-2">
          <div class="font-semibold">測試項目</div>
          <el-tag type="info">共 {{ state.items.length }} 項</el-tag>
          <el-tag type="success">量測欄位 {{ state.measureCount }} 筆</el-tag>
        </div>

        <div class="flex flex-wrap gap-2">
          <el-radio-group v-model="state.measureCount" @change="handleMeasureCountChange">
            <el-radio-button :label="20">20筆</el-radio-button>
            <el-radio-button :label="30">30筆</el-radio-button>
          </el-radio-group>

          <el-button type="primary" @click="addItem()">新增測試項目</el-button>
          <el-button @click="bulkFillItemNames" plain>自動填 A/B/C...</el-button>
        </div>
      </div>
    </el-card>

    <div class="grid grid-cols-1 xl:grid-cols-[420px_minmax(0,1fr)] gap-4">
      <!-- 左側：測試項目清單 -->
      <el-card shadow="never" class="rounded-2xl">
        <template #header>
          <div class="font-semibold">項目清單</div>
        </template>

        <div class="flex flex-col gap-3">
          <div
            v-for="(item, idx) in state.items"
            :key="item._rowKey"
            class="border rounded-2xl p-3 cursor-pointer transition"
            :class="idx === state.activeItemIndex ? 'border-blue-500 bg-blue-50' : 'border-gray-200 hover:border-gray-300'"
            @click="state.activeItemIndex = idx"
          >
            <div class="flex items-start justify-between gap-2">
              <div class="min-w-0 flex-1">
                <div class="font-semibold truncate">
                  {{ item.item_name || `測試項目 ${idx + 1}` }}
                </div>
                <div class="text-xs text-gray-500 mt-1 truncate">
                  標準值：{{ item.std_value || '-' }}
                </div>
                <div class="text-xs text-gray-500 truncate">
                  量具：{{ item.gauge_no || '-' }}
                </div>
              </div>

              <div class="flex flex-col gap-1 items-end shrink-0">
                <el-tag size="small" :type="resultTagType(item.result)">
                  {{ item.result || 'PENDING' }}
                </el-tag>
                <span class="text-[11px] text-gray-400">#{{ idx + 1 }}</span>
              </div>
            </div>

            <div class="mt-3 grid grid-cols-3 gap-2">
              <el-button size="small" @click.stop="duplicateItem(idx)">複製</el-button>
              <el-button size="small" @click.stop="clearMeasurements(idx)">清空量測</el-button>
              <el-button size="small" type="danger" plain @click.stop="removeItem(idx)">刪除</el-button>
            </div>
          </div>

          <div v-if="!state.items.length" class="text-sm text-gray-500 border border-dashed rounded-2xl p-6 text-center">
            尚無測試項目，請先新增
          </div>
        </div>
      </el-card>

      <!-- 右側：目前編輯的項目 -->
      <el-card shadow="never" class="rounded-2xl">
        <template #header>
          <div class="flex items-center justify-between gap-3">
            <div class="font-semibold">
              編輯測試項目
              <span v-if="currentItem" class="text-gray-500 font-normal ml-2">
                {{ currentItem.item_name || `第 ${state.activeItemIndex + 1} 項` }}
              </span>
            </div>

            <div class="flex gap-2" v-if="currentItem">
              <el-button size="small" @click="pasteFromClipboardPrompt">貼上量測值</el-button>
              <el-button size="small" @click="fillInspectQtyByMeasureCount">檢驗數=欄位數</el-button>
            </div>
          </div>
        </template>

        <div v-if="currentItem">
          <!-- 項目基本資訊 -->
          <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3 mb-4">
            <el-form-item label="項次">
              <el-input-number v-model="currentItem.seq_no" :min="1" class="w-full" />
            </el-form-item>

            <el-form-item label="測試項目">
              <el-input v-model="currentItem.item_name" placeholder="例如 A / B / 外徑 / 厚度" />
            </el-form-item>

            <el-form-item label="判定">
              <el-select v-model="currentItem.result" class="w-full">
                <el-option label="PENDING" value="PENDING" />
                <el-option label="PASS" value="PASS" />
                <el-option label="FAIL" value="FAIL" />
              </el-select>
            </el-form-item>

            <el-form-item label="標準值">
              <el-input v-model="currentItem.std_value" placeholder="例如 10±0.05" />
            </el-form-item>

            <el-form-item label="實測值">
              <el-input v-model="currentItem.actual_value" placeholder="例如 9.98" />
            </el-form-item>

            <el-form-item label="量具／編號">
              <el-input v-model="currentItem.gauge_no" />
            </el-form-item>

            <el-form-item label="檢驗數">
              <el-input-number v-model="currentItem.inspect_qty" :min="0" class="w-full" />
            </el-form-item>

            <el-form-item label="平均值">
              <el-input :model-value="itemAvg(currentItem)" readonly />
            </el-form-item>

            <el-form-item label="最大值 / 最小值">
              <el-input :model-value="`${itemMax(currentItem)} / ${itemMin(currentItem)}`" readonly />
            </el-form-item>
          </div>

          <div class="mb-4">
            <el-form-item label="備註">
              <el-input v-model="currentItem.remark" type="textarea" :rows="2" />
            </el-form-item>
          </div>

          <!-- 貼上區 -->
          <el-card shadow="never" class="mb-4 border-dashed">
            <template #header>
              <div class="font-semibold">快速貼上量測值</div>
            </template>

            <div class="text-sm text-gray-500 mb-2">
              可直接貼上 Excel 的一列或一欄，例如以 Tab、換行、逗號、空白分隔。
            </div>

            <div class="flex flex-col gap-2">
              <el-input
                v-model="state.pasteText"
                type="textarea"
                :rows="4"
                placeholder="例如：9.98 9.99 10.00 ... 或一行一筆"
              />
              <div class="flex flex-wrap gap-2">
                <el-button @click="applyPasteText">套用到本項</el-button>
                <el-button @click="state.pasteText = ''" plain>清空</el-button>
              </div>
            </div>
          </el-card>

          <!-- 量測輸入 -->
          <el-card shadow="never" class="border-dashed">
            <template #header>
              <div class="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
                <div class="font-semibold">量測值輸入（{{ state.measureCount }} 筆）</div>
                <div class="text-xs text-gray-500">
                  支援手機版；每格都可個別輸入，也可用上方批次貼上
                </div>
              </div>
            </template>

            <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-6 gap-3">
              <div
                v-for="(v, i) in currentItem.measurements"
                :key="`${currentItem._rowKey}-m-${i}`"
                class="border rounded-2xl p-3 bg-white"
              >
                <div class="text-xs text-gray-500 mb-2">{{ i + 1 }}</div>
                <el-input
                  v-model="currentItem.measurements[i]"
                  inputmode="decimal"
                  clearable
                  @input="syncActualValue(currentItem)"
                />
              </div>
            </div>
          </el-card>
        </div>

        <div v-else class="text-sm text-gray-500 p-8 text-center border border-dashed rounded-2xl">
          請先新增測試項目
        </div>
      </el-card>
    </div>

    <!-- 下方摘要 -->
    <el-card shadow="never" class="mt-4 rounded-2xl">
      <template #header>
        <div class="font-semibold">摘要</div>
      </template>

      <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div class="border rounded-2xl p-4">
          <div class="text-sm text-gray-500">表單編號</div>
          <div class="text-lg font-semibold mt-1">{{ state.header.form_no || '-' }}</div>
        </div>

        <div class="border rounded-2xl p-4">
          <div class="text-sm text-gray-500">測試項目數</div>
          <div class="text-lg font-semibold mt-1">{{ state.items.length }}</div>
        </div>

        <div class="border rounded-2xl p-4">
          <div class="text-sm text-gray-500">總判定</div>
          <div class="text-lg font-semibold mt-1">{{ state.header.final_result || 'PENDING' }}</div>
        </div>
      </div>
    </el-card>

    <el-dialog v-model="state.searchDialogVisible" title="搜尋委託單" width="960px">
      <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
        <el-form-item label="Part No.">
          <el-input v-model="state.searchForm.part_no" clearable />
        </el-form-item>
        <el-form-item label="圖號">
          <el-input v-model="state.searchForm.drawing_no" clearable />
        </el-form-item>
        <el-form-item label="尺寸">
          <el-input v-model="state.searchForm.sample_spec" clearable />
        </el-form-item>
      </div>

      <div class="flex gap-2 mb-4">
        <el-button type="primary" @click="searchLabOrdersAction" :loading="state.searchLoading">搜尋</el-button>
        <el-button plain @click="resetSearchForm">清除條件</el-button>
      </div>

      <el-table :data="state.searchResults" border height="360">
        <el-table-column prop="lab_no" label="委託編號" min-width="160" />
        <el-table-column prop="part_no" label="Part No." min-width="140" />
        <el-table-column prop="drawing_no" label="圖號" min-width="140" />
        <el-table-column prop="sample_spec" label="尺寸" min-width="160" />
        <el-table-column prop="customer_name" label="客戶" min-width="180" />
        <el-table-column prop="sample_desc" label="品名" min-width="180" />
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="selectSearchedOrder(row)">帶入</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { fetchLabOrderByLabNo, searchLabOrders } from '@/utils/labOrder'

const API_BASE = (import.meta.env.BASE_URL || '/').replace(/\/?$/, '/')
const api = (p) => `${window.location.origin}${API_BASE}${String(p).replace(/^\/+/, '')}`
const route = useRoute()

const todayStr = () => {
  const d = new Date()
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${dd}`
}

const nextRowKey = () => `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`

function createItem(seqNo = 1, measureCount = 20) {
  return {
    _rowKey: nextRowKey(),
    seq_no: seqNo,
    item_name: '',
    std_value: '',
    actual_value: '',
    gauge_no: '',
    inspect_qty: measureCount,
    result: 'PENDING',
    remark: '',
    measurements: Array(measureCount).fill('')
  }
}

const state = reactive({
  formId: '',
  saving: false,
  exporting: false,
  loading: false,
  orderLoading: false,
  searchLoading: false,
  searchDialogVisible: false,
  measureCount: 20,
  activeItemIndex: 0,
  pasteText: '',
  searchForm: {
    part_no: '',
    drawing_no: '',
    sample_spec: '',
  },
  searchResults: [],
  linkedOrder: {
    lab_no: '',
    customer_name: '',
    contact_name: '',
    contact_tel: '',
    contact_email: '',
    order_no: '',
    sample_desc: '',
    sample_spec: '',
    material_no: '',
  },
  header: {
    form_no: '',
    entrust_no: '',
    product_name: '',
    specification: '',
    plating_type: '',
    dimension_standard: '',
    drawing_no: '',
    regulation: '',
    lot_no: '',
    lot_qty: null,
    material: '',
    manufacturer: '',
    size_unit: 'mm',
    env_temp: null,
    env_humidity: null,
    sampling_plan: '無',
    test_date: todayStr(),
    completed_date: todayStr(),
    filled_date: todayStr(),
    tester: '',
    reviewer: '',
    final_result: 'PENDING',
    remarks: ''
  },
  items: [createItem(1, 20)]
})

const currentItem = computed(() => state.items[state.activeItemIndex] || null)

function resultTagType(v) {
  if (v === 'PASS') return 'success'
  if (v === 'FAIL') return 'danger'
  return 'info'
}

function normalizeMeasurements(arr, targetCount) {
  const x = Array.isArray(arr) ? [...arr] : []
  while (x.length < targetCount) x.push('')
  return x.slice(0, targetCount).map(v => v == null ? '' : String(v))
}

function handleMeasureCountChange(val) {
  state.items.forEach(item => {
    item.measurements = normalizeMeasurements(item.measurements, Number(val))
    if (!item.inspect_qty || item.inspect_qty < Number(val)) {
      item.inspect_qty = Number(val)
    }
  })
}

function addItem() {
  state.items.push(createItem(state.items.length + 1, state.measureCount))
  state.activeItemIndex = state.items.length - 1
}

function removeItem(idx) {
  if (state.items.length <= 1) {
    ElMessage.warning('至少保留一個測試項目')
    return
  }
  state.items.splice(idx, 1)
  state.items.forEach((it, i) => { it.seq_no = i + 1 })
  if (state.activeItemIndex >= state.items.length) {
    state.activeItemIndex = state.items.length - 1
  }
}

function duplicateItem(idx) {
  const src = state.items[idx]
  if (!src) return
  const cloned = JSON.parse(JSON.stringify(src))
  cloned._rowKey = nextRowKey()
  cloned.seq_no = idx + 2
  state.items.splice(idx + 1, 0, cloned)
  state.items.forEach((it, i) => { it.seq_no = i + 1 })
  state.activeItemIndex = idx + 1
}

function clearMeasurements(idx) {
  const item = state.items[idx]
  if (!item) return
  item.measurements = Array(state.measureCount).fill('')
  syncActualValue(item)
}

function bulkFillItemNames() {
  const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
  state.items.forEach((item, i) => {
    if (!item.item_name) item.item_name = letters[i] || `Item${i + 1}`
  })
}

function fillInspectQtyByMeasureCount() {
  if (!currentItem.value) return
  currentItem.value.inspect_qty = state.measureCount
}

function getNumericMeasurements(item) {
  return (item?.measurements || [])
    .map(v => String(v ?? '').trim())
    .filter(v => v !== '')
    .map(v => Number(v))
    .filter(v => !Number.isNaN(v))
}

function itemAvg(item) {
  const nums = getNumericMeasurements(item)
  if (!nums.length) return ''
  return (nums.reduce((a, b) => a + b, 0) / nums.length).toFixed(4)
}

function itemMin(item) {
  const nums = getNumericMeasurements(item)
  if (!nums.length) return ''
  return Math.min(...nums).toString()
}

function itemMax(item) {
  const nums = getNumericMeasurements(item)
  if (!nums.length) return ''
  return Math.max(...nums).toString()
}

function syncActualValue(item) {
  if (!item) return
  const avg = itemAvg(item)
  if (avg) item.actual_value = avg
}

function parsePasteValues(raw) {
  return String(raw || '')
    .replace(/\r/g, '\n')
    .split(/[\n\t,，;；\s]+/)
    .map(x => x.trim())
    .filter(Boolean)
}

function applyPasteText() {
  if (!currentItem.value) return
  const vals = parsePasteValues(state.pasteText)
  if (!vals.length) {
    ElMessage.warning('沒有可套用的量測值')
    return
  }

  const arr = Array(state.measureCount).fill('')
  vals.slice(0, state.measureCount).forEach((v, i) => {
    arr[i] = v
  })
  currentItem.value.measurements = arr
  currentItem.value.inspect_qty = Math.max(currentItem.value.inspect_qty || 0, vals.length)
  syncActualValue(currentItem.value)
  ElMessage.success(`已套用 ${Math.min(vals.length, state.measureCount)} 筆量測值`)
}

async function pasteFromClipboardPrompt() {
  try {
    const txt = await navigator.clipboard.readText()
    state.pasteText = txt || ''
    if (txt) {
      applyPasteText()
    } else {
      ElMessage.warning('剪貼簿沒有內容')
    }
  } catch {
    ElMessage.warning('無法直接讀取剪貼簿，請改用手動貼上')
  }
}

function buildPayload() {
  return {
    header: {
      ...state.header
    },
    items: state.items.map((item, idx) => ({
      seq_no: idx + 1,
      item_name: item.item_name,
      std_value: item.std_value,
      actual_value: item.actual_value,
      gauge_no: item.gauge_no,
      inspect_qty: item.inspect_qty,
      result: item.result,
      remark: item.remark,
      measurements: normalizeMeasurements(item.measurements, state.measureCount)
    }))
  }
}

function applyLabOrderToHeader(values = {}) {
  state.linkedOrder = {
    lab_no: values.lab_no || '',
    customer_name: values.customer_name || '',
    contact_name: values.contact_name || '',
    contact_tel: values.contact_tel || '',
    contact_email: values.contact_email || '',
    order_no: values.order_no || '',
    sample_desc: values.sample_desc || '',
    sample_spec: values.sample_spec || '',
    material_no: values.material_no || '',
  }

  state.header.entrust_no = values.lab_no || state.header.entrust_no
  state.header.product_name = values.sample_desc || state.header.product_name
  state.header.specification = values.sample_spec || state.header.specification
  state.header.lot_no = values.lot_no || state.header.lot_no
  state.header.lot_qty = values.production_qty ?? state.header.lot_qty
  state.header.material = values.material_no || state.header.material
  state.header.drawing_no = values?.report?.rule_drawing || state.header.drawing_no
  state.header.regulation = values?.report?.rule_spec || state.header.regulation
}

async function loadLabOrder(labNoArg = state.header.entrust_no) {
  const labNo = String(labNoArg || '').trim()
  if (!labNo) {
    ElMessage.warning('請先輸入委託編號')
    return
  }

  state.orderLoading = true
  try {
    const r = await fetchLabOrderByLabNo(labNo)
    applyLabOrderToHeader(r.form?.values || {})
    ElMessage.success(`已帶入委託單 ${labNo}`)
  } catch (e) {
    ElMessage.error(e.message || '帶入委託資料失敗')
  } finally {
    state.orderLoading = false
  }
}

function resetSearchForm() {
  state.searchForm.part_no = ''
  state.searchForm.drawing_no = ''
  state.searchForm.sample_spec = ''
  state.searchResults = []
}

async function searchLabOrdersAction() {
  const filters = {
    part_no: state.searchForm.part_no,
    drawing_no: state.searchForm.drawing_no,
    sample_spec: state.searchForm.sample_spec,
  }

  if (!Object.values(filters).some(v => String(v || '').trim())) {
    ElMessage.warning('請至少輸入 Part No.、圖號、尺寸 其中一項')
    return
  }

  state.searchLoading = true
  try {
    const r = await searchLabOrders(filters)
    state.searchResults = Array.isArray(r.rows) ? r.rows : []
    if (!state.searchResults.length) {
      ElMessage.warning('查無符合的委託單')
    }
  } catch (e) {
    ElMessage.error(e.message || '搜尋委託單失敗')
  } finally {
    state.searchLoading = false
  }
}

function selectSearchedOrder(row) {
  applyLabOrderToHeader(row?.values || {})
  state.searchDialogVisible = false
  ElMessage.success(`已帶入委託單 ${row?.lab_no || ''}`)
}

function clearLinkedOrder() {
  state.linkedOrder = {
    lab_no: '',
    customer_name: '',
    contact_name: '',
    contact_tel: '',
    contact_email: '',
    order_no: '',
    sample_desc: '',
    sample_spec: '',
    material_no: '',
  }
}

function hydrateFromResponse(data = {}) {
  const header = data.header || {}
  const items = Array.isArray(data.items) ? data.items : []

  Object.assign(state.header, {
    ...state.header,
    ...header,
    test_date: header.test_date || state.header.test_date || todayStr(),
    completed_date: header.completed_date || state.header.completed_date || todayStr(),
    filled_date: header.filled_date || state.header.filled_date || todayStr()
  })

  state.measureCount = Number(data.measure_count || state.measureCount || 20)

  state.items = items.length
    ? items.map((it, idx) => ({
        _rowKey: nextRowKey(),
        seq_no: it.seq_no || (idx + 1),
        item_name: it.item_name || '',
        std_value: it.std_value || '',
        actual_value: it.actual_value || '',
        gauge_no: it.gauge_no || '',
        inspect_qty: it.inspect_qty ?? state.measureCount,
        result: it.result || 'PENDING',
        remark: it.remark || '',
        measurements: normalizeMeasurements(it.measurements, state.measureCount)
      }))
    : [createItem(1, state.measureCount)]

  state.activeItemIndex = 0
}

function newForm() {
  state.formId = ''
  state.measureCount = 20
  state.activeItemIndex = 0
  state.pasteText = ''
  clearLinkedOrder()
  Object.assign(state.header, {
    form_no: '',
    entrust_no: '',
    product_name: '',
    specification: '',
    plating_type: '',
    dimension_standard: '',
    drawing_no: '',
    regulation: '',
    lot_no: '',
    lot_qty: null,
    material: '',
    manufacturer: '',
    size_unit: 'mm',
    env_temp: null,
    env_humidity: null,
    sampling_plan: '無',
    test_date: todayStr(),
    completed_date: todayStr(),
    filled_date: todayStr(),
    tester: '',
    reviewer: '',
    final_result: 'PENDING',
    remarks: ''
  })
  state.items = [createItem(1, 20)]
  ElMessage.success('已建立新表單')
}

async function saveForm() {
  state.saving = true
  try {
    const payload = buildPayload()
    const isEdit = !!state.formId
    const url = isEdit
      ? api(`/ai/api/lab/qet/forms/${state.formId}`)
      : api('/ai/api/lab/qet/forms')
    const method = isEdit ? 'PUT' : 'POST'

    const resp = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify(payload)
    })

    const json = await resp.json()
    if (!resp.ok || !json.ok) {
      throw new Error(json.msg || '儲存失敗')
    }

    state.formId = json.form_id || state.formId
    if (json.form_no) state.header.form_no = json.form_no
    ElMessage.success('儲存成功')
  } catch (e) {
    ElMessage.error(e.message || '儲存失敗')
  } finally {
    state.saving = false
  }
}

async function loadForm(formId) {
  state.loading = true
  try {
    const resp = await fetch(api(`/ai/api/lab/qet/forms/${formId}`), {
      credentials: 'include'
    })
    const json = await resp.json()
    if (!resp.ok || !json.ok) {
      throw new Error(json.msg || '讀取失敗')
    }
    state.formId = json.form_id || formId
    hydrateFromResponse(json.data || json)
    if (state.header.entrust_no) {
      await loadLabOrder(state.header.entrust_no)
    }
  } catch (e) {
    ElMessage.error(e.message || '讀取失敗')
  } finally {
    state.loading = false
  }
}

async function exportDocx() {
  if (!state.formId) {
    ElMessage.warning('請先儲存表單')
    return
  }
  state.exporting = true
  try {
    const resp = await fetch(api(`/ai/api/lab/qet/forms/${state.formId}/export-docx`), {
      method: 'POST',
      credentials: 'include'
    })
    if (!resp.ok) {
      throw new Error('匯出失敗')
    }
    const blob = await resp.blob()
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${state.header.form_no || 'QET-15-01'}.docx`
    a.click()
    window.URL.revokeObjectURL(url)
  } catch (e) {
    ElMessage.error(e.message || '匯出失敗')
  } finally {
    state.exporting = false
  }
}

async function copyForm() {
  if (!state.formId) {
    ElMessage.warning('請先儲存原表單')
    return
  }
  try {
    await ElMessageBox.confirm('是否複製目前表單為新單？', '提示', {
      type: 'warning'
    })

    const resp = await fetch(api(`/ai/api/lab/qet/forms/${state.formId}/copy`), {
      method: 'POST',
      credentials: 'include'
    })
    const json = await resp.json()
    if (!resp.ok || !json.ok) {
      throw new Error(json.msg || '複製失敗')
    }

    state.formId = json.form_id || ''
    if (json.data) hydrateFromResponse(json.data)
    if (json.form_no) state.header.form_no = json.form_no

    ElMessage.success('複製成功')
  } catch (e) {
    if (e === 'cancel') return
    ElMessage.error(e.message || '複製失敗')
  }
}

// 若你有 router query 帶 form_id，可取消註解使用
onMounted(async () => {
  const id = route.query.form_id || route.params.id
  const labNo = route.query.lab_no

  if (id) {
    await loadForm(id)
  } else if (labNo) {
    state.header.entrust_no = String(labNo)
    await loadLabOrder(String(labNo))
  }
})
</script>

<style scoped>
:deep(.el-form-item) {
  margin-bottom: 10px;
}
:deep(.el-card) {
  border-radius: 1rem;
}
</style>
