"""Convierte el *_stats.csv de Locust en la tabla del reporte E3 (p95, errores, peticiones por segundo)."""
import sys

import pandas as pd

ruta = sys.argv[1] if len(sys.argv) > 1 else "docs/evidencias/e3/carga_stats.csv"
df = pd.read_csv(ruta)
tabla = pd.DataFrame({
    "Endpoint": df["Name"],
    "Peticiones": df["Request Count"],
    "Errores": df["Failure Count"],
    "% error": (df["Failure Count"] / df["Request Count"].clip(lower=1) * 100).round(2),
    "Mediana (ms)": df["50%"],
    "p95 (ms)": df["95%"],
    "p99 (ms)": df["99%"],
    "Peticiones/s": df["Requests/s"].round(1),
})
try:
    print(tabla.to_markdown(index=False))  # requiere el paquete tabulate
except ImportError:
    print(tabla.to_string(index=False))
total = df[df["Name"] == "Aggregated"].iloc[0]
print(f"\nTOTAL: {int(total['Request Count']):,} peticiones · p95 = {total['95%']} ms · "
      f"errores = {int(total['Failure Count'])} ({total['Failure Count'] / total['Request Count']:.2%})")
