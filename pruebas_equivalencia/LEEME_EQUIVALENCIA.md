# Prueba de equivalencia: script V4 ↔ Prototipo Digital Textil (V20.4)

## Para qué sirve

El script `v4_escenarios_dicapri.py` simula miles de medias con una **copia en Python** de la lógica de decisión del prototipo. Antes de atribuir sus resultados al artefacto hay que demostrar que esa copia decide **igual** que el prototipo real. Si no lo hace, los resultados de V4 son de "un modelo parecido", no del artefacto.

La evidencia tiene dos partes:

| Parte | Qué cubre | Cómo se verifica |
|---|---|---|
| A. Prueba automática (esta carpeta) | La decisión integrada YOLO + RF + AMEF: 24 combinaciones (4 resultados visuales × 3 riesgos × 2 NPR) | Playwright abre **tu prototipo real**, pulsa los botones y lee la decisión en pantalla |
| B. Inspección de código | Las reglas del ciclo: 2 defectos seguidos, validación de 2 medias, recurrencia 6/24 y paradas por sensores | Tabla de abajo, con las líneas de `main.js` del commit `cddd62e` |

## Qué NO hace

- No modifica ningún archivo del prototipo. Solo agrega esta carpeta.
- No usa el backend ni los modelos. Las respuestas de `/api/risk` y `/api/predict` se sustituyen por valores controlados, porque lo que se prueba es **la regla de decisión del frontend**, no el desempeño de YOLO ni del RF (eso se valida en V5).
- No sirve como prueba de exactitud del modelo visual.

## Pasos en Visual Studio Code (Windows / PowerShell)

1. Copia la carpeta `pruebas_equivalencia` **dentro de la raíz del prototipo**, al lado de `package.json`, `index.html` y `vite.config.js`.
2. Confirma que estás en la versión congelada:
   ```powershell
   git rev-parse --short HEAD     # debe mostrar cddd62e
   git status -- src              # no debe haber cambios sin commit
   ```
3. Abre una terminal en `pruebas_equivalencia` e instala Playwright (una sola vez):
   ```powershell
   cd pruebas_equivalencia
   npm install
   npx playwright install chromium
   ```
4. Ejecuta la prueba. Si el prototipo no está levantado, Playwright corre `npm run dev` por ti. Si ya lo tienes en el puerto 5173, lo reutiliza.
   ```powershell
   npx playwright test
   ```
5. Revisa el resultado en la terminal:
   ```
   Equivalencia: 24/24 casos (100 %) → EQUIVALENTE
   ```
   Para ver el informe visual: `npx playwright show-report`.

## Criterio de aprobación

**24 de 24 casos coinciden en nivel y estado (100 %).** La regla es determinista, así que un solo caso distinto significa que el script no replica al prototipo. En ese caso no se corrige "a ojo": se registra la diferencia, se ajusta el script y se repite la prueba completa.

## Evidencia que debes conservar (anexo de V4)

Carpeta `evidencia/`, generada automáticamente:

- `resultados_equivalencia.json`: fecha, commit, SHA256 de `src/main.js`, SHA256 de los casos, navegador y veredicto.
- `resultados_equivalencia.csv`: caso por caso, lo esperado frente a lo que mostró el prototipo, más la acción y el motivo.
- `capturas/C01.png … C24.png`: pantalla de cada decisión.

También guarda `datos/casos_equivalencia.csv`, que es la tabla que produjo el script.

## Parte B: inspección de código de las reglas del ciclo

Marca cada fila después de abrir la línea indicada y comprobar que el comportamiento descrito es el que está escrito. La secuencia esperada de cada regla está en `datos/secuencias_esperadas.csv`.

| ✓ | Regla | Prototipo (commit cddd62e) | Script V4 | Secuencias |
|---|---|---|---|---|
| ☐ | Parada por 2 defectos consecutivos | `src/main.js` 4206 y 4227 (`applyHybridDecision`) | `Control.inspeccion()` | S2, S3 |
| ☐ | D01 o decisión crítica detiene de inmediato | `src/main.js` 3141–3164 (nivel crítico) y 4226–4227 (crítico → parada) | `decision_integrada()` | S1, S4, S5 |
| ☐ | Tras reparar: validación con 2 medias conformes | `src/main.js` 4092–4100 y 4209–4222 | `Control.tras_reparacion()` | S6, S7 |
| ☐ | Recurrencia: 6 defectos en 24 medias, solo con ventana completa | `src/main.js` 4269–4285; `src/recurrence.js` 6–20 | `Control.inspeccion()` | S8 (detiene en la 24), S9 (5/24 no detiene) |
| ☐ | Parada inmediata por sensores (rotura de hilo, atasco, disparador del elástico) | `src/main.js` 4483–4514 | `PARADA_SENSORES` | — |
| ☐ | Riesgo RF y falla dominante por máquina | `backend/api.py` 145–189 | `RIESGO_RF` | Reproducido con el `.joblib` |

La regla de decisión (parte A) se prueba dinámicamente. Las reglas de secuencia (parte B) se verifican por inspección porque dependen del ciclo autónomo con temporizadores, que no se puede forzar sin modificar el prototipo.

## Cómo redactarlo en la tesis

> La equivalencia entre el modelo de simulación y el artefacto se verificó en dos niveles. La regla de decisión integrada se probó automáticamente sobre el prototipo V20.4 (commit cddd62e) en 24 combinaciones de evidencia visual, riesgo y criticidad AMEF, y se obtuvo X/24 coincidencias (Anexo …). Las reglas de secuencia (parada por dos defectos consecutivos, validación posterior a la reparación, recurrencia 6/24 y paradas por sensores) se verificaron por inspección del código fuente con referencia a las líneas correspondientes y a nueve secuencias esperadas.

Reemplaza X por el resultado real de tu ejecución. No lo escribas antes de correr la prueba.
