from __future__ import annotations

import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, OneHotEncoder
from xgboost import XGBClassifier


ROOT = Path(__file__).resolve().parent
DATASET = ROOT.parent / "backend" / "data" / "dataset_riesgo_mensual.csv"
CONFIG = ROOT / "configuracion_comparacion.json"
RESULTS = ROOT / "resultados"
MODELS = ROOT / "modelos"
RESULTS.mkdir(exist_ok=True)
MODELS.mkdir(exist_ok=True)

LABELS = ["bajo", "medio", "alto"]


def make_preprocessor(numeric: list[str], categorical: list[str]) -> ColumnTransformer:
    return ColumnTransformer([
        ("num", Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
        ]), numeric),
        ("cat", Pipeline([
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore")),
        ]), categorical),
    ])


def make_rf(numeric: list[str], categorical: list[str]) -> Pipeline:
    return Pipeline([
        ("preprocess", make_preprocessor(numeric, categorical)),
        ("model", RandomForestClassifier(
            n_estimators=500,
            max_depth=8,
            min_samples_leaf=3,
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        )),
    ])


def make_xgb(numeric: list[str], categorical: list[str]) -> Pipeline:
    return Pipeline([
        ("preprocess", make_preprocessor(numeric, categorical)),
        ("model", XGBClassifier(
            n_estimators=350,
            max_depth=4,
            learning_rate=0.04,
            subsample=0.85,
            colsample_bytree=0.85,
            objective="multi:softprob",
            eval_metric="mlogloss",
            random_state=42,
            n_jobs=-1,
        )),
    ])


def metric_block(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision_macro": float(precision_score(y_true, y_pred, average="macro", zero_division=0)),
        "recall_macro": float(recall_score(y_true, y_pred, average="macro", zero_division=0)),
        "f1_macro": float(f1_score(y_true, y_pred, average="macro", zero_division=0)),
        "matriz_confusion": confusion_matrix(y_true, y_pred, labels=LABELS).tolist(),
        "reporte_clases": classification_report(
            y_true, y_pred, labels=LABELS, output_dict=True, zero_division=0
        ),
    }


def predict_labels(name: str, model: Pipeline, frame: pd.DataFrame, features: list[str], encoder: LabelEncoder) -> np.ndarray:
    prediction = model.predict(frame[features])
    if name == "XGBoost":
        return encoder.inverse_transform(prediction.astype(int))
    return prediction.astype(str)


def fit_model(name: str, model: Pipeline, train: pd.DataFrame, features: list[str], encoder: LabelEncoder) -> float:
    y_train = train["riesgo_mes_siguiente"].astype(str)
    if name == "XGBoost":
        y_train = encoder.transform(y_train)
    start = time.perf_counter()
    model.fit(train[features], y_train)
    return time.perf_counter() - start


def temporal_cross_validation(
    name: str,
    factory,
    dataset: pd.DataFrame,
    features: list[str],
    numeric: list[str],
    categorical: list[str],
    encoder: LabelEncoder,
) -> dict:
    folds = []
    # Validaciones expansivas: enero-abril -> mayo, ... enero-agosto -> septiembre.
    for validation_month in range(5, 10):
        train = dataset[dataset["mes_num"] < validation_month]
        validation = dataset[dataset["mes_num"] == validation_month]
        if train.empty or validation.empty:
            continue
        model = factory(numeric, categorical)
        elapsed = fit_model(name, model, train, features, encoder)
        prediction = predict_labels(name, model, validation, features, encoder)
        metrics = metric_block(validation["riesgo_mes_siguiente"].astype(str).to_numpy(), prediction)
        folds.append({
            "mes_validacion": int(validation_month),
            "filas_train": int(len(train)),
            "filas_validacion": int(len(validation)),
            "tiempo_entrenamiento_s": float(elapsed),
            **{key: metrics[key] for key in ("accuracy", "precision_macro", "recall_macro", "f1_macro")},
        })

    return {
        "folds": folds,
        "accuracy_promedio": float(np.mean([item["accuracy"] for item in folds])),
        "f1_macro_promedio": float(np.mean([item["f1_macro"] for item in folds])),
        "f1_macro_desviacion": float(np.std([item["f1_macro"] for item in folds])),
    }


def feature_importance(model: Pipeline, limit: int = 15) -> list[dict]:
    transformed_names = model.named_steps["preprocess"].get_feature_names_out()
    importance = model.named_steps["model"].feature_importances_
    ranked = sorted(zip(transformed_names, importance), key=lambda item: item[1], reverse=True)
    return [
        {"variable_transformada": str(name), "importancia": float(value)}
        for name, value in ranked[:limit]
    ]


def main() -> None:
    dataset = pd.read_csv(DATASET, encoding="utf-8-sig")
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    features = config["features"]
    categorical = config["categorical_features"]
    numeric = [feature for feature in features if feature not in categorical]

    encoder = LabelEncoder().fit(LABELS)
    train = dataset[dataset["mes_num"] <= 9].copy()
    validation = dataset[dataset["mes_num"] == 10].copy()
    test = dataset[dataset["mes_num"] == 11].copy()

    factories = {"Random Forest": make_rf, "XGBoost": make_xgb}
    results = {
        "alcance": "Comparación preliminar con base reconstruida/sintética 2025",
        "advertencia": "No constituye evidencia de desempeño industrial real.",
        "particion": {
            "entrenamiento": "enero-septiembre",
            "validacion": "octubre",
            "prueba_final": "noviembre para predecir diciembre",
            "filas_train": int(len(train)),
            "filas_validacion": int(len(validation)),
            "filas_test": int(len(test)),
        },
        "modelos": {},
    }

    trained = {}
    for name, factory in factories.items():
        model = factory(numeric, categorical)
        elapsed = fit_model(name, model, train, features, encoder)
        validation_pred = predict_labels(name, model, validation, features, encoder)
        test_pred = predict_labels(name, model, test, features, encoder)
        results["modelos"][name] = {
            "tiempo_entrenamiento_s": float(elapsed),
            "validacion": metric_block(validation["riesgo_mes_siguiente"].astype(str).to_numpy(), validation_pred),
            "prueba_final": metric_block(test["riesgo_mes_siguiente"].astype(str).to_numpy(), test_pred),
            "validacion_cruzada_temporal": temporal_cross_validation(
                name, factory, dataset, features, numeric, categorical, encoder
            ),
            "importancia_variables": feature_importance(model),
        }
        trained[name] = model

    ranking = sorted(
        results["modelos"],
        key=lambda name: (
            results["modelos"][name]["prueba_final"]["f1_macro"],
            results["modelos"][name]["prueba_final"]["accuracy"],
            results["modelos"][name]["validacion_cruzada_temporal"]["f1_macro_promedio"],
        ),
        reverse=True,
    )
    selected = ranking[0]
    results["modelo_seleccionado"] = selected
    results["criterio_seleccion"] = (
        "Mayor F1 macro en prueba final; desempate por accuracy y F1 promedio temporal."
    )

    joblib.dump(trained["Random Forest"], MODELS / "random_forest_comparacion.joblib")
    joblib.dump(trained["XGBoost"], MODELS / "xgboost_comparacion.joblib")
    joblib.dump(encoder, MODELS / "xgboost_label_encoder.joblib")
    (RESULTS / "comparacion_modelos.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    summary_rows = []
    for name, model_result in results["modelos"].items():
        summary_rows.append({
            "Modelo": name,
            "Accuracy_validacion": model_result["validacion"]["accuracy"],
            "F1_macro_validacion": model_result["validacion"]["f1_macro"],
            "Accuracy_prueba": model_result["prueba_final"]["accuracy"],
            "Precision_macro_prueba": model_result["prueba_final"]["precision_macro"],
            "Recall_macro_prueba": model_result["prueba_final"]["recall_macro"],
            "F1_macro_prueba": model_result["prueba_final"]["f1_macro"],
            "F1_temporal_promedio": model_result["validacion_cruzada_temporal"]["f1_macro_promedio"],
            "Tiempo_entrenamiento_s": model_result["tiempo_entrenamiento_s"],
            "Seleccionado": name == selected,
        })
    pd.DataFrame(summary_rows).to_csv(
        RESULTS / "resumen_comparacion.csv", index=False, encoding="utf-8-sig"
    )
    print(json.dumps({
        "modelo_seleccionado": selected,
        "resumen": summary_rows,
        "resultados": str(RESULTS),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
