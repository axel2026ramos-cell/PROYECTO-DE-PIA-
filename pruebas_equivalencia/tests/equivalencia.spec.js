// Prueba de equivalencia: script V4 (decision_integrada) vs. prototipo real
// (updateIntegratedDecision en src/main.js).
//
// Qué hace: abre el prototipo real en Chromium, sustituye SOLO las respuestas
// de la API (/api/...) por respuestas controladas (riesgo RF y detección YOLO
// de cada caso), pulsa los mismos botones que pulsaría el usuario y lee la
// decisión que muestra la pantalla. Esa decisión la calcula el código real
// del prototipo; la prueba no la calcula.
//
// No modifica ningún archivo del prototipo. No necesita el backend encendido.

import { test, expect } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import { execSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const AQUI = path.dirname(fileURLToPath(import.meta.url))
const RAIZ_PRUEBAS = path.resolve(AQUI, '..')
const RAIZ_PROTOTIPO = path.resolve(RAIZ_PRUEBAS, '..')
const CSV_CASOS = path.join(RAIZ_PRUEBAS, 'datos', 'casos_equivalencia.csv')
const DIR_EVIDENCIA = path.join(RAIZ_PRUEBAS, 'evidencia')
const DIR_CAPTURAS = path.join(DIR_EVIDENCIA, 'capturas')
const MAQUINA = 'M07'

// ---------- lectura de los casos generados por el script V4 ----------
function leerCasos() {
  const texto = fs.readFileSync(CSV_CASOS, 'utf8').replace(/^﻿/, '')
  const [cab, ...filas] = texto.trim().split(/\r?\n/)
  const cols = cab.split(';')
  return filas.map(f => {
    const v = f.split(';')
    return Object.fromEntries(cols.map((c, i) => [c, v[i]]))
  })
}
const CASOS = leerCasos()

// Nombres tomados de public/data/fallas_amef.json y de visualDefectCatalog (main.js).
// Falla dominante que devolvería el Random Forest según el NPR del caso.
// 126 -> F03 (dominante real de M07–M12); 392 -> F01 (único NPR ≥ 300 en RF).
const FALLA_RF = {
  126: { code: 'F03', mode: 'Rotura de hilo' },
  392: { code: 'F01', mode: 'Rotura de aguja' }
}
const NOMBRE_CLASE = {
  D01: 'Raya vertical',
  D04: 'Defecto en el elástico',
  D09: 'Tejido incorrecto parcial'
}

// PNG de 1×1 px: solo sirve para habilitar el botón; la "detección" la fija el mock.
const PNG_1PX = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=',
  'base64'
)

function respuestaRiesgo(caso) {
  const r = caso.riesgo
  const probs = { bajo: 0.1, medio: 0.1, alto: 0.1 }
  probs[r] = 0.8
  const f = FALLA_RF[caso.npr_rf]
  return {
    machine_id: MAQUINA,
    predicted_risk: r,
    confidence: 0.8,
    probabilities: probs,
    scope: 'Respuesta controlada para prueba de equivalencia',
    model: 'Mock de prueba (no es el modelo RF)',
    source_month: 'prueba',
    target_month: 'prueba',
    dominant_failure: f.code,
    failure_mode: f.mode,
    npr: Number(caso.npr_rf),
    recommended_action: 'Prueba',
    notice: 'Respuesta simulada por la prueba de equivalencia'
  }
}

function respuestaPrediccion(caso) {
  const detecciones =
    caso.visual === 'Conforme'
      ? []
      : [{
          class_id: 0,
          class_code: caso.visual,
          class_name: NOMBRE_CLASE[caso.visual] || caso.visual,
          confidence: 0.9,
          bbox_xyxy: [0, 0, 1, 1]
        }]
  return {
    detections: detecciones,
    image_width: 1,
    image_height: 1,
    recommended_action: 'Prueba'
  }
}

const resultados = []

test.describe.configure({ mode: 'serial' })

test.beforeAll(() => {
  fs.mkdirSync(DIR_CAPTURAS, { recursive: true })
})

for (const caso of CASOS) {
  test(`${caso.id} · ${caso.visual} · riesgo ${caso.riesgo} · NPR RF ${caso.npr_rf}`, async ({ page }) => {
    const erroresConsola = []
    const umbralesEnviados = []
    page.on('pageerror', e => erroresConsola.push(String(e)))

    // Interceptar solo /api/... ; el resto (HTML, JS, datos del prototipo) es real.
    await page.route(/\/api\//, async route => {
      const url = new URL(route.request().url())
      const p = url.pathname.replace(/^.*\/api/, '')
      if (p === '/health') {
        return route.fulfill({ json: { status: 'ok', model_loaded: true, risk_model_loaded: true } })
      }
      if (p === '/demo/images') {
        return route.fulfill({ json: [] }) // sin cola automática: modo manual
      }
      if (p.startsWith('/risk/')) {
        return route.fulfill({ json: respuestaRiesgo(caso) })
      }
      if (p.startsWith('/predict')) {
        umbralesEnviados.push(url.searchParams.get('conf'))
        return route.fulfill({ json: respuestaPrediccion(caso) })
      }
      return route.fulfill({ status: 404, body: 'ruta no simulada' })
    })

    await page.goto('./')

    // 1) API "conectada"
    await expect(page.locator('#yoloApiStatus')).toHaveClass(/online/, { timeout: 30_000 })

    // 2) Máquina M07 (selector real)
    await expect(page.locator(`#machineSelect option[value="${MAQUINA}"]`)).toHaveCount(1, { timeout: 30_000 })
    await page.selectOption('#machineSelect', MAQUINA)

    // 3) Riesgo RF (botón real; respuesta controlada)
    await expect(page.locator('#riskAnalyzeButton')).toBeEnabled({ timeout: 30_000 })
    await page.locator('#riskAnalyzeButton').evaluate(b => b.click())
    const etiqueta = caso.riesgo.charAt(0).toUpperCase() + caso.riesgo.slice(1)
    await expect(page.locator('#riskLevel')).toHaveText(etiqueta, { timeout: 15_000 })

    // 4) Imagen + YOLO (botón real; detección controlada)
    await page.setInputFiles('#visualImageInput', {
      name: `${caso.id}.png`, mimeType: 'image/png', buffer: PNG_1PX
    })
    await expect(page.locator('#visualAnalyzeButton')).toBeEnabled({ timeout: 15_000 })
    await page.locator('#visualAnalyzeButton').evaluate(b => b.click())
    await expect(page.locator('#visualResultStatus')).toHaveText(/^(Conforme|No conforme)$/, { timeout: 15_000 })

    // 5) Leer la decisión que calculó el prototipo
    const estado = (await page.locator('#integratedDecisionStatus').textContent()).trim()
    const accion = (await page.locator('#integratedDecisionAction').textContent()).trim()
    const motivo = (await page.locator('#integratedDecisionReason').textContent()).trim()
    const clase = (await page.locator('#decisionOutputCard').getAttribute('class')) || ''
    const nivel = (clase.match(/decision-(normal|preventive|warning|high|critical)/) || [])[1] || 'sin nivel'

    await page.locator('#decisionOutputCard').scrollIntoViewIfNeeded().catch(() => {})
    await page.screenshot({ path: path.join(DIR_CAPTURAS, `${caso.id}.png`), fullPage: false })

    const coincide = nivel === caso.nivel_esperado && estado === caso.estado_esperado
    resultados.push({
      id: caso.id, visual: caso.visual, riesgo: caso.riesgo, npr_rf: caso.npr_rf,
      nivel_esperado: caso.nivel_esperado, nivel_prototipo: nivel,
      estado_esperado: caso.estado_esperado, estado_prototipo: estado,
      accion_prototipo: accion, motivo_prototipo: motivo,
      umbral_conf_enviado: umbralesEnviados.join('|'),
      errores_js: erroresConsola.join(' | '),
      coincide
    })

    expect(nivel, `${caso.id}: nivel`).toBe(caso.nivel_esperado)
    expect(estado, `${caso.id}: estado`).toBe(caso.estado_esperado)
  })
}

test.afterAll(async ({ browser }) => {
  const sha = f => crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex')
  const git = cmd => {
    try { return execSync(cmd, { cwd: RAIZ_PROTOTIPO }).toString().trim() } catch { return 'no disponible' }
  }
  const mainJs = path.join(RAIZ_PROTOTIPO, 'src', 'main.js')
  const n = resultados.length
  const ok = resultados.filter(r => r.coincide).length
  const meta = {
    fecha_ejecucion: new Date().toISOString(),
    commit_prototipo: git('git rev-parse HEAD'),
    cambios_sin_commit_en_src: git('git status --porcelain -- src') || 'ninguno',
    sha256_main_js: fs.existsSync(mainJs) ? sha(mainJs) : 'no encontrado',
    sha256_casos_csv: sha(CSV_CASOS),
    navegador: `chromium ${browser.version()}`,
    casos_ejecutados: n,
    casos_coincidentes: ok,
    porcentaje_coincidencia: n ? Math.round((ok / n) * 1000) / 10 : 0,
    criterio_aprobacion: '24/24 casos coincidentes (100 %) en nivel y estado',
    veredicto: n === 24 && ok === 24 ? 'EQUIVALENTE' : 'NO EQUIVALENTE / INCOMPLETO'
  }
  fs.writeFileSync(path.join(DIR_EVIDENCIA, 'resultados_equivalencia.json'),
    JSON.stringify({ meta, resultados }, null, 2), 'utf8')

  const cols = Object.keys(resultados[0] || { id: '' })
  const esc = v => `"${String(v ?? '').replaceAll('"', '""')}"`
  const csv = [cols.join(';'), ...resultados.map(r => cols.map(c => esc(r[c])).join(';'))].join('\r\n')
  fs.writeFileSync(path.join(DIR_EVIDENCIA, 'resultados_equivalencia.csv'), '﻿' + csv, 'utf8')

  console.log(`\nEquivalencia: ${ok}/${n} casos (${meta.porcentaje_coincidencia} %) → ${meta.veredicto}`)
  console.log(`Commit: ${meta.commit_prototipo} · SHA256 main.js: ${meta.sha256_main_js.slice(0, 12)}…`)
})
