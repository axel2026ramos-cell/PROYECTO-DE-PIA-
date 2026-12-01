import joblib

modelo = joblib.load("random_forest_riesgo.joblib")

preprocess = modelo.named_steps["preprocess"]
clasificador = modelo.named_steps["model"]

print("\n========== VARIABLES NUMERICAS ==========")
for nombre, pipeline, columnas in preprocess.transformers_:
    if nombre == "num":
        print(columnas)

print("\n========== VARIABLES CATEGORICAS ==========")
for nombre, pipeline, columnas in preprocess.transformers_:
    if nombre == "cat":
        print(columnas)

print("\n========== IMPORTANCIA DE VARIABLES ==========")

importancias = clasificador.feature_importances_
nombres = preprocess.get_feature_names_out()

orden = importancias.argsort()[::-1]

for i in orden[:20]:
    print(f"{nombres[i]}: {importancias[i]:.5f}")

