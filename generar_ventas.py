import numpy as np
import pandas as pd

rng = np.random.default_rng(42)
dias = pd.date_range("2025-01-01", "2026-09-30", freq="D")
productos = {
    "Refresco 600ml": (20, 35), "Coca 2L": (42, 18), "Tortillas kg": (24, 25),
    "Leche 1L": (29, 15), "Pan blanco": (52, 6), "Huevo 18pz": (65, 5),
    "Sabritas 45g": (19, 22), "Galletas": (17, 14), "Cerveza 355ml": (22, 30),
    "Agua 1.5L": (16, 20), "Jabon polvo 1kg": (45, 3), "Papel higienico 4pz": (38, 4),
}
semana = np.array([0.85, 0.80, 0.85, 0.90, 1.10, 1.35, 1.20])

filas = []
for dia in dias:
    t = (dia - dias[0]).days
    tendencia = 1 + 0.0004 * t
    quincena = 1.25 if dia.day in (15, 16, 30, 31, 1) else 1.0
    calor = 1.30 if dia.month in (4, 5, 6) else 1.0
    fiestas = 1.40 if (dia.month == 12 and dia.day >= 15) else 1.0

    for prod, (precio, base) in productos.items():
        efecto_calor = calor if prod in ("Refresco 600ml", "Cerveza 355ml", "Agua 1.5L") else 1.0
        lam = base * tendencia * semana[dia.weekday()] * quincena * efecto_calor * fiestas
        unidades = rng.poisson(lam)
        filas.append([dia.date(), prod, unidades, precio, unidades * precio])

df = pd.DataFrame(filas, columns=["fecha", "producto", "unidades", "precio_unitario", "total"])

# Errores sembrados a propósito
n = len(df)
df.loc[rng.choice(n, 40, replace=False), "unidades"] = np.nan
df.loc[rng.choice(n, 15, replace=False), "unidades"] *= -1
df.loc[rng.choice(n, 10, replace=False), "unidades"] = 999
idx = rng.choice(n, 25, replace=False)
df.loc[idx, "producto"] = df.loc[idx, "producto"].str.lower()
df = pd.concat([df, df.sample(30, random_state=1)])
df = df.sample(frac=1, random_state=2).reset_index(drop=True)

# Guardar el conjunto completo local
df.to_csv("ventas_tiendita.csv", index=False)

# Guardar una muestra de menos de 100 filas para el repositorio
df.head(50).to_csv("data/sample/ventas_sample.csv", index=False)
print(f"Generados {len(df):,} registros.")