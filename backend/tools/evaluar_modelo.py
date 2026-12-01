import pandas as pd
import joblib

from sklearn.base import clone
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix
)

# Cargar dataset y modelo original
df = pd.read_csv("data/dataset_riesgo_mensual.csv")
original = joblib.load("random_forest_riesgo.joblib")

# Recuperar exactamente las variables del modelo
features = list(original.feature_names_in_)
target = "riesgo_mes_siguiente"

X = df[features]
y = df[target]
mes = df["Mes"]

# Modelo experimental independiente
modelo = clone(original)

# 1. Entrenamiento: enero-agosto
train = mes <= "2025-08"

# 2. Validación: septiembre
valid = mes == "2025-09"

modelo.fit(X.loc[train], y.loc[train])
pred_valid = modelo.predict(X.loc[valid])

print("\n========== VALIDACION: SEPTIEMBRE ==========")
print("Accuracy:", round(accuracy_score(y.loc[valid], pred_valid), 4))
print(classification_report(
    y.loc[valid], pred_valid,
    labels=["bajo", "medio", "alto"],
    zero_division=0
))
print("Matriz de confusion:")
print(confusion_matrix(
    y.loc[valid], pred_valid,
    labels=["bajo", "medio", "alto"]
))

# 3. Entrenamiento final: enero-septiembre
train_final = mes <= "2025-09"

# 4. Prueba final: octubre-noviembre
test = mes.isin(["2025-10", "2025-11"])

modelo_final = clone(original)
modelo_final.fit(X.loc[train_final], y.loc[train_final])

pred_test = modelo_final.predict(X.loc[test])

print("\n========== PRUEBA FINAL: OCTUBRE-NOVIEMBRE ==========")
print("Accuracy:", round(accuracy_score(y.loc[test], pred_test), 4))
print(classification_report(
    y.loc[test], pred_test,
    labels=["bajo", "medio", "alto"],
    zero_division=0
))
print("Matriz de confusion:")
print(confusion_matrix(
    y.loc[test], pred_test,
    labels=["bajo", "medio", "alto"]
))

print("\nEvaluacion finalizada. El modelo original no fue modificado.")
