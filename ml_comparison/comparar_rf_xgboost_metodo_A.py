"""Comparación Random Forest vs XGBoost con etiquetado de riesgo MÉTODO A.

Método A: riesgo relativo por percentiles calculados EXCLUSIVAMENTE con los datos
de entrenamiento. Los percentiles y los umbrales Q33/Q66 se congelan y se aplican,
sin recalcular, a validación y prueba.

Ubicación esperada (misma carpeta que comparar_rf_xgboost.py):
    <proyecto>/ml_comparison/comparar_rf_xgboost_metodo_A.py
    <proyecto>/ml_comparison/configuracion_comparacion.json
    <proyecto>/backend/data/dataset_riesgo_mensual.csv

No sobrescribe nada de la versión original: escribe en
    ml_comparison/resultados_metodo_A/
    ml_comparison/modelos_metodo_A/

Uso:
    python comparar_rf_xgboost_metodo_A.py                 # ejecución completa
    python comparar_rf_xgboost_metodo_A.py --solo-verificar # solo controles, sin entrenar
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
import time
from dataclasses import dataclass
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

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# --------------------------------------------------------------------------- rutas
ROOT = Path(__file__).resolve().parent
DATASET = ROOT.parent / "backend" / "data" / "dataset_riesgo_mensual.csv"
CONFIG = ROOT / "configuracion_comparacion.json"
ORIGINAL_SCRIPT = ROOT / "comparar_rf_xgboost.py"
RESULTS = ROOT / "resultados_metodo_A"
MODELS = ROOT / "modelos_metodo_A"

# --------------------------------------------------------------------------- constantes
LABELS = ["bajo", "medio", "alto"]
TARGET = "riesgo_metodo_A"
SCORE = "puntaje_metodo_A"
OBJECTIVES = [
    "objetivo_Total_eventos",
    "objetivo_Parada_NP_min",
    "objetivo_%_Defectuosas",
    "objetivo_Escalamientos",
    "objetivo_reincidencias",
    "objetivo_criticidad_amef",
]
# Columnas que nunca pueden ser predictoras.
FORBIDDEN_PREFIXES = ("objetivo_", "rank_")
FORBIDDEN_EXACT = {
    "riesgo_mes_siguiente",
    "puntaje_riesgo_objetivo",
    "Mes_objetivo",
    TARGET,
    SCORE,
}
TRAIN_LAST_MONTH = 9      # entrenamiento: enero-septiembre
VALIDATION_MONTH = 10     # validación: octubre
TEST_MONTH = 11           # prueba final: noviembre (predice diciembre)

# Hiperparámetros ORIGINALES (sin cambios respecto de comparar_rf_xgboost.py).
HP_RF = dict(
    n_estimators=500,
    max_depth=8,
    min_samples_leaf=3,
    class_weight="balanced",
    random_state=42,
    n_jobs=-1,
)
HP_XGB = dict(
    n_estimators=350,
    max_depth=4,
    learning_rate=0.04,
    subsample=0.85,
    colsample_bytree=0.85,
    objective="multi:softprob",
    eval_metric="mlogloss",
    random_state=42,
    n_jobs=-1,
)


# =========================================================================== etiquetado método A
def empirical_percentile(values, reference_sorted: np.ndarray) -> np.ndarray:
    """Percentil = (menores + 0.5 * iguales) / n_referencia, contra una referencia fija."""
    values = np.asarray(values, dtype=float)
    n = len(reference_sorted)
    less = np.searchsorted(reference_sorted, values, side="left")
    less_equal = np.searchsorted(reference_sorted, values, side="right")
    equal = less_equal - less
    return (less + 0.5 * equal) / n


@dataclass(frozen=True)
class RiskReference:
    """Referencia de riesgo calculada solo con filas de entrenamiento. Inmutable."""

    reference: dict           # indicador -> valores de referencia ordenados (np.ndarray)
    q33: float
    q66: float
    n_reference: int
    months: tuple             # meses (mes_num) usados como referencia
    train_scores: np.ndarray  # puntaje de cada registro de entrenamiento, en el orden de `train`

    @classmethod
    def fit(cls, train: pd.DataFrame) -> "RiskReference":
        """Único punto donde se calculan percentiles y umbrales. Recibe SOLO entrenamiento."""
        missing = [c for c in OBJECTIVES + ["mes_num"] if c not in train.columns]
        if missing:
            raise ValueError(f"Faltan columnas necesarias para el etiquetado: {missing}")
        if train[OBJECTIVES].isna().any().any():
            raise ValueError("Hay valores faltantes en los indicadores objetivo del entrenamiento.")
        reference = {c: np.sort(train[c].to_numpy(dtype=float)) for c in OBJECTIVES}
        scores = np.mean(
            [empirical_percentile(train[c].to_numpy(dtype=float), reference[c]) for c in OBJECTIVES],
            axis=0,
        )
        q33, q66 = np.quantile(scores, [1 / 3, 2 / 3])   # interpolación lineal (NumPy por defecto)
        return cls(
            reference=reference,
            q33=float(q33),
            q66=float(q66),
            n_reference=int(len(train)),
            months=tuple(sorted(int(m) for m in train["mes_num"].unique())),
            train_scores=scores,
        )

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        """Puntaje = promedio de los seis percentiles frente a la referencia fija."""
        if frame[OBJECTIVES].isna().any().any():
            raise ValueError("Hay valores faltantes en los indicadores objetivo.")
        return np.mean(
            [
                empirical_percentile(frame[c].to_numpy(dtype=float), self.reference[c])
                for c in OBJECTIVES
            ],
            axis=0,
        )

    def classify(self, frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        scores = self.score(frame)
        labels = np.where(scores <= self.q33, "bajo", np.where(scores <= self.q66, "medio", "alto"))
        return scores, labels

    def fingerprint(self) -> str:
        h = hashlib.sha256()
        for c in OBJECTIVES:
            h.update(self.reference[c].tobytes())
        h.update(np.array([self.q33, self.q66, self.n_reference], dtype=float).tobytes())
        return h.hexdigest()

    def to_dict(self) -> dict:
        train_scores = self.train_scores   # puntajes calculados en fit(), con su correspondencia por registro
        return {
            "metodo": "A - percentiles y umbrales calculados solo con entrenamiento",
            "formula_percentil": "(cantidad menores + 0.5 * cantidad iguales) / cantidad de registros de referencia",
            "puntaje": "promedio de los seis percentiles",
            "umbrales": {"Q33": self.q33, "Q66": self.q66,
                         "metodo_cuantil": "numpy.quantile, interpolación lineal"},
            "regla": {"bajo": "puntaje <= Q33", "medio": "Q33 < puntaje <= Q66", "alto": "puntaje > Q66"},
            "n_registros_referencia": self.n_reference,
            "meses_referencia_mes_num": list(self.months),
            "huella_sha256": self.fingerprint(),
            "puntaje_entrenamiento_resumen": {
                "min": float(train_scores.min()), "max": float(train_scores.max()),
                "media": float(train_scores.mean()),
            },
            "indicadores": {c: {"valores_referencia_ordenados": self.reference[c].tolist()} for c in OBJECTIVES},
        }


def naive_percentile(value: float, reference: np.ndarray) -> float:
    """Implementación independiente (bucles) usada solo para verificar la vectorizada."""
    less = sum(1 for r in reference if r < value)
    equal = sum(1 for r in reference if r == value)
    return (less + 0.5 * equal) / len(reference)


# =========================================================================== controles
def check_config_columns(dataset: pd.DataFrame, features: list[str], categorical: list[str]) -> None:
    """Comprueba que las variables de configuracion_comparacion.json existan en el dataset."""
    available = set(dataset.columns)
    missing_features = [f for f in features if f not in available]
    missing_categorical = [c for c in categorical if c not in available]
    categorical_not_in_features = [c for c in categorical if c not in features]
    problems = []
    if missing_features:
        problems.append(f"Variables predictoras ('features') que no existen en el dataset: {missing_features}")
    if missing_categorical:
        problems.append(f"Variables categóricas ('categorical_features') que no existen en el dataset: {missing_categorical}")
    if categorical_not_in_features:
        problems.append(f"Variables categóricas que no figuran en 'features': {categorical_not_in_features}")
    if problems:
        raise ValueError(
            "La configuración no es compatible con el dataset.\n"
            f"  Dataset: {DATASET}\n  Configuración: {CONFIG}\n  - " + "\n  - ".join(problems)
        )


def assert_no_leakage(features: list[str]) -> None:
    bad = [
        f for f in features
        if f in FORBIDDEN_EXACT or f.startswith(FORBIDDEN_PREFIXES)
    ]
    if bad:
        raise ValueError(f"Variables prohibidas como predictoras (fuga de información): {bad}")


def check_hyperparameters_against_original() -> dict:
    """Compara los hiperparámetros con los del script original (lectura AST, sin ejecutarlo)."""
    if not ORIGINAL_SCRIPT.exists():
        return {"estado": "no verificable: no se encontró comparar_rf_xgboost.py", "coinciden": None}
    tree = ast.parse(ORIGINAL_SCRIPT.read_text(encoding="utf-8"))
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in ("RandomForestClassifier", "XGBClassifier"):
            found[node.func.id] = {k.arg: ast.literal_eval(k.value) for k in node.keywords}
    expected = {"RandomForestClassifier": HP_RF, "XGBClassifier": HP_XGB}
    report = {}
    ok = True
    for name, hp in expected.items():
        same = found.get(name) == hp
        ok = ok and same
        report[name] = {"coincide": same, "original": found.get(name), "metodo_A": hp}
    if not ok:
        raise ValueError(f"Los hiperparámetros difieren del original: {json.dumps(report, ensure_ascii=False)}")
    return {"estado": "verificado contra comparar_rf_xgboost.py", "coinciden": True, "detalle": report}


def verify_labels(ref: RiskReference, partitions: dict[str, pd.DataFrame]) -> dict:
    """Recalcula con código independiente los puntajes y etiquetas de las tres particiones."""
    fingerprint_before = ref.fingerprint()
    report = {}
    for name, frame in partitions.items():
        scores, labels = ref.classify(frame)
        naive_scores = np.array([
            np.mean([naive_percentile(row[c], ref.reference[c]) for c in OBJECTIVES])
            for _, row in frame.iterrows()
        ])
        naive_labels = np.where(naive_scores <= ref.q33, "bajo",
                                np.where(naive_scores <= ref.q66, "medio", "alto"))
        if not np.allclose(scores, naive_scores, atol=1e-12) or not np.array_equal(labels, naive_labels):
            raise AssertionError(f"Etiquetas inconsistentes en {name}")
        report[name] = {"filas": int(len(frame)), "verificado_con_implementacion_independiente": True}
    if ref.fingerprint() != fingerprint_before:
        raise AssertionError("La referencia cambió durante la transformación de validación/prueba.")
    report["referencia_inalterada"] = True
    return report


def label_distribution(labels: np.ndarray) -> dict:
    counts = pd.Series(labels).value_counts()
    return {label: int(counts.get(label, 0)) for label in LABELS}


# =========================================================================== modelos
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
        ("model", RandomForestClassifier(**HP_RF)),
    ])


def make_xgb(numeric: list[str], categorical: list[str]) -> Pipeline:
    try:
        from xgboost import XGBClassifier
    except ImportError as exc:  # pragma: no cover
        raise SystemExit("Falta xgboost. Instálalo con: pip install xgboost") from exc
    return Pipeline([
        ("preprocess", make_preprocessor(numeric, categorical)),
        ("model", XGBClassifier(**HP_XGB)),
    ])


def metric_block(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision_macro": float(precision_score(y_true, y_pred, labels=LABELS, average="macro", zero_division=0)),
        "recall_macro": float(recall_score(y_true, y_pred, labels=LABELS, average="macro", zero_division=0)),
        "f1_macro": float(f1_score(y_true, y_pred, labels=LABELS, average="macro", zero_division=0)),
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


def fit_model(name: str, model: Pipeline, train: pd.DataFrame, y_train: np.ndarray,
              features: list[str], encoder: LabelEncoder) -> float:
    missing = set(LABELS) - set(y_train)
    if missing:
        raise ValueError(f"El entrenamiento no contiene las clases {sorted(missing)}; no se puede entrenar {name}.")
    y = encoder.transform(y_train) if name == "XGBoost" else y_train
    start = time.perf_counter()
    model.fit(train[features], y)
    return time.perf_counter() - start


def build_cv_splits(dataset: pd.DataFrame) -> list[dict]:
    """Pliegues temporales expansivos (mayo..septiembre) con referencia propia por pliegue."""
    splits = []
    for validation_month in range(5, 10):
        train = dataset[dataset["mes_num"] < validation_month]
        validation = dataset[dataset["mes_num"] == validation_month]
        if train.empty or validation.empty:
            continue
        ref = RiskReference.fit(train)                 # solo entrenamiento del pliegue
        assert ref.n_reference == len(train) and max(ref.months) < validation_month
        _, y_train = ref.classify(train)
        _, y_validation = ref.classify(validation)     # referencia fija, sin recalcular
        splits.append({
            "mes_validacion": int(validation_month),
            "train": train, "validation": validation,
            "y_train": y_train, "y_validation": y_validation,
            "Q33": ref.q33, "Q66": ref.q66,
            "distribucion_train": label_distribution(y_train),
            "distribucion_validacion": label_distribution(y_validation),
        })
    return splits


def temporal_cross_validation(name, factory, splits, features, numeric, categorical, encoder) -> dict:
    folds = []
    for s in splits:
        model = factory(numeric, categorical)
        elapsed = fit_model(name, model, s["train"], s["y_train"], features, encoder)
        prediction = predict_labels(name, model, s["validation"], features, encoder)
        metrics = metric_block(s["y_validation"], prediction)
        folds.append({
            "mes_validacion": s["mes_validacion"],
            "filas_train": int(len(s["train"])),
            "filas_validacion": int(len(s["validation"])),
            "Q33": s["Q33"], "Q66": s["Q66"],
            "distribucion_train": s["distribucion_train"],
            "distribucion_validacion": s["distribucion_validacion"],
            "tiempo_entrenamiento_s": float(elapsed),
            **{k: metrics[k] for k in ("accuracy", "precision_macro", "recall_macro", "f1_macro")},
        })
    return {
        "folds": folds,
        "accuracy_promedio": float(np.mean([f["accuracy"] for f in folds])),
        "f1_macro_promedio": float(np.mean([f["f1_macro"] for f in folds])),
        "f1_macro_desviacion": float(np.std([f["f1_macro"] for f in folds])),
    }


def feature_importance(model: Pipeline, limit: int = 15) -> list[dict]:
    names = model.named_steps["preprocess"].get_feature_names_out()
    importance = model.named_steps["model"].feature_importances_
    ranked = sorted(zip(names, importance), key=lambda item: item[1], reverse=True)
    return [{"variable_transformada": str(n), "importancia": float(v)} for n, v in ranked[:limit]]


# =========================================================================== principal
def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--solo-verificar", action="store_true",
                        help="Ejecuta los controles (etiquetas, fuga, hiperparámetros) sin entrenar.")
    args = parser.parse_args()

    dataset = pd.read_csv(DATASET, encoding="utf-8-sig")
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    features = list(config["features"])
    categorical = list(config["categorical_features"])
    numeric = [f for f in features if f not in categorical]

    # ---- controles previos
    check_config_columns(dataset, features, categorical)
    assert_no_leakage(features)
    hp_check = check_hyperparameters_against_original()

    train = dataset[dataset["mes_num"] <= TRAIN_LAST_MONTH].copy()
    validation = dataset[dataset["mes_num"] == VALIDATION_MONTH].copy()
    test = dataset[dataset["mes_num"] == TEST_MONTH].copy()
    if train.empty or validation.empty or test.empty:
        raise ValueError("Alguna partición temporal está vacía.")

    # ---- etiquetado: referencia SOLO con entrenamiento, luego congelada
    ref = RiskReference.fit(train)
    assert ref.months == tuple(range(1, TRAIN_LAST_MONTH + 1)) and ref.n_reference == len(train)
    _, y_train = ref.classify(train)
    _, y_validation = ref.classify(validation)
    _, y_test = ref.classify(test)
    label_check = verify_labels(ref, {"entrenamiento": train, "validacion": validation, "prueba": test})
    distributions = {
        "entrenamiento": label_distribution(y_train),
        "validacion": label_distribution(y_validation),
        "prueba": label_distribution(y_test),
    }
    empty = {p: [c for c, n in d.items() if n == 0] for p, d in distributions.items()}
    empty = {p: c for p, c in empty.items() if c}

    original_agreement = None
    if "riesgo_mes_siguiente" in dataset.columns:   # solo diagnóstico, nunca se usa para entrenar
        original_agreement = {
            "entrenamiento": float((train["riesgo_mes_siguiente"].to_numpy() == y_train).mean()),
            "validacion": float((validation["riesgo_mes_siguiente"].to_numpy() == y_validation).mean()),
            "prueba": float((test["riesgo_mes_siguiente"].to_numpy() == y_test).mean()),
        }

    verification = {
        "variables_predictoras": len(features),
        "sin_variables_prohibidas": True,
        "hiperparametros": hp_check,
        "etiquetas": label_check,
        "referencia_huella_sha256": ref.fingerprint(),
        "referencia_n_registros": ref.n_reference,
        "referencia_meses": list(ref.months),
        "distribucion_etiquetas": distributions,
        "particiones_sin_clase": empty,
        "concordancia_con_etiqueta_original_solo_diagnostico": original_agreement,
    }
    print(json.dumps({"verificacion": verification}, ensure_ascii=False, indent=2))
    if args.solo_verificar:
        return

    RESULTS.mkdir(exist_ok=True)
    MODELS.mkdir(exist_ok=True)
    encoder = LabelEncoder().fit(LABELS)
    cv_splits = build_cv_splits(dataset)

    results = {
        "alcance": "Comparación preliminar con base reconstruida/sintética 2025 - Método A",
        "advertencia": "No constituye evidencia de desempeño industrial real.",
        "metodo_etiquetado": ref.to_dict() | {"indicadores": "ver referencia_riesgo_metodo_A.json"},
        "particion": {
            "entrenamiento": "enero-septiembre (mes_num 1-9)",
            "validacion": "octubre (mes_num 10)",
            "prueba_final": "noviembre para predecir diciembre (mes_num 11)",
            "filas_train": int(len(train)),
            "filas_validacion": int(len(validation)),
            "filas_test": int(len(test)),
        },
        "verificaciones": verification,
        "modelos": {},
    }

    # ---- FASE 1: entrenamiento, validación (octubre) y CV temporal. Noviembre NO se toca.
    factories = {"Random Forest": make_rf, "XGBoost": make_xgb}
    trained = {}
    for name, factory in factories.items():
        model = factory(numeric, categorical)
        elapsed = fit_model(name, model, train, y_train, features, encoder)
        validation_pred = predict_labels(name, model, validation, features, encoder)
        results["modelos"][name] = {
            "tiempo_entrenamiento_s": float(elapsed),
            "validacion": metric_block(y_validation, validation_pred),
            "validacion_cruzada_temporal": temporal_cross_validation(
                name, factory, cv_splits, features, numeric, categorical, encoder
            ),
            "importancia_variables": feature_importance(model),
        }
        trained[name] = model

    # ---- FASE 2: selección con octubre y CV; se congela antes de ver noviembre.
    def selection_key(name: str):
        m = results["modelos"][name]
        return (
            round(m["validacion"]["f1_macro"], 10),
            round(m["validacion"]["accuracy"], 10),
            round(m["validacion_cruzada_temporal"]["f1_macro_promedio"], 10),
        )

    ranking = sorted(results["modelos"], key=selection_key, reverse=True)
    selected = ranking[0]
    results["modelo_seleccionado"] = selected
    results["criterio_seleccion"] = (
        "Mayor F1 macro de octubre; desempate por accuracy de octubre y luego por F1 macro "
        "promedio de la validación cruzada temporal. Noviembre no interviene."
    )
    results["seleccion_congelada_antes_de_prueba"] = {
        "ranking": ranking,
        "valores_usados": {n: dict(zip(("f1_macro_octubre", "accuracy_octubre", "f1_macro_cv_promedio"),
                                       selection_key(n))) for n in ranking},
    }

    # ---- FASE 3: evaluación final con noviembre (solo reporte; no cambia la selección).
    for name, model in trained.items():
        test_pred = predict_labels(name, model, test, features, encoder)
        results["modelos"][name]["prueba_final"] = metric_block(y_test, test_pred)
    assert results["modelo_seleccionado"] == selected

    # ---- salidas
    reference_json = ref.to_dict()
    joblib.dump(trained["Random Forest"], MODELS / "random_forest_metodo_A.joblib")
    joblib.dump(trained["XGBoost"], MODELS / "xgboost_metodo_A.joblib")
    joblib.dump(encoder, MODELS / "label_encoder_metodo_A.joblib")
    for folder in (RESULTS, MODELS):
        (folder / "referencia_riesgo_metodo_A.json").write_text(
            json.dumps(reference_json, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    (RESULTS / "comparacion_modelos_metodo_A.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    rows = []
    for name, r in results["modelos"].items():
        rows.append({
            "Modelo": name,
            "Accuracy_validacion_octubre": r["validacion"]["accuracy"],
            "F1_macro_validacion_octubre": r["validacion"]["f1_macro"],
            "F1_temporal_promedio": r["validacion_cruzada_temporal"]["f1_macro_promedio"],
            "F1_temporal_desviacion": r["validacion_cruzada_temporal"]["f1_macro_desviacion"],
            "Accuracy_prueba_noviembre": r["prueba_final"]["accuracy"],
            "Precision_macro_prueba": r["prueba_final"]["precision_macro"],
            "Recall_macro_prueba": r["prueba_final"]["recall_macro"],
            "F1_macro_prueba": r["prueba_final"]["f1_macro"],
            "Tiempo_entrenamiento_s": r["tiempo_entrenamiento_s"],
            "Seleccionado_con_octubre": name == selected,
        })
    pd.DataFrame(rows).to_csv(RESULTS / "resumen_comparacion_metodo_A.csv", index=False, encoding="utf-8-sig")

    labelled = []
    for part, frame, scores_labels in (("entrenamiento", train, ref.classify(train)),
                                       ("validacion", validation, ref.classify(validation)),
                                       ("prueba", test, ref.classify(test))):
        out = frame[["ID_Máquina", "Mes", "mes_num"]].copy()
        out["particion"] = part
        out[SCORE], out[TARGET] = scores_labels
        if "riesgo_mes_siguiente" in frame.columns:
            out["riesgo_mes_siguiente_original_diagnostico"] = frame["riesgo_mes_siguiente"].to_numpy()
        labelled.append(out)
    pd.concat(labelled).to_csv(RESULTS / "etiquetas_metodo_A.csv", index=False, encoding="utf-8-sig")

    print(json.dumps({
        "modelo_seleccionado": selected,
        "resumen": rows,
        "resultados": str(RESULTS),
        "modelos": str(MODELS),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
