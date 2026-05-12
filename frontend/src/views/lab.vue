<template>
  <div class="p-3 sm:p-5">
    <div class="max-w-6xl mx-auto">

      <div class="sticky top-0 z-40 bg-white/90 backdrop-blur border-b">
        <div class="py-3 flex flex-wrap items-center justify-end gap-2">
          <el-button @click="openLinkedReport('lab_qet')" :loading="state.saving">
            建立尺寸報告
          </el-button>
          <el-button @click="openLinkedReport('lab_mech')" :loading="state.saving">
            建立機械報告
          </el-button>
          <el-button :loading="state.exporting" @click="exportDocxReal">
            匯出DOCX
          </el-button>
        </div>
      </div>

      <div class="mt-3">
        <div class="overflow-y-auto" style="height: calc(100vh - 170px);">
          <div class="space-y-3">
            
            <el-card shadow="never">
              <template #header>
                <div class="flex items-center justify-between">
                  <div class="font-semibold">1) 客戶選擇</div>
                </div>
              </template>
              <div class="grid grid-cols-1 sm:grid-cols-12 gap-3">
                <div class="sm:col-span-12">
                  <div class="text-xs text-gray-500 mb-1">客戶</div>
                  <div class="flex gap-2">
                    <el-select v-model="state.selectedCustomerRefno" filterable placeholder="請選客戶" class="flex-1" @change="onCustomerSelected">
                      <el-option v-for="c in customerOptions" :key="String(c.refno)" :label="`${c.company} (${c.refno})`" :value="String(c.refno)" />
                    </el-select>
                    <el-button plain @click="clearCustomer()">清除</el-button>
                  </div>
                </div>
              </div>
            </el-card>

            <el-card shadow="never">
              <template #header><div class="font-semibold">2) 基本資訊</div></template>
              <el-form :model="form" label-position="top" class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <el-form-item label="填表日期">
                  <el-date-picker v-model="form.filled_date" type="date" class="w-full" format="YYYY-MM-DD" value-format="YYYY-MM-DD" />
                </el-form-item>
                  <el-form-item label="委託編號（系統自動產生）">
                    <el-input v-model="form.lab_no" readonly />
                  </el-form-item>
                </el-form>
            </el-card>

            <el-card shadow="never">
              <template #header><div class="font-semibold">3) 委託顧客資訊</div></template>
              <el-form :model="form" label-position="top" class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <el-form-item label="委託顧客名稱"><el-input v-model="form.customer_name" /></el-form-item>
                <el-form-item label="部門單位"><el-input v-model="form.dept" /></el-form-item>
                <el-form-item label="聯絡人（中/英文姓名）"><el-input v-model="form.contact_name" /></el-form-item>
                <el-form-item label="聯絡電話"><el-input v-model="form.contact_tel" /></el-form-item>
                <el-form-item label="傳真"><el-input v-model="form.contact_fax" /></el-form-item>
                <el-form-item label="E-mail"><el-input v-model="form.contact_email" /></el-form-item>
                <el-form-item label="顧客統一編號"><el-input v-model="form.tax_id" /></el-form-item>
                <el-form-item label="聯絡地址"><el-input v-model="form.address" /></el-form-item>
                <el-form-item label="顧客討論紀錄" class="sm:col-span-2">
                  <el-input v-model="form.discussion" type="textarea" :autosize="{ minRows: 3 }" />
                </el-form-item>
              </el-form>
            </el-card>

            <el-card shadow="never">
              <template #header><div class="font-semibold">4) 送驗樣品資訊</div></template>
              <el-form :model="form" label-position="top" class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <el-form-item label="訂單號碼"><el-input v-model="form.order_no" /></el-form-item>
                <el-form-item label="材質編號"><el-input v-model="form.material_no" /></el-form-item>
                <el-form-item label="爐號"><el-input v-model="form.heat_no" /></el-form-item>
                <el-form-item label="製造批號"><el-input v-model="form.lot_no" /></el-form-item>
                <el-form-item label="產品產量"><el-input-number v-model="form.production_qty" class="w-full" controls-position="right" /></el-form-item>
                <el-form-item label="送驗數量"><el-input-number v-model="form.sample_qty" class="w-full" controls-position="right" /></el-form-item>
                <el-form-item label="測試件規格"><el-input v-model="form.sample_spec" /></el-form-item>
                <el-form-item label="Part No."><el-input v-model="form.part_no" /></el-form-item>
                <el-form-item label="測試件品名"><el-input v-model="form.sample_desc" /></el-form-item>                <el-form-item label="收樣方式" class="sm:col-span-2">
                  <el-radio-group v-model="form.receive_method">
                    <el-radio label="自行郵寄貨運">自行郵寄貨運</el-radio>
                    <el-radio label="到貴公司收樣">到貴公司收樣</el-radio>
                    <el-radio label="其他">其他</el-radio>
                  </el-radio-group>
                  <el-input v-if="form.receive_method === '其他'" v-model="form.receive_method_other" class="mt-2" placeholder="請填寫其他方式" />
                </el-form-item>
              </el-form>
            </el-card>

            <el-card shadow="never">
              <template #header><div class="font-semibold">5) 試驗項目（多選）</div></template>

              <div class="space-y-3">
                <div class="border rounded-xl p-3">
                  <div class="grid grid-cols-1 sm:grid-cols-12 gap-3">
                    <div class="sm:col-span-6">
                      <div class="font-semibold mb-2">尺寸精度</div>
                      <el-checkbox-group v-model="form.tests.dimension">
                        <el-checkbox label="一般尺寸" />
                        <el-checkbox label="外螺紋精度" />
                        <el-checkbox label="內螺紋精度" />
                      </el-checkbox-group>
                    </div>
                    <div class="sm:col-span-6">
                      <div class="font-semibold mb-2">試驗方法</div>
                      <el-input
                        v-model="form.test_methods.dimension"
                        type="textarea"
                        :autosize="{ minRows: 2 }"
                        placeholder="請輸入尺寸精度試驗方法"
                      />
                    </div>
                  </div>
                </div>

                <div class="border rounded-xl p-3">
                  <div class="grid grid-cols-1 sm:grid-cols-12 gap-3">
                    <div class="sm:col-span-6">
                      <div class="font-semibold mb-2">機械性能</div>
                      <el-checkbox-group v-model="form.tests.mechanical">
                        <el-checkbox label="心部硬度" />
                        <el-checkbox label="表面硬度" />
                        <el-checkbox label="滲碳深度" />
                        <el-checkbox label="脫碳測試" />
                      </el-checkbox-group>
                    </div>
                    <div class="sm:col-span-6">
                      <div class="font-semibold mb-2">試驗方法</div>
                      <el-input
                        v-model="form.test_methods.mechanical"
                        type="textarea"
                        :autosize="{ minRows: 2 }"
                        placeholder="請輸入機械性能試驗方法"
                      />
                    </div>
                  </div>
                </div>

                <div class="border rounded-xl p-3">
                  <div class="grid grid-cols-1 sm:grid-cols-12 gap-3">
                    <div class="sm:col-span-6">
                      <div class="font-semibold mb-2">功能測試</div>
                      <el-checkbox-group v-model="form.tests.functional">
                        <el-checkbox label="延展性(鎚擊)" />
                        <el-checkbox label="扭力" />
                        <el-checkbox label="氫脆化" />
                        <el-checkbox label="攻速" />
                        <el-checkbox label="旋入" />
                      </el-checkbox-group>
                    </div>
                    <div class="sm:col-span-6">
                      <div class="font-semibold mb-2">試驗方法</div>
                      <el-input
                        v-model="form.test_methods.functional"
                        type="textarea"
                        :autosize="{ minRows: 2 }"
                        placeholder="請輸入功能測試試驗方法"
                      />
                    </div>
                  </div>
                </div>

                <div class="border rounded-xl p-3">
                  <div class="grid grid-cols-1 sm:grid-cols-12 gap-3">
                    <div class="sm:col-span-6">
                      <div class="font-semibold mb-2">表面處理</div>
                      <el-checkbox-group v-model="form.tests.surface">
                        <el-checkbox label="電鍍膜厚" />
                        <el-checkbox label="鹽水噴霧" />
                      </el-checkbox-group>

                      <div class="mt-2 grid grid-cols-1 sm:grid-cols-3 gap-2">
                        <el-input v-model="form.salt_spray_hours" placeholder="小時" />
                        <el-select v-model="form.salt_spray_type" placeholder="類型">
                          <el-option label="白鏽" value="白鏽" />
                          <el-option label="紅鏽" value="紅鏽" />
                          <el-option label="其它" value="其它" />
                        </el-select>
                        <el-input
                          v-if="form.salt_spray_type === '其它'"
                          v-model="form.salt_spray_other"
                          placeholder="說明"
                        />
                      </div>
                    </div>
                    <div class="sm:col-span-6">
                      <div class="font-semibold mb-2">試驗方法</div>
                      <el-input
                        v-model="form.test_methods.surface"
                        type="textarea"
                        :autosize="{ minRows: 2 }"
                        placeholder="請輸入表面處理試驗方法"
                      />
                    </div>
                  </div>
                </div>

                <div class="border rounded-xl p-3">
                  <div class="grid grid-cols-1 sm:grid-cols-12 gap-3">
                    <div class="sm:col-span-6">
                      <div class="font-semibold mb-2">其他</div>
                      <el-input
                        v-model="form.tests.other"
                        type="textarea"
                        :autosize="{ minRows: 2 }"
                        placeholder="其他項目"
                      />
                    </div>
                    <div class="sm:col-span-6">
                      <div class="font-semibold mb-2">試驗方法</div>
                      <el-input
                        v-model="form.test_methods.other"
                        type="textarea"
                        :autosize="{ minRows: 2 }"
                        placeholder="請輸入其他試驗方法"
                      />
                    </div>
                  </div>
                </div>
              </div>
            </el-card>
            <el-card shadow="never">
              <template #header><div class="font-semibold">6) 報告需求</div></template>
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div class="border rounded-xl p-3">
                  <div class="font-semibold mb-2">報告需求</div>
                  <el-checkbox-group v-model="form.report.needs">
                    <el-checkbox label="無認證標誌" /><el-checkbox label="TAF認證標誌" /><el-checkbox label="PPAP" /><el-checkbox label="其它" />
                  </el-checkbox-group>
                  <el-input v-if="form.report.needs.includes('其它')" v-model="form.report.needs_other" class="mt-2" />
                </div>
                <div class="border rounded-xl p-3">
                  <div class="font-semibold mb-2">符合性聲明</div>
                  <el-radio-group v-model="form.report.conformity">
                    <el-radio label="要">要</el-radio><el-radio label="不要">不要</el-radio>
                  </el-radio-group>
                </div>
                <div class="border rounded-xl p-3 sm:col-span-2">
                  <div class="font-semibold mb-2">判定規則</div>

                  <div class="mb-3">
                    <el-radio-group v-model="form.report.rule_type">
                      <el-radio label="依顧客提供規範">依顧客提供規範</el-radio>
                      <el-radio label="法規標準">法規標準</el-radio>
                    </el-radio-group>
                  </div>

                  <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
                    <el-checkbox v-model="form.report.rule_has_drawing">附圖</el-checkbox>
                    <el-input v-model="form.report.rule_drawing" placeholder="圖號" />
                    <el-input v-model="form.report.rule_spec" placeholder="規範/標準" />
                  </div>
                </div>
                <div class="border rounded-xl p-3 sm:col-span-2">
                  <div class="font-semibold mb-2">外包需求</div>
                  <el-radio-group v-model="form.outsource.has">
                    <el-radio label="無">無</el-radio><el-radio label="有">有</el-radio>
                  </el-radio-group>
                  <div v-if="form.outsource.has === '有'" class="mt-2 grid grid-cols-2 gap-2">
                    <el-input v-model="form.outsource.items" placeholder="外包項目" />
                    <el-input v-model="form.outsource.vendor_info" placeholder="外包單位" />
                  </div>
                </div>
                <div class="border rounded-xl p-3 sm:col-span-2">
                  <div class="font-semibold mb-2">其他需求</div>
                  <el-input v-model="form.other_requirements" type="textarea" />
                </div>
                <div class="border rounded-xl p-3 sm:col-span-2">
                  <div class="font-semibold mb-2">測試後樣品處理</div>
                  <el-radio-group v-model="form.sample_return">
                    <el-radio label="需要取回">需要取回</el-radio>
                    <el-radio label="不需要取回">不需要取回</el-radio>
                  </el-radio-group>
                </div>
              </div>
            </el-card>
          </div>
        </div>
      </div>

      <div class="mt-3">
        <div class="fixed bottom-0 left-0 right-0 z-50 border-t bg-white/90 backdrop-blur">
          <div class="max-w-6xl mx-auto px-3 sm:px-5 py-3 flex justify-end">
            <el-button type="primary" :loading="state.saving" @click="saveDraftReal">
              儲存
            </el-button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, onMounted, computed, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { apiFetch } from '@/utils/apiFetch'

// URL Helper
const BASE_URL = import.meta.env.BASE_URL || '/ai/'
const router = useRouter()
const api = (p) => {
  const cleanBase = BASE_URL.endsWith('/') ? BASE_URL : BASE_URL + '/'
  return `${cleanBase}api/${String(p || '').replace(/^\/+/, '')}`
}

const todayStr = (() => {
  const d = new Date()
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
})()

const state = reactive({
  templateName: 'LQP-08-01',
  templateDocx: 'LQP-08-01.docx',
  templateId: localStorage.getItem('lab_template_id') || '',
  formId: localStorage.getItem('lab_form_id') || '',
  selectedCustomerRefno: '',
  customers: [],
  saving: false,
  exporting: false,
})

const form = reactive({
  filled_date: todayStr,
  lab_no: '',

  customer_id: null,
  customer_name: '',
  dept: '',
  contact_name: '',
  contact_tel: '',
  contact_fax: '',
  contact_email: '',
  tax_id: '',
  address: '',
  discussion: '',

  order_no: '',
  material_no: '',
  heat_no: '',
  lot_no: '',
  production_qty: 0,
  sample_qty: 0,
  sample_spec: '',
  part_no: '',
  sample_desc: '',

  receive_method: '自行郵寄貨運',
  receive_method_other: '',

  tests: {
    dimension: [],
    mechanical: [],
    functional: [],
    surface: [],
    other: ''
  },

  test_methods: {
    dimension: '',
    mechanical: '',
    functional: '',
    surface: '',
    other: ''
  },

  salt_spray_hours: '',
  salt_spray_type: '',
  salt_spray_other: '',

  report: {
    needs: [],
    needs_other: '',
    conformity: '不要',

    // ✅ 新增，對應 template / schema
    rule_type: '',                  // '依顧客提供規範' 或 '法規標準'
    rule_has_drawing: false,        // true / false
    rule_drawing: '',
    rule_spec: ''
  },

  outsource: {
    has: '無',
    items: '',
    vendor_info: ''
  },

  other_requirements: '',

  // ✅ 新增，對應「測試後樣品處理」
  sample_return: '不需要取回'
})
const customerOptions = computed(() => state.customers)
async function saveDraftReal() {
  state.saving = true

  const payload = {
    template_id: state.templateId,
    values: { ...form }
  }

  try {
    const resp = await fetch('/ai/api/lab/instances/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      credentials: 'include'
    })

    const json = await resp.json()

    if (!json.ok) {
      throw new Error(json.msg || '儲存失敗')
    }

    // 保存 form_id
    if (json.form_id) {
      state.formId = json.form_id
      localStorage.setItem('lab_form_id', json.form_id)
    }

    // ✅ 後端產生的委託編號
    if (json.lab_no) {
      form.lab_no = json.lab_no
    }

    ElMessage.success('儲存成功')
    return true

  } catch (e) {
    console.error(e)
    ElMessage.error(e.message || '儲存失敗')
    return false
  } finally {
    state.saving = false
  }
}
async function exportDocxReal() {
  state.exporting = true
  try {
    const saveOk = await saveDraftReal()
    if (!saveOk || !state.formId) throw new Error('儲存失敗，無法匯出')

    const buildUrl = `/ai/api/lab/instances/${state.formId}/export-docx/`
    const resp = await fetch(buildUrl, {
      method: 'POST',
      credentials: 'include'
    })
    const json = await resp.json()
    if (!json.ok) throw new Error(json.msg || '產檔失敗')

    // ✅ 用 top window 觸發下載，避開 iframe 的「需要權限」
    window.top.location.href = json.download_url

    ElMessage.success('正在準備下載...')
  } catch (e) {
    ElMessage.error(`匯出失敗：${e.message}`)
  } finally {
    state.exporting = false
  }
}

async function loadCustomers() {
  try {
    const resp = await fetch(api('customer/list?pageSize=100'))
    const json = await resp.json()
    if (json.ok) state.customers = json.rows || []
  } catch (e) { console.error(e) }
}

async function onCustomerSelected(v) {
  const c = state.customers.find(x => String(x.refno) === v)
  if (c) {
    form.customer_name = c.company; form.tax_id = c.tax_id; form.address = c.address;
    form.contact_tel = c.tel || ''; form.contact_email = c.email || '';
  }
}

function clearCustomer() { state.selectedCustomerRefno = ''; }

async function ensureLabOrderSaved() {
  const ok = await saveDraftReal()
  if (!ok) return false
  if (!form.lab_no) {
    ElMessage.warning('尚未取得委託編號')
    return false
  }
  return true
}

async function openLinkedReport(routeName) {
  const ok = await ensureLabOrderSaved()
  if (!ok) return
  router.push({
    name: routeName,
    query: {
      lab_no: form.lab_no,
      source_form_id: state.formId,
    },
  })
}

onMounted(() => { loadCustomers() })
</script>


<style scoped>
:global(.el-input__wrapper),
:global(.el-select__wrapper),
:global(.el-textarea__inner) {
  /* 讓高度與內距比較一致（文字不會掉到底） */
  --el-input-height: 38px;
}

:global(.el-input__inner),
:global(.el-select__selected-item),
:global(.el-textarea__inner) {
  line-height: 1.4;
}

/* 移除 focus 時那種淡藍色區域/內陰影 */
:global(.el-input.is-focus .el-input__wrapper),
:global(.el-select.is-focus .el-select__wrapper),
:global(.el-textarea.is-focus .el-textarea__inner),
:global(.el-input__wrapper.is-focus),
:global(.el-select__wrapper.is-focus) {
  box-shadow: none !important;
  background-color: #fff !important;
}

/* 讓 input 文字不要太靠下：微調 padding */
:global(.el-input__inner) {
  padding-top: 6px !important;
  padding-bottom: 6px !important;
}

:global(.el-textarea__inner) {
  padding-top: 10px !important;
  padding-bottom: 10px !important;
}
@media (max-width: 639px) {
  :global(body) {
    padding-bottom: 84px;
  }
}
</style>
