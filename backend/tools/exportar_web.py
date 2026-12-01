"""Genera los recursos de la versión web: modelo ONNX, riesgo precalculado e imágenes de demostración."""
import json
import shutil
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.api import DEMO_IMAGES_PATH, MODEL_PATH, app, model, risk_data  # noqa: E402

PUBLIC = ROOT.parent / "frontend" / "public"
DEMO_MAX_SIDE = 1600
client = TestClient(app)

health = client.get("/health").json()
risk = {}
for machine_id in sorted(risk_data["ID_Máquina"].astype(str).str.upper().unique()):
    risk[machine_id] = client.get(f"/risk/{machine_id}").json()

(PUBLIC / "data" / "riesgo_predicciones.json").write_text(
    json.dumps({"health": health, "risk": risk}, ensure_ascii=False, indent=1),
    encoding="utf-8",
)

onnx_path = Path(YOLO(str(MODEL_PATH)).export(format="onnx", imgsz=640, opset=17, simplify=True))
(PUBLIC / "models").mkdir(exist_ok=True)
shutil.move(str(onnx_path), PUBLIC / "models" / "dicapri_yolov8n.onnx")
(PUBLIC / "models" / "dicapri_yolov8n.json").write_text(
    json.dumps({"imgsz": 640, "names": model.names}, ensure_ascii=False), encoding="utf-8"
)

demo_dir = PUBLIC / "demo"
shutil.rmtree(demo_dir, ignore_errors=True)
demo_dir.mkdir()
queue = []
for index, item in enumerate(client.get("/demo/images").json(), start=1):
    source = DEMO_IMAGES_PATH / item["url"].removeprefix("/demo/image/")
    target = f"{item['class_code']}_{index:02d}.jpg"
    with Image.open(source) as image:
        image = image.convert("RGB")
        image.thumbnail((DEMO_MAX_SIDE, DEMO_MAX_SIDE))
        image.save(demo_dir / target, "JPEG", quality=88)
    queue.append({"filename": item["filename"], "class_code": item["class_code"], "url": f"demo/{target}"})

(PUBLIC / "data" / "demo_images.json").write_text(
    json.dumps(queue, ensure_ascii=False, indent=1), encoding="utf-8"
)
print("Máquinas:", list(risk))
print("Imágenes de demostración:", len(queue))
