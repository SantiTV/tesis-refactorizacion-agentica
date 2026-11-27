"""
Métricas de apoyo para la parte C del análisis (solo lectura).

Lee reporte-resultados-cat1-4.csv (filas valida = si) y calcula, por celda:
  - aprobadas / n y intervalo de Wilson al 95 %
  - hashes distintos entre aprobadas
  - distribución de failure_stage
  - mediana y rango de duración, latencia y tokens de salida
  - motivos de rechazo del gate (evaluation_category, Δcov)
También verifica que los ficheros no-op (rejected\\src) coinciden con el fixture
ignorando finales de línea CRLF y salto final.
"""

import csv
import difflib
import math
import pathlib
import statistics
import sys
from collections import Counter, defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from cat1_4_analisis_cualitativo import CSV, EXP, FIX, FIXTURE_DE_TAREA  # noqa: E402


def wilson(k, n, z=1.959964):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    den = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / den
    margen = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, centro - margen), min(1.0, centro + margen))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def resumen(v):
    v = [x for x in v if x is not None]
    if not v:
        return "-"
    return f"mediana {statistics.median(v):.1f} (rango {min(v):.1f}-{max(v):.1f}, n={len(v)})"


def main():
    with CSV.open(encoding="utf-8-sig", newline="") as f:
        filas = [r for r in csv.DictReader(f) if r["valida"] == "si"]

    celdas = defaultdict(list)
    for r in filas:
        celdas[(r["categoria"], r["modelo"])].append(r)

    print("== Aprobación por celda (lote válido), Wilson 95 %")
    for k in sorted(celdas):
        rs = celdas[k]
        n = len(rs)
        ap = sum(r["status"] == "approved" for r in rs)
        lo, hi = wilson(ap, n)
        hs = {r["hash_normalizado"] for r in rs if r["status"] == "approved"}
        print(f"  cat{k[0]} {k[1]:9s} n={n} aprobadas={ap} IC95=[{lo:.2f}, {hi:.2f}] "
              f"hashes_distintos_aprobados={len(hs)}")

    print("\n== Estado y etapa de fallo por celda")
    for k in sorted(celdas):
        c = Counter((r["status"], r["failure_stage"]) for r in celdas[k])
        print(f"  cat{k[0]} {k[1]:9s} {dict(c)}")

    print("\n== Tiempos y tokens por celda (mediana, rango)")
    for k in sorted(celdas):
        rs = celdas[k]
        print(f"  cat{k[0]} {k[1]}:")
        print("     duracion_s:", resumen([num(r["duracion_s"]) for r in rs]))
        print("     editor_latency_s:", resumen([num(r["editor_latency_s"]) for r in rs]))
        print("     tokens_out:", resumen([num(r["tokens_out"]) for r in rs]))
        print("     reasoning_tokens:", resumen([num(r["reasoning_tokens"]) for r in rs]))

    print("\n== Gate: motivo de rechazo por categoría y modelo (cat 3 en detalle)")
    for r in sorted(filas, key=lambda x: (x["categoria"], x["modelo"], x["carpeta"])):
        if r["categoria"] == "3" and r["status"] != "approved":
            print(f"  {r['carpeta']} eval={r['evaluation_category']} "
                  f"d_cov={r['d_cov']} motivo={r['motivo'][:80]}")
    for r in sorted(filas, key=lambda x: (x["categoria"], x["modelo"], x["carpeta"])):
        if r["categoria"] == "3" and r["status"] == "approved":
            print(f"  {r['carpeta']} APROBADA d_cov={r['d_cov']}")

    print("\n== Fallos por etapa en el lote válido (distribución global)")
    print(" ", Counter(r["failure_stage"] for r in filas if r["status"] != "approved"))

    print("\n== No-op: rejected\\src frente al fixture (líneas, sin CRLF ni salto final)")
    for run, tarea in [("inheritance-shapes-glm45air-v3-r5", "inheritance-shapes"),
                       ("godclass-report-glm45air-v3-r1", "godclass-report")]:
        fx = FIX / FIXTURE_DE_TAREA[tarea] / "src"
        rej = EXP / run / "rejected" / "src"
        for p in sorted(rej.rglob("*.java")):
            rel = p.relative_to(rej).as_posix()
            a = (fx / rel).read_text(encoding="utf-8").splitlines()
            b = p.read_text(encoding="utf-8").splitlines()
            d = [l for l in difflib.unified_diff(a, b, lineterm="", n=0)
                 if l[:1] in "+-" and l[:3] not in ("+++", "---")]
            print(f"  {run} {rel}: lineas_distintas={len(d)}")
            for l in d[:6]:
                print("     ", repr(l))


if __name__ == "__main__":
    main()
