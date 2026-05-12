// frontend/src/api/labMech.js
const api = (path) => `/ai/api/${String(path).replace(/^\/+/, '')}`
// --- fetch helpers ---
async function fetchJson(url, options) {
  const resp = await fetch(url, {
    credentials: 'include',
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(options?.headers || {}),
    },
  })

  const ct = resp.headers.get('content-type') || ''
  const text = await resp.text()

  if (!ct.includes('application/json')) {
    throw new Error(`Not JSON: ${resp.status} ${text.slice(0, 120)}`)
  }

  const json = JSON.parse(text)

  if (!resp.ok) {
    throw new Error(json?.msg || `HTTP ${resp.status}`)
  }

  return json
}

async function safeJson(r) {
  try {
    return await r.json()
  } catch (e) {
    return {
      ok: false,
      msg: 'Invalid JSON response',
      status: r.status
    }
  }
}


/* ===============================
   Template
================================ */

export async function fetchLabMechTemplate() {
  const r = await fetch(api('lab/mech/template'), {
    credentials: 'include'
  })
  return safeJson(r)
}


/* ===============================
   Judge
================================ */

export async function judgeLabMechTest(payload) {
  return await fetchJson(api('lab/mech/judge'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}


/* ===============================
   Reports
================================ */

export async function createLabMechReport(payload) {
  return await fetchJson(api('lab/mech/reports'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function getLabMechReport(reportId) {
  return await fetchJson(api(`lab/mech/reports/${reportId}`))
}


export async function updateLabMechReport(reportId, payload) {
  return await fetchJson(api(`lab/mech/reports/${reportId}`), {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

export async function uploadLabMechImage(file) {
  const formData = new FormData()
  formData.append('file', file)

  const resp = await fetch(api('lab/mech/upload-image'), {
    method: 'POST',
    credentials: 'include',
    body: formData,
  })

  const json = await safeJson(resp)
  if (!resp.ok || !json?.ok) {
    throw new Error(json?.msg || `HTTP ${resp.status}`)
  }
  return json
}

/* ===============================
   DOCX Export
================================ */

export async function exportLabMechDocx(reportId) {
  return await fetchJson(api(`lab/mech/reports/${reportId}/export-docx`), {
    method: 'POST',
  })
}


export function downloadLabMechDocx(exportId) {
  const url = api(`lab/mech/exports/${exportId}.docx`)
  window.open(url, '_blank')
}
