// src/composables/useLabMechJudge.js

function toNumber(v) {
  if (v === '' || v === null || v === undefined) return null
  const n = Number(v)
  return Number.isFinite(n) ? n : null
}

function toInt(v, fallback = 0) {
  const n = parseInt(v, 10)
  return Number.isFinite(n) ? n : fallback
}

/**
 * 四捨六入，五成雙
 * 例：
 * 24.5 -> 24
 * 25.5 -> 26
 */
export function roundHalfEven(value) {
  const n = toNumber(value)
  if (n === null) return null

  const floor = Math.floor(n)
  const diff = n - floor

  if (diff < 0.5) return floor
  if (diff > 0.5) return floor + 1
  return floor % 2 === 0 ? floor : floor + 1
}

export function calcAverage(values = []) {
  const nums = values.map(toNumber).filter(v => v !== null)
  if (!nums.length) return null
  return nums.reduce((s, x) => s + x, 0) / nums.length
}

export function formatAvg(value, digits = 3) {
  const n = toNumber(value)
  if (n === null) return ''
  return n.toFixed(digits).replace(/\.000$/, '').replace(/(\.\d*?)0+$/, '$1')
}

export function inRange(value, min, max) {
  const v = toNumber(value)
  const mn = toNumber(min)
  const mx = toNumber(max)

  if (v === null) return false
  if (mn !== null && v < mn) return false
  if (mx !== null && v > mx) return false
  return true
}

export function judgeHardnessRow(row, specMin, specMax) {
  const avg = calcAverage(row.values || [])
  const judgeValue = roundHalfEven(avg)
  const ok = inRange(judgeValue, specMin, specMax)

  return {
    ...row,
    avg_value: avg === null ? '' : formatAvg(avg),
    judge_value: judgeValue ?? '',
    result: ok ? 'PASS' : 'FAIL',
    is_out_of_spec: !ok,
  }
}

export function judgeNumericRow(row, specMin, specMax) {
  const value = toNumber(row.value)
  const ok = inRange(value, specMin, specMax)

  return {
    ...row,
    value: row.value,
    result: ok ? 'PASS' : 'FAIL',
    is_out_of_spec: !ok,
  }
}

export function judgeOkNgRow(row) {
  const status = String(row.status || '').trim().toUpperCase()
  const ok = status === 'OK'

  return {
    ...row,
    status,
    result: ok ? 'PASS' : 'FAIL',
    is_out_of_spec: !ok,
  }
}

export function judgeDecarbRow(row) {
  const hv1 = toNumber(row.hv1)
  const hv2 = toNumber(row.hv2)
  const hv3 = toNumber(row.hv3)

  if (hv1 === null || hv2 === null || hv3 === null) {
    return {
      ...row,
      hv2_ok: false,
      hv3_ok: false,
      result: '',
    }
  }

  const hv2_ok = hv2 >= hv1 - 30
  const hv3_ok = hv3 <= hv1 + 30
  const ok = hv2_ok && hv3_ok

  return {
    ...row,
    hv2_ok,
    hv3_ok,
    result: ok ? 'PASS' : 'FAIL',
  }
}

export function calcSummaryFromRows(rows = []) {
  const pass_count = rows.filter(r => r.result === 'PASS').length
  const fail_count = rows.filter(r => r.result === 'FAIL').length
  const result = fail_count > 0 ? 'FAIL' : (pass_count > 0 ? 'PASS' : '')

  return { pass_count, fail_count, result }
}

export function judgeHardnessSection(section) {
  const rows = (section.rows || []).map(row =>
    judgeHardnessRow(row, section.spec_min, section.spec_max)
  )

  return {
    rows,
    summary: calcSummaryFromRows(rows),
  }
}

export function judgeNumericSection(section) {
  const rows = (section.rows || []).map(row =>
    judgeNumericRow(row, section.spec_min, section.spec_max)
  )

  return {
    rows,
    summary: calcSummaryFromRows(rows),
  }
}

export function judgeOkNgSection(section) {
  const rows = (section.rows || []).map(judgeOkNgRow)

  return {
    rows,
    summary: calcSummaryFromRows(rows),
  }
}

export function judgeDecarbSection(section) {
  const rows = (section.rows || []).map(judgeDecarbRow)

  return {
    rows,
    summary: calcSummaryFromRows(rows),
  }
}

export function calcDateTimeByHours(startAt, hours) {
  if (!startAt || hours === '' || hours === null || hours === undefined) return ''

  const dt = new Date(String(startAt).replace(' ', 'T'))
  if (Number.isNaN(dt.getTime())) return ''

  const h = toInt(hours, 0)
  dt.setHours(dt.getHours() + h)

  const yyyy = dt.getFullYear()
  const mm = String(dt.getMonth() + 1).padStart(2, '0')
  const dd = String(dt.getDate()).padStart(2, '0')
  const hh = String(dt.getHours()).padStart(2, '0')
  const mi = String(dt.getMinutes()).padStart(2, '0')
  const ss = String(dt.getSeconds()).padStart(2, '0')

  return `${yyyy}-${mm}-${dd} ${hh}:${mi}:${ss}`
}

export function judgeSaltSprayData(data = {}) {
  const specHours = toNumber(data.spec_hours)
  const actualHours = toNumber(data.actual_hours)

  const noRust = toInt(data.no_rust_pcs, 0)
  const whiteRust = toInt(data.white_rust_pcs, 0)
  const redRust = toInt(data.red_rust_pcs, 0)

  let result = ''
  let is_out_of_spec = false

  if (specHours !== null && actualHours !== null) {
    result = actualHours >= specHours ? 'PASS' : 'FAIL'
    is_out_of_spec = result === 'FAIL'
  }

  return {
    ...data,
    end_at: calcDateTimeByHours(data.start_at, data.spec_hours),
    no_rust_pcs: noRust,
    white_rust_pcs: whiteRust,
    red_rust_pcs: redRust,
    result,
    is_out_of_spec,
    pass_count: noRust,
    fail_count: whiteRust + redRust,
  }
}

export function judgeHydrogenSection(section) {
  const rows = (section.rows || []).map(row => {
    const status = String(row.status || '').trim().toUpperCase()
    const ok = status === 'OK'
    return {
      ...row,
      status,
      result: ok ? 'PASS' : 'FAIL',
    }
  })

  return {
    rows,
    summary: calcSummaryFromRows(rows),
  }
}

export function getOverallSummary(sections = []) {
  const passCount = sections.reduce((s, x) => s + Number(x.pass_count || 0), 0)
  const failCount = sections.reduce((s, x) => s + Number(x.fail_count || 0), 0)
  const judgedSections = sections.filter(x => x.result).length
  const failSections = sections.filter(x => x.result === 'FAIL').length

  return {
    passCount,
    failCount,
    judgedSections,
    failSections,
    finalResult: failSections > 0 ? 'FAIL' : (judgedSections > 0 ? 'PASS' : ''),
  }
}