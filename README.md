# Prototipo Dicapri — Sistema de inspección textil con IA

**Página web:** https://axel2026ramos-cell.github.io/PROYECTO-DE-PIA-/

Sistema integrado para la inspección de medias Dicapri:

- **Inspección visual (YOLOv8n Dicapri V2):** detecta los defectos D01 (raya vertical), D03 (vacío o falta de tejido), D04 (elástico), D06 (mancha de aceite) y D09 (tejido incorrecto parcial) en una fotografía.
- **Imágenes de demostración:** 30 fotografías (conformes y de cada defecto) que se cargan con un botón y que el modo autónomo recorre una por ciclo.
- **Predicción de riesgo (Random Forest):** estima el riesgo operacional (bajo / medio / alto) de cada máquina para el siguiente mes.
- **Módulo de decisión:** combina la visión, el riesgo histórico y la criticidad AMEF en una acción recomendada.
- **Gemelo digital:** simulación de la línea, KPIs, Pareto de defectos y exportación CSV.
- **Banco experimental 3D:** representación tridimensional referencial de la UNIPLET ANGE 12.2 (Three.js). Las luces, hilos y vibración responden al escenario y a la velocidad simulada.

## Cómo funciona en la nube

Todo el sistema es una página estática publicada en GitHub Pages; no necesita servidor.

- El modelo YOLOv8n se exporta a ONNX (`frontend/public/models/`) y se ejecuta dentro del navegador con ONNX Runtime Web. La foto nunca sale del equipo del usuario.
- Las predicciones del Random Forest se precalculan para las 30 máquinas (`frontend/public/data/riesgo_predicciones.json`), porque dependen solo del último mes del historial.
- Cada `push` ejecuta `.github/workflows/pages.yml`, que compila el frontend y publica la página.

## Estructura del repositorio

```
PROYECTO-DE-PIA-/
├── frontend/                    Página web (Vite) — lo que se publica
│   ├── src/main.js              Interfaz, gemelo digital 2D y modo autónomo
│   ├── src/machine3d.js         Banco experimental 3D (Three.js)
│   ├── src/localApi.js          YOLOv8n + riesgo ejecutados en el navegador
│   └── public/                  Datos JSON, modelo ONNX e imágenes de demo
├── backend/                     Python: entrenamiento, API FastAPI y exportación
│   ├── app/api.py               API V2 (/health, /predict, /risk/{maquina}, /demo/images)
│   ├── tools/                   exportar_web.py, analizar_variables.py,
│   │                            evaluar_modelo.py, v4_escenarios_dicapri.py
│   ├── models/yolov8n_dicapri_v2.pt
│   ├── causal_demo_images/      Imágenes de demostración por clase
│   └── data/ dataset/ scripts/  Random Forest, AMEF, dataset de entrenamiento
├── ml_comparison/               Comparación Random Forest vs. XGBoost (v11)
│   ├── comparar_rf_xgboost.py
│   ├── modelos/                 random_forest y xgboost serializados
│   └── resultados/              métricas y matriz de confusión
├── pruebas_equivalencia/        Playwright: 24 casos de decisión integrada
│   ├── tests/equivalencia.spec.js
│   └── datos/                   casos_equivalencia, secuencias_esperadas
├── salidas_v4/                  Salidas de v4_escenarios_dicapri (Carvalho, anclas)
├── docs/                        Notas de las versiones V9 a V20.4
└── .github/workflows/pages.yml
```

## Ejecutar en local

Requisitos: **Node.js LTS 20 o 22**. Para reentrenar o usar la API Python también **Python 3.11 (64 bits)**.

```powershell
cd frontend
npm install
npm run dev      # http://localhost:5173
```

En Windows también sirve doble clic en `instalar.bat` y luego en `iniciar.bat`.

## Reentrenar y actualizar la página

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts\entrenar.py                # nuevo best.pt
# copiar el best.pt nuevo a models\yolov8n_dicapri_v2.pt
python tools\exportar_web.py              # actualiza ONNX, riesgo e imágenes en frontend/public
```

Luego hacer `commit` y `push`; la página se actualiza sola.

La API Python sigue disponible para pruebas: `uvicorn app.api:app --port 8000` (documentación en `http://127.0.0.1:8000/docs`).

## Prueba de equivalencia (24 casos)

```powershell
cd pruebas_equivalencia
npm install
npx playwright install chromium
npx playwright test
```

La prueba abre el prototipo real, sustituye solo las respuestas de `/api/...`, ejecuta las 24 combinaciones de evidencia visual × riesgo × NPR y compara el estado y la acción que muestra la interfaz con los esperados. Ver `pruebas_equivalencia/LEEME_EQUIVALENCIA.md`.

## Comparación RF vs. XGBoost

```powershell
cd ml_comparison
py -3.11 -m pip install -r requirements.txt
py -3.11 comparar_rf_xgboost.py
```

Resultados en `ml_comparison/resultados/`. El Random Forest quedó seleccionado como modelo operativo (ver `docs/LEEME_COMPARACION_RF_XGBOOST_V11.md`).

## Advertencia

Los modelos son **preliminares** (37 imágenes, datos de riesgo reconstruidos/sintéticos 2025). Sirven para demostrar el flujo técnico, no como evidencia de desempeño industrial. Ver `backend/README.md` y los documentos de `docs/`.
