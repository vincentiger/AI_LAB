<template>
  <div class="lab-page">
    <!-- HEADER -->
    <header class="lab-header">
      <div class="lab-shell">
        <div class="lab-toolbar">
          <div class="lab-title">機械性質試驗紀錄表</div>

          <div class="lab-toolbar-actions">
            <el-button type="primary" plain @click="openTemplatePicker">新建報告</el-button>
            <el-button @click="loadReportWithOrder" :loading="state.loading">載入報告</el-button>
            <el-button @click="resetForm">重設</el-button>
            <el-button @click="showDuplicate = true">複製成新報告</el-button>
            <el-button @click="judgeAll">全部判定</el-button>
            <el-button type="success" @click="exportDocx" :loading="state.exporting">匯出 DOCX</el-button>
            <el-button type="info" @click="showGuide = true">使用說明</el-button>
          </div>
        </div>
      </div>
    </header>

    <!-- MAIN -->
    <main class="lab-main">
      <div class="lab-shell lab-scroll-area">
        <el-alert
          :title="overallSummary.finalResult ? `總判定：${overallSummary.finalResult}` : '尚未判定'"
          :type="overallSummary.finalResult === 'FAIL' ? 'error' : (overallSummary.finalResult === 'PASS' ? 'success' : 'info')"
          show-icon
          :closable="false"
          class="mb-4"
        >
          <template #default>
            <div class="text-sm">
              合格數：{{ overallSummary.passCount }}
              ｜ 不合格數：{{ overallSummary.failCount }}
              ｜ 已判定項目：{{ overallSummary.judgedSections }}
            </div>
          </template>
        </el-alert>

        <el-card shadow="never" class="mb-4">
          <template #header>
            <div class="font-semibold">委託主檔</div>
          </template>

          <div class="grid grid-cols-1 md:grid-cols-[minmax(0,280px)_auto] gap-3 items-end">
            <el-input v-model="state.header.entrust_no" placeholder="委託編號（lab_no）" />
            <div class="flex gap-2">
              <el-button @click="loadLabOrder" :loading="orderLoading">帶入委託資料</el-button>
              <el-button plain @click="searchDialogVisible = true">搜尋委託單</el-button>
              <el-button plain @click="clearLinkedOrder">清除帶入</el-button>
            </div>
          </div>

          <div v-if="linkedOrder.lab_no" class="mt-3 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
            <el-input :model-value="linkedOrder.customer_name" readonly placeholder="委託顧客" />
            <el-input :model-value="linkedOrder.contact_name" readonly placeholder="聯絡人" />
            <el-input :model-value="linkedOrder.contact_tel" readonly placeholder="聯絡電話" />
            <el-input :model-value="linkedOrder.contact_email" readonly placeholder="E-mail" />
            <el-input :model-value="linkedOrder.order_no" readonly placeholder="訂單號碼" />
            <el-input :model-value="linkedOrder.sample_desc" readonly placeholder="測試件品名" />
            <el-input :model-value="linkedOrder.sample_spec" readonly placeholder="測試件規格" />
            <el-input :model-value="linkedOrder.material_no" readonly placeholder="材質編號" />
          </div>
        </el-card>

        <!-- 基本資料 -->
        <el-card shadow="never" class="mb-4">
          <template #header>
            <div class="font-semibold">基本資料</div>
          </template>

          <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
            <el-input v-model="state.header.report_no" placeholder="委託編號 / 報告編號" />
            <el-input v-model="state.header.entrust_no" placeholder="委託單號" />
            <el-input v-model="state.header.product_name" placeholder="品名" />
            <el-input v-model="state.header.spec_desc" placeholder="規格" />

            <el-input v-model="state.header.lot_no" placeholder="批號" />
            <el-input-number v-model="state.header.lot_qty" :min="0" class="w-full" placeholder="批量" />
            <el-input v-model="state.header.plating" placeholder="鍍別" />
            <el-input v-model="state.header.material" placeholder="材質" />

            <el-input v-model="state.header.manufacturer" placeholder="製造廠商" />
            <el-select v-model="state.header.standard_type" placeholder="依據標準類型">
              <el-option label="圖號" value="drawing" />
              <el-option label="法規" value="regulation" />
            </el-select>
            <el-input v-model="state.header.standard_desc" placeholder="圖號 / 法規標準" />
            <el-input v-model="state.header.tester" placeholder="測試人員" />

            <el-input v-model="state.header.reviewer" placeholder="覆核人員" />
            <el-input-number v-model="state.header.env_temp" :step="0.1" class="w-full" placeholder="溫度 ℃" />
            <el-input-number v-model="state.header.env_humidity" :step="0.1" class="w-full" placeholder="濕度 %RH" />
            <el-date-picker
              v-model="state.header.test_date"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="測試日期"
            />

            <el-date-picker
              v-model="state.header.complete_date"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="完成日期"
            />
          </div>

          <div class="mt-3">
            <el-input
              v-model="state.header.remarks"
              type="textarea"
              :rows="3"
              placeholder="備註"
            />
          </div>

          <div class="mt-4">
            <div class="mb-2 font-medium">上傳圖片</div>
            <el-upload
              action="#"
              list-type="picture-card"
              :show-file-list="false"
              :http-request="uploadMechImage"
              accept="image/*"
            >
              <el-icon><Plus /></el-icon>
            </el-upload>

            <div v-if="state.header.mech_images?.length" class="lab-image-grid mt-3">
              <div
                v-for="img in state.header.mech_images"
                :key="img.path || img.url"
                class="lab-image-card"
              >
                <img :src="img.url" :alt="img.name || 'uploaded image'" class="lab-image-preview" />
                <div class="lab-image-meta">
                  <div class="lab-image-name">{{ img.name || '未命名圖片' }}</div>
                  <el-button type="danger" link @click="removeMechImage(img)">移除</el-button>
                </div>
              </div>
            </div>
          </div>
        </el-card>

        <!-- 心部硬度 -->
        <el-card shadow="never" class="mb-4">
          <template #header>
            <div class="flex items-center justify-between">
              <div class="font-semibold">一．心部硬度</div>
              <el-button @click="judgeSection('core_hardness')">自動判定</el-button>
            </div>
          </template>

          <div class="grid grid-cols-1 md:grid-cols-5 gap-3 mb-2">
            <el-input v-model="state.core_hardness.method_code" placeholder="試驗方法" />
            <el-input v-model="state.core_hardness.spec_min" placeholder="下限" />
            <el-input v-model="state.core_hardness.spec_max" placeholder="上限" />
            <el-input v-model="state.core_hardness.instrument_no" placeholder="儀器編號" />
            <el-input v-model="state.core_hardness.spec_text" placeholder="規格說明" />
          </div>

          <div class="mb-3 text-xs text-gray-500">
            判定規則：四捨六入，五成雙。例：24.5→24、25.5→26
          </div>

          <div class="overflow-x-auto">
            <table class="w-full border-collapse text-sm">
              <thead>
                <tr class="bg-gray-50">
                  <th class="border p-2">試片</th>
                  <th class="border p-2">值1</th>
                  <th class="border p-2">值2</th>
                  <th class="border p-2">值3</th>
                  <th class="border p-2">平均值</th>
                  <th class="border p-2">判定值</th>
                  <th class="border p-2">結果</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in state.core_hardness.rows" :key="`core-${row.sample_no}`">
                  <td class="border p-2 text-center">{{ row.sample_no }}</td>
                  <td class="border p-1"><el-input v-model="row.values[0]" /></td>
                  <td class="border p-1"><el-input v-model="row.values[1]" /></td>
                  <td class="border p-1"><el-input v-model="row.values[2]" /></td>
                  <td class="border p-2" :class="failClass(row.is_out_of_spec)">{{ row.avg_value }}</td>
                  <td class="border p-2" :class="failClass(row.is_out_of_spec)">{{ row.judge_value }}</td>
                  <td class="border p-2" :class="failClass(row.is_out_of_spec)">{{ row.result }}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="mt-3 text-sm">
            合格：{{ state.core_hardness.pass_count }}｜
            不合格：{{ state.core_hardness.fail_count }}｜
            結果：
            <span :class="failClass(state.core_hardness.result === 'FAIL')">
              {{ state.core_hardness.result }}
            </span>
          </div>
        </el-card>

        <!-- 表面硬度 -->
        <el-card shadow="never" class="mb-4">
          <template #header>
            <div class="flex items-center justify-between">
              <div class="font-semibold">二．表面硬度</div>
              <el-button @click="judgeSection('surface_hardness')">自動判定</el-button>
            </div>
          </template>

          <div class="grid grid-cols-1 md:grid-cols-5 gap-3 mb-2">
            <el-input v-model="state.surface_hardness.method_code" placeholder="試驗方法" />
            <el-input v-model="state.surface_hardness.spec_min" placeholder="下限" />
            <el-input v-model="state.surface_hardness.spec_max" placeholder="上限" />
            <el-input v-model="state.surface_hardness.instrument_no" placeholder="儀器編號" />
            <el-input v-model="state.surface_hardness.spec_text" placeholder="規格說明" />
          </div>

          <div class="overflow-x-auto">
            <table class="w-full border-collapse text-sm">
              <thead>
                <tr class="bg-gray-50">
                  <th class="border p-2">試片</th>
                  <th class="border p-2">值1</th>
                  <th class="border p-2">值2</th>
                  <th class="border p-2">值3</th>
                  <th class="border p-2">平均值</th>
                  <th class="border p-2">判定值</th>
                  <th class="border p-2">結果</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in state.surface_hardness.rows" :key="`surface-${row.sample_no}`">
                  <td class="border p-2 text-center">{{ row.sample_no }}</td>
                  <td class="border p-1"><el-input v-model="row.values[0]" /></td>
                  <td class="border p-1"><el-input v-model="row.values[1]" /></td>
                  <td class="border p-1"><el-input v-model="row.values[2]" /></td>
                  <td class="border p-2" :class="failClass(row.is_out_of_spec)">{{ row.avg_value }}</td>
                  <td class="border p-2" :class="failClass(row.is_out_of_spec)">{{ row.judge_value }}</td>
                  <td class="border p-2" :class="failClass(row.is_out_of_spec)">{{ row.result }}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="mt-3 text-sm">
            合格：{{ state.surface_hardness.pass_count }}｜
            不合格：{{ state.surface_hardness.fail_count }}｜
            結果：
            <span :class="failClass(state.surface_hardness.result === 'FAIL')">
              {{ state.surface_hardness.result }}
            </span>
          </div>
        </el-card>

        <!-- 脫碳層 / 鹽霧 -->
        <el-row :gutter="16" class="mb-4">
          <el-col :xs="24" :lg="12">
            <el-card shadow="never" class="h-full">
              <template #header>
                <div class="flex items-center justify-between">
                  <div class="font-semibold">四．脫碳層測試</div>
                  <el-button @click="judgeSection('decarb')">自動判定</el-button>
                </div>
              </template>

              <div class="mb-3 text-sm text-gray-500">
                判定公式：HV2 ≥ HV1 - 30 且 HV3 ≤ HV1 + 30
              </div>

              <div class="overflow-x-auto">
                <table class="w-full border-collapse text-sm">
                  <thead>
                    <tr class="bg-gray-50">
                      <th class="border p-2">試片</th>
                      <th class="border p-2">HV1</th>
                      <th class="border p-2">HV2</th>
                      <th class="border p-2">HV3</th>
                      <th class="border p-2">結果</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in state.decarb.rows" :key="`decarb-${row.sample_no}`">
                      <td class="border p-2 text-center">{{ row.sample_no }}</td>
                      <td class="border p-1"><el-input v-model="row.hv1" /></td>
                      <td class="border p-1" :class="failClass(row.hv2_ok === false)">
                        <el-input v-model="row.hv2" />
                      </td>
                      <td class="border p-1" :class="failClass(row.hv3_ok === false)">
                        <el-input v-model="row.hv3" />
                      </td>
                      <td class="border p-2" :class="failClass(row.result === 'FAIL')">{{ row.result }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="mt-3 text-sm">
                合格：{{ state.decarb.pass_count }}｜
                不合格：{{ state.decarb.fail_count }}｜
                結果：
                <span :class="failClass(state.decarb.result === 'FAIL')">
                  {{ state.decarb.result }}
                </span>
              </div>
            </el-card>
          </el-col>

          <el-col :xs="24" :lg="12">
            <el-card shadow="never" class="h-full">
              <template #header>
                <div class="flex items-center justify-between">
                  <div class="font-semibold">九．鹽霧測試</div>
                  <el-button @click="judgeSection('salt_spray')">自動判定</el-button>
                </div>
              </template>

              <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
                <el-select v-model="state.salt_spray.data.spec_rust_type" placeholder="鏽別">
                  <el-option label="白鏽" value="white" />
                  <el-option label="紅鏽" value="red" />
                </el-select>

                <el-input v-model="state.salt_spray.data.spec_hours" placeholder="標準時數(H)" />

                <el-date-picker
                  v-model="state.salt_spray.data.start_at"
                  type="datetime"
                  value-format="YYYY-MM-DD HH:mm:ss"
                  placeholder="開始時間"
                />

                <el-input v-model="state.salt_spray.data.end_at" placeholder="結束時間(系統回填)" readonly />

                <el-input v-model="state.salt_spray.data.actual_hours" placeholder="實際時數" />

                <el-switch
                  v-model="state.salt_spray.data.angle_ok"
                  active-text="角度符合"
                  inactive-text="角度不符"
                />

                <el-input-number
                  v-model="state.salt_spray.data.no_rust_pcs"
                  :min="0"
                  class="w-full"
                  placeholder="無鏽支數"
                />

                <el-input-number
                  v-model="state.salt_spray.data.white_rust_pcs"
                  :min="0"
                  class="w-full"
                  placeholder="白鏽支數"
                />

                <el-input-number
                  v-model="state.salt_spray.data.red_rust_pcs"
                  :min="0"
                  class="w-full"
                  placeholder="紅鏽支數"
                />
              </div>

              <div class="mt-4 rounded-lg bg-gray-50 p-3 text-sm">
                <div>開始：{{ state.salt_spray.data.start_at || '-' }}</div>
                <div>結束：{{ state.salt_spray.data.end_at || '-' }}</div>
                <div>
                  結果：無鏽 {{ state.salt_spray.data.no_rust_pcs || 0 }} /
                  白鏽 {{ state.salt_spray.data.white_rust_pcs || 0 }} /
                  紅鏽 {{ state.salt_spray.data.red_rust_pcs || 0 }}
                </div>
                <div>
                  判定：
                  <span :class="failClass(state.salt_spray.data.result === 'FAIL')">
                    {{ state.salt_spray.data.result || state.salt_spray.result }}
                  </span>
                </div>
              </div>
            </el-card>
          </el-col>
        </el-row>

        <!-- 氫脆 -->
        <el-card shadow="never" class="mb-4">
          <template #header>
            <div class="flex items-center justify-between">
              <div class="font-semibold">六．氫脆測試</div>
              <el-button @click="judgeSection('hydrogen')">自動判定</el-button>
            </div>
          </template>

          <div class="grid grid-cols-1 md:grid-cols-5 gap-3 mb-3">
            <el-input v-model="state.hydrogen.data.plate_thickness" placeholder="板厚" />
            <el-input v-model="state.hydrogen.data.hole_diameter" placeholder="孔徑" />
            <el-input v-model="state.hydrogen.data.plate_hardness" placeholder="板硬度" />
            <el-input v-model="state.hydrogen.data.tighter_torque" placeholder="Tighter torque (kg/cm)" />
            <el-input v-model="state.hydrogen.data.no_failures_after_hours" placeholder="No failures after (hrs)" />
          </div>

          <div class="overflow-x-auto">
            <table class="w-full border-collapse text-sm">
              <thead>
                <tr class="bg-gray-50">
                  <th class="border p-2">試片</th>
                  <th class="border p-2">旋入時間</th>
                  <th class="border p-2">拆卸時間</th>
                  <th class="border p-2">OK / NG</th>
                  <th class="border p-2">判定</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in state.hydrogen.rows" :key="`hydrogen-${row.sample_no}`">
                  <td class="border p-2 text-center">{{ row.sample_no }}</td>
                  <td class="border p-1">
                    <el-date-picker
                      v-model="row.tighten_at"
                      type="datetime"
                      value-format="YYYY-MM-DD HH:mm:ss"
                    />
                  </td>
                  <td class="border p-1">
                    <el-date-picker
                      v-model="row.remove_at"
                      type="datetime"
                      value-format="YYYY-MM-DD HH:mm:ss"
                    />
                  </td>
                  <td class="border p-1">
                    <el-select v-model="row.status" placeholder="選擇結果">
                      <el-option label="OK" value="OK" />
                      <el-option label="NG" value="NG" />
                    </el-select>
                  </td>
                  <td class="border p-2" :class="failClass(rowFailByResult(row))">
                    {{ row.result }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="mt-3 text-sm">
            OK：{{ state.hydrogen.pass_count }}｜
            NG：{{ state.hydrogen.fail_count }}｜
            結果：
            <span :class="failClass(state.hydrogen.result === 'FAIL')">
              {{ state.hydrogen.result }}
            </span>
          </div>
        </el-card>

        <!-- 攻速 / 扭力 -->
        <el-row :gutter="16" class="mb-4">
          <el-col :xs="24" :lg="12">
            <el-card shadow="never" class="mb-4">
              <template #header>
                <div class="flex items-center justify-between">
                  <div class="font-semibold">七．攻速測試</div>
                  <el-button @click="judgeSection('drilling_speed')">自動判定</el-button>
                </div>
              </template>

              <div class="grid grid-cols-3 gap-3 mb-3">
                <el-input v-model="state.drilling_speed.spec_min" placeholder="下限" />
                <el-input v-model="state.drilling_speed.spec_max" placeholder="上限" />
                <el-input v-model="state.drilling_speed.unit" placeholder="單位" />
              </div>

              <div class="space-y-2">
                <div
                  v-for="row in state.drilling_speed.rows"
                  :key="`drill-${row.sample_no}`"
                  class="grid grid-cols-4 gap-2 items-center"
                >
                  <div>{{ row.sample_no }}</div>
                  <el-input v-model="row.value" />
                  <div :class="failClass(rowFailByResult(row))">{{ row.result }}</div>
                  <div></div>
                </div>
              </div>
            </el-card>
          </el-col>

          <el-col :xs="24" :lg="12">
            <el-card shadow="never" class="mb-4">
              <template #header>
                <div class="flex items-center justify-between">
                  <div class="font-semibold">八．扭力測試</div>
                  <el-button @click="judgeSection('torque')">自動判定</el-button>
                </div>
              </template>

              <div class="grid grid-cols-3 gap-3 mb-3">
                <el-input v-model="state.torque.spec_min" placeholder="下限" />
                <el-input v-model="state.torque.spec_max" placeholder="上限" />
                <el-input v-model="state.torque.unit" placeholder="單位" />
              </div>

              <div class="space-y-2">
                <div
                  v-for="row in state.torque.rows"
                  :key="`torque-${row.sample_no}`"
                  class="grid grid-cols-4 gap-2 items-center"
                >
                  <div>{{ row.sample_no }}</div>
                  <el-input v-model="row.value" />
                  <div :class="failClass(rowFailByResult(row))">{{ row.result }}</div>
                  <div></div>
                </div>
              </div>
            </el-card>
          </el-col>
        </el-row>

        <!-- 膜厚 / 旋入試驗扭力 -->
        <el-row :gutter="16" class="mb-4">
          <el-col :xs="24" :lg="12">
            <el-card shadow="never" class="mb-4">
              <template #header>
                <div class="flex items-center justify-between">
                  <div class="font-semibold">十．膜厚測試</div>
                  <el-button @click="judgeSection('coating_thickness')">自動判定</el-button>
                </div>
              </template>

              <div class="grid grid-cols-3 gap-3 mb-3">
                <el-input v-model="state.coating_thickness.spec_min" placeholder="下限" />
                <el-input v-model="state.coating_thickness.spec_max" placeholder="上限" />
                <el-input v-model="state.coating_thickness.unit" placeholder="單位" />
              </div>

              <div class="space-y-2">
                <div
                  v-for="row in state.coating_thickness.rows"
                  :key="`coat-${row.sample_no}`"
                  class="grid grid-cols-4 gap-2 items-center"
                >
                  <div>{{ row.sample_no }}</div>
                  <el-input v-model="row.value" />
                  <div :class="failClass(rowFailByResult(row))">{{ row.result }}</div>
                  <div></div>
                </div>
              </div>
            </el-card>
          </el-col>

          <el-col :xs="24" :lg="12">
            <el-card shadow="never" class="mb-4">
              <template #header>
                <div class="flex items-center justify-between">
                  <div class="font-semibold">十一．旋入試驗-扭力</div>
                  <el-button @click="judgeSection('drive_torque')">自動判定</el-button>
                </div>
              </template>

              <div class="grid grid-cols-3 gap-3 mb-3">
                <el-input v-model="state.drive_torque.spec_min" placeholder="下限" />
                <el-input v-model="state.drive_torque.spec_max" placeholder="上限" />
                <el-input v-model="state.drive_torque.unit" placeholder="單位" />
              </div>

              <div class="space-y-2">
                <div
                  v-for="row in state.drive_torque.rows"
                  :key="`drive-torque-${row.sample_no}`"
                  class="grid grid-cols-4 gap-2 items-center"
                >
                  <div>{{ row.sample_no }}</div>
                  <el-input v-model="row.value" />
                  <div :class="failClass(rowFailByResult(row))">{{ row.result }}</div>
                  <div></div>
                </div>
              </div>
            </el-card>
          </el-col>
        </el-row>

        <!-- 旋入性能 / 延展性 -->
        <el-card shadow="never" class="mb-4">
          <template #header>
            <div class="flex items-center justify-between">
              <div class="font-semibold">十一．旋入性能 / 五．延展性</div>
              <div class="flex gap-2">
                <el-button @click="judgeSection('drive_performance')">判定旋入性能</el-button>
                <el-button @click="judgeSection('ductility')">判定延展性</el-button>
              </div>
            </div>
          </template>

          <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div>
              <div class="font-medium mb-2">旋入性能</div>
              <div class="space-y-2">
                <div
                  v-for="row in state.drive_performance.rows"
                  :key="`drive-perf-${row.sample_no}`"
                  class="grid grid-cols-3 gap-2 items-center"
                >
                  <div>{{ row.sample_no }}</div>
                  <el-select v-model="row.status" placeholder="OK / NG">
                    <el-option label="OK" value="OK" />
                    <el-option label="NG" value="NG" />
                  </el-select>
                  <div :class="failClass(rowFailByResult(row))">{{ row.result }}</div>
                </div>
              </div>
            </div>

            <div>
              <div class="font-medium mb-2">延展性</div>
              <div class="space-y-2">
                <div
                  v-for="row in state.ductility.rows"
                  :key="`ductility-${row.sample_no}`"
                  class="grid grid-cols-3 gap-2 items-center"
                >
                  <div>{{ row.sample_no }}</div>
                  <el-select v-model="row.status" placeholder="OK / NG">
                    <el-option label="OK" value="OK" />
                    <el-option label="NG" value="NG" />
                  </el-select>
                  <div :class="failClass(rowFailByResult(row))">{{ row.result }}</div>
                </div>
              </div>
            </div>
          </div>
        </el-card>
      </div>
    </main>

    <!-- FOOTER -->
    <footer class="lab-footer">
      <div class="lab-shell lab-footer-inner">
        <div class="text-sm text-gray-500">
          <span v-if="state.reportId">目前報告 ID：{{ state.reportId }}</span>
        </div>
        <div class="lab-footer-actions">
          <el-button type="primary" @click="saveReport" :loading="state.saving">儲存報告</el-button>
        </div>
      </div>
    </footer>

    <!-- 使用說明 -->
    <el-dialog v-model="showGuide" title="機械性質試驗紀錄表－使用說明" width="700px">
      <div class="text-sm leading-6 space-y-2">
        <p><b>1. 基本資料</b>：先填寫報告編號、品名、批號、材質、測試人員與測試日期等資訊。</p>
        <p><b>2. 新建報告</b>：可點「新建報告」開啟模板清單，選擇模板後建立一份新的報告。</p>
        <p><b>3. 載入既有報告</b>：點擊「載入報告」後輸入報告 ID，系統會帶入舊有的檢驗紀錄。</p>
        <p><b>4. 複製成新報告</b>：先載入既有檢驗紀錄，再點擊「複製成新報告」，快速另存成一份新的檢驗紀錄。</p>
        <p><b>5. 複製模式</b>：可選擇「只複製模板」或「連同數據一起複製」。只複製模板時會保留規格與方法，但會清空量測值與判定結果。</p>
        <p><b>6. 輸入測試數據</b>：各測試區塊輸入量測值（硬度、扭力、膜厚、鹽霧、氫脆等）。</p>
        <p><b>7. 自動判定</b>：點擊各區塊「自動判定」或上方「全部判定」，系統會依規格自動判定 PASS / FAIL。</p>
        <p><b>8. 異常提示</b>：不符合規格的數據會以紅字顯示，方便 QC 快速檢查。</p>
        <p><b>9. 儲存報告</b>：完成輸入後點擊右下角「儲存報告」。若是複製後的新報告，系統會以新紀錄方式儲存。</p>
        <p><b>10. 匯出報告</b>：點擊「匯出 DOCX」可生成正式檢驗報告文件。</p>
      </div>
    </el-dialog>

    <!-- 複製成新報告 -->
    <el-dialog v-model="showDuplicate" title="複製成新報告" width="560px">
      <div class="space-y-4 text-sm">
        <div class="text-gray-600">
          目前可把已載入的檢驗紀錄另存成一份新的報告。新的報告會清除原本的報告 ID，並在下次按「儲存報告」時建立新紀錄。
        </div>

        <el-radio-group v-model="duplicateMode">
          <el-radio label="template">只複製模板（保留規格 / 方法，清空量測值與判定）</el-radio>
          <el-radio label="full">連同數據一起複製（保留量測值）</el-radio>
        </el-radio-group>
      </div>

      <template #footer>
        <div class="flex justify-end gap-2">
          <el-button @click="showDuplicate = false">取消</el-button>
          <el-button type="primary" @click="doDuplicate">確認複製</el-button>
        </div>
      </template>
    </el-dialog>

    <!-- 模板選擇 -->
    <el-dialog v-model="showTemplatePicker" title="選擇模板" width="760px">
      <div class="space-y-4">
        <div class="flex gap-2">
          <el-input
            v-model="templateState.keyword"
            placeholder="搜尋模板代碼 / 模板名稱 / 品名 / 規格"
            @keyup.enter="searchTemplates"
          />
          <el-button @click="searchTemplates" :loading="templateState.loading">搜尋</el-button>
        </div>

        <div class="border rounded-md overflow-hidden">
          <div class="max-h-80 overflow-y-auto">
            <table class="w-full text-sm border-collapse">
              <thead>
                <tr class="bg-gray-50">
                  <th class="border p-2 w-12"></th>
                  <th class="border p-2">模板代碼</th>
                  <th class="border p-2">模板名稱</th>
                  <th class="border p-2">品名</th>
                  <th class="border p-2">規格</th>
                  <th class="border p-2">材質</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in templateState.list" :key="row.id">
                  <td class="border p-2 text-center">
                    <el-radio v-model="templateState.selectedId" :label="row.id"> </el-radio>
                  </td>
                  <td class="border p-2">{{ row.template_code }}</td>
                  <td class="border p-2">{{ row.template_name }}</td>
                  <td class="border p-2">{{ row.product_name }}</td>
                  <td class="border p-2">{{ row.spec_desc }}</td>
                  <td class="border p-2">{{ row.material }}</td>
                </tr>
                <tr v-if="!templateState.loading && templateState.list.length === 0">
                  <td class="border p-4 text-center text-gray-400" colspan="6">查無模板資料</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <template #footer>
        <div class="flex justify-between items-center">
          <div class="text-xs text-gray-500">
            可先選模板帶入畫面，或直接由模板建立一份新報告
          </div>
          <div class="flex gap-2">
            <el-button @click="showTemplatePicker = false">取消</el-button>
            <el-button @click="useSelectedTemplate">只載入模板</el-button>
            <el-button type="primary" @click="createReportBySelectedTemplate">建立新報告</el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <el-dialog v-model="searchDialogVisible" title="搜尋委託單" width="960px">
      <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
        <el-input v-model="searchForm.part_no" placeholder="Part No." clearable />
        <el-input v-model="searchForm.drawing_no" placeholder="圖號" clearable />
        <el-input v-model="searchForm.sample_spec" placeholder="尺寸" clearable />
      </div>

      <div class="flex gap-2 my-4">
        <el-button type="primary" @click="searchLabOrdersAction" :loading="searchLoading">搜尋</el-button>
        <el-button plain @click="resetSearchForm">清除條件</el-button>
      </div>

      <el-table :data="searchResults" border height="360">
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
import { reactive, ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useLabMech } from '@/composables/useLabMech'
import { uploadLabMechImage } from '@/utils/labMech'
import { fetchLabOrderByLabNo, searchLabOrders } from '@/utils/labOrder'

const {
  state,
  overallSummary,
  failClass,
  rowFailByResult,
  loadReport,
  saveReport,
  exportDocx,
  resetForm,
  judgeSection,
  judgeAll,
  templateState,
  loadTemplateList,
  loadTemplateDetail,
  createNewReportFromTemplate,
} = useLabMech()
const route = useRoute()

const showGuide = ref(false)
const showDuplicate = ref(false)
const duplicateMode = ref('template')
const showTemplatePicker = ref(false)
const orderLoading = ref(false)
const searchLoading = ref(false)
const searchDialogVisible = ref(false)
const searchResults = ref([])
const searchForm = reactive({
  part_no: '',
  drawing_no: '',
  sample_spec: '',
})
const linkedOrder = reactive({
  lab_no: '',
  customer_name: '',
  contact_name: '',
  contact_tel: '',
  contact_email: '',
  order_no: '',
  sample_desc: '',
  sample_spec: '',
  material_no: '',
})

const sectionKeys = [
  'core_hardness',
  'surface_hardness',
  'decarb',
  'ductility',
  'hydrogen',
  'drilling_speed',
  'torque',
  'salt_spray',
  'coating_thickness',
  'drive_torque',
  'drive_performance',
]

function resetSectionResult(section) {
  section.pass_count = 0
  section.fail_count = 0
  section.result = ''
}

function clearRowsByMode(section) {
  if (section.judge_mode === 'numeric_range') {
    if (section.test_code === 'core_hardness' || section.test_code === 'surface_hardness') {
      section.rows = (section.rows || []).map((row, idx) => ({
        ...row,
        sample_no: idx + 1,
        values: ['', '', ''],
        avg_value: '',
        judge_value: '',
        result: '',
        is_out_of_spec: false,
        remark: '',
      }))
    } else {
      section.rows = (section.rows || []).map((row, idx) => ({
        ...row,
        sample_no: idx + 1,
        value: '',
        avg_value: '',
        judge_value: '',
        result: '',
        is_out_of_spec: false,
        remark: '',
      }))
    }
  } else if (section.judge_mode === 'ok_ng') {
    section.rows = (section.rows || []).map((row, idx) => ({
      ...row,
      sample_no: idx + 1,
      status: '',
      result: '',
      is_out_of_spec: false,
      remark: '',
    }))
  } else if (section.judge_mode === 'decarb') {
    section.rows = (section.rows || []).map((row, idx) => ({
      ...row,
      sample_no: idx + 1,
      hv1: '',
      hv2: '',
      hv3: '',
      hv2_ok: true,
      hv3_ok: true,
      result: '',
    }))
  } else if (section.judge_mode === 'hydrogen') {
    section.rows = (section.rows || []).map((row, idx) => ({
      ...row,
      sample_no: idx + 1,
      tighten_at: '',
      remove_at: '',
      status: '',
      result: '',
    }))
    section.data = {
      ...section.data,
      plate_thickness: section.data?.plate_thickness || '',
      hole_diameter: section.data?.hole_diameter || '',
      plate_hardness: section.data?.plate_hardness || '',
      tighter_torque: section.data?.tighter_torque || '',
      no_failures_after_hours: section.data?.no_failures_after_hours || '',
      sample_count: section.data?.sample_count || section.sample_count || 10,
    }
  } else if (section.judge_mode === 'salt_spray') {
    section.data = {
      ...section.data,
      start_at: '',
      end_at: '',
      actual_hours: '',
      no_rust_pcs: 0,
      white_rust_pcs: 0,
      red_rust_pcs: 0,
      result: '',
    }
  }
}

function doDuplicate() {
  state.reportId = null
  state.header.report_no = ''
  state.header.entrust_no = ''
  state.header.test_date = ''
  state.header.complete_date = ''
  state.header.remarks = ''
  state.header.mech_images = []
  clearLinkedOrder()

  for (const key of sectionKeys) {
    const section = state[key]
    if (!section) continue
    resetSectionResult(section)
    if (duplicateMode.value === 'template') {
      clearRowsByMode(section)
    }
  }

  showDuplicate.value = false
  ElMessage.success(
    duplicateMode.value === 'template'
      ? '已複製為新報告（模板模式）'
      : '已複製為新報告（含原始數據）'
  )
}

async function openTemplatePicker() {
  showTemplatePicker.value = true
  await loadTemplateList(templateState.keyword)
}

async function searchTemplates() {
  await loadTemplateList(templateState.keyword)
}

async function useSelectedTemplate() {
  if (!templateState.selectedId) {
    ElMessage.warning('請先選擇模板')
    return
  }

  const r = await loadTemplateDetail(templateState.selectedId)
  if (r?.ok) {
    showTemplatePicker.value = false
  }
}

async function createReportBySelectedTemplate() {
  if (!templateState.selectedId) {
    ElMessage.warning('請先選擇模板')
    return
  }

  const r1 = await loadTemplateDetail(templateState.selectedId)
  if (!r1?.ok) return

  const r2 = await createNewReportFromTemplate(templateState.selectedId)
  if (r2?.ok) {
    showTemplatePicker.value = false
  }
}

async function loadReportWithOrder() {
  const r = await loadReport()
  if (r?.ok && state.header.entrust_no) {
    await loadLabOrder(state.header.entrust_no)
  }
}

async function uploadMechImage(option) {
  try {
    const r = await uploadLabMechImage(option.file)
    const next = Array.isArray(state.header.mech_images) ? [...state.header.mech_images] : []
    next.push(r.image)
    state.header.mech_images = next
    ElMessage.success('圖片上傳成功')
    option.onSuccess?.(r)
  } catch (e) {
    ElMessage.error(e.message || '圖片上傳失敗')
    option.onError?.(e)
  }
}

function removeMechImage(target) {
  state.header.mech_images = (state.header.mech_images || []).filter(
    (img) => (img.path || img.url) !== (target.path || target.url)
  )
}

function applyLabOrderToHeader(values = {}) {
  linkedOrder.lab_no = values.lab_no || ''
  linkedOrder.customer_name = values.customer_name || ''
  linkedOrder.contact_name = values.contact_name || ''
  linkedOrder.contact_tel = values.contact_tel || ''
  linkedOrder.contact_email = values.contact_email || ''
  linkedOrder.order_no = values.order_no || ''
  linkedOrder.sample_desc = values.sample_desc || ''
  linkedOrder.sample_spec = values.sample_spec || ''
  linkedOrder.material_no = values.material_no || ''

  state.header.entrust_no = values.lab_no || state.header.entrust_no
  state.header.product_name = values.sample_desc || state.header.product_name
  state.header.spec_desc = values.sample_spec || state.header.spec_desc
  state.header.lot_no = values.lot_no || state.header.lot_no
  state.header.lot_qty = values.production_qty ?? state.header.lot_qty
  state.header.material = values.material_no || state.header.material

  if ((values?.report?.rule_type || '').includes('法規')) {
    state.header.standard_type = 'regulation'
  } else if (values?.report?.rule_has_drawing || values?.report?.rule_drawing) {
    state.header.standard_type = 'drawing'
  }

  state.header.standard_desc =
    values?.report?.rule_spec ||
    values?.report?.rule_drawing ||
    state.header.standard_desc
}

async function loadLabOrder(labNoArg = state.header.entrust_no) {
  const labNo = String(labNoArg || '').trim()
  if (!labNo) {
    ElMessage.warning('請先輸入委託編號')
    return
  }

  orderLoading.value = true
  try {
    const r = await fetchLabOrderByLabNo(labNo)
    applyLabOrderToHeader(r.form?.values || {})
    ElMessage.success(`已帶入委託單 ${labNo}`)
  } catch (e) {
    ElMessage.error(e.message || '帶入委託資料失敗')
  } finally {
    orderLoading.value = false
  }
}

function resetSearchForm() {
  searchForm.part_no = ''
  searchForm.drawing_no = ''
  searchForm.sample_spec = ''
  searchResults.value = []
}

async function searchLabOrdersAction() {
  const filters = {
    part_no: searchForm.part_no,
    drawing_no: searchForm.drawing_no,
    sample_spec: searchForm.sample_spec,
  }

  if (!Object.values(filters).some(v => String(v || '').trim())) {
    ElMessage.warning('請至少輸入 Part No.、圖號、尺寸 其中一項')
    return
  }

  searchLoading.value = true
  try {
    const r = await searchLabOrders(filters)
    searchResults.value = Array.isArray(r.rows) ? r.rows : []
    if (!searchResults.value.length) {
      ElMessage.warning('查無符合的委託單')
    }
  } catch (e) {
    ElMessage.error(e.message || '搜尋委託單失敗')
  } finally {
    searchLoading.value = false
  }
}

function selectSearchedOrder(row) {
  applyLabOrderToHeader(row?.values || {})
  searchDialogVisible.value = false
  ElMessage.success(`已帶入委託單 ${row?.lab_no || ''}`)
}

function clearLinkedOrder() {
  linkedOrder.lab_no = ''
  linkedOrder.customer_name = ''
  linkedOrder.contact_name = ''
  linkedOrder.contact_tel = ''
  linkedOrder.contact_email = ''
  linkedOrder.order_no = ''
  linkedOrder.sample_desc = ''
  linkedOrder.sample_spec = ''
  linkedOrder.material_no = ''
}

onMounted(async () => {
  const labNo = route.query.lab_no
  if (labNo) {
    state.header.entrust_no = String(labNo)
    await loadLabOrder(String(labNo))
  }
})
</script>

<style scoped>
.lab-page {
  height: 100vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  background: #f5f7fa;
}

.lab-shell {
  width: 100%;
  max-width: 1400px;
  margin: 0 auto;
  padding-left: 16px;
  padding-right: 16px;
}

.lab-header {
  flex: 0 0 auto;
  position: sticky;
  top: 0;
  z-index: 20;
  background: #fff;
  border-bottom: 1px solid #e5e7eb;
}

.lab-toolbar {
  min-height: 64px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 12px;
  padding-bottom: 12px;
}

.lab-title {
  font-size: 22px;
  font-weight: 700;
  line-height: 1.2;
}

.lab-toolbar-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.lab-main {
  flex: 1 1 auto;
  min-height: 0;
  overflow: hidden;
}

.lab-scroll-area {
  height: 100%;
  overflow-y: auto;
  overflow-x: hidden;
  padding-top: 16px;
  padding-bottom: 16px;
}

.lab-footer {
  flex: 0 0 auto;
  position: sticky;
  bottom: 0;
  z-index: 20;
  background: #fff;
  border-top: 1px solid #e5e7eb;
}

.lab-footer-inner {
  min-height: 68px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 10px;
  padding-bottom: 10px;
}

.lab-footer-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}

:deep(.el-input-number) {
  width: 100%;
}

.lab-image-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 12px;
}

.lab-image-card {
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  padding: 8px;
  background: #fff;
}

.lab-image-preview {
  width: 100%;
  height: 160px;
  object-fit: cover;
  border-radius: 8px;
  display: block;
  background: #f3f4f6;
}

.lab-image-meta {
  margin-top: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.lab-image-name {
  font-size: 12px;
  color: #4b5563;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
