"""
Conteo de soluciones aprobadas y patrones de rechazo para cat 1-4, y diffs contra el fixture.

Solo lectura. No ejecuta modelos, Maven, SonarQube ni tests.
Salida:
  - resumen por consola
  - scripts\\cat1_4_diffs_por_hash.txt: diff de un representante por cada hash distinto
"""

import csv
import difflib
import json
import pathlib
import sys
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from hash_unificado import hash_codigo, mapa_codigo  # noqa: E402

TESIS = pathlib.Path(r"c:\Users\Usuario\Documents\Tesis")
EXP = TESIS / "java_agent" / "workspace" / "experiments"
FIX = TESIS / "java_agent" / "workspace" / "fixtures"
CSV = TESIS / "reporte-resultados-cat1-4.csv"
SALIDA = pathlib.Path(__file__).parent / "cat1_4_diffs_por_hash.txt"

FIXTURE_DE_TAREA = {
    "inheritance-shapes": "inheritance-shapes-multifile",
    "dijkstra-multifile": "eugenp-dijkstra-multifile",
    "godclass-report": "godclass-report-multifile",
    "crossmodule-api": "crossmodule-api-multifile",
}


def lineas(ruta):
    return [l.rstrip() for l in ruta.read_text(encoding="utf-8", errors="replace").splitlines()]


def diff_contra_fixture(mapa, fixture_src):
    """Devuelve {rel: (estado, lineas_diff)} solo para ficheros que cambian."""
    salida = {}
    for rel, ruta in sorted(mapa.items()):
        ref = fixture_src / rel
        if not ref.exists():
            salida[rel] = ("NUEVO", [])
            continue
        a = lineas(ref)
        b = lineas(ruta)
        if a == b:
            continue
        d = list(difflib.unified_diff(a, b, "fixture/" + rel, "corrida/" + rel, n=1, lineterm=""))
        mas = sum(1 for l in d if l.startswith("+") and not l.startswith("+++"))
        menos = sum(1 for l in d if l.startswith("-") and not l.startswith("---"))
        salida[rel] = (f"+{mas}/-{menos}", d)
    # ficheros del fixture que ya no existen en la corrida
    if fixture_src.exists():
        for ref in fixture_src.rglob("*.java"):
            rel = ref.relative_to(fixture_src).as_posix()
            if rel not in mapa:
                salida[rel] = ("ELIMINADO", [])
    return salida


def main():
    filas = []
    with CSV.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["valida"] == "si":
                filas.append(r)
    print(f"Corridas válidas leídas del CSV: {len(filas)}")

    tareas = sorted({r["tarea"] for r in filas})
    print("Tareas en el CSV:", tareas)
    for t in tareas:
        if t not in FIXTURE_DE_TAREA:
            raise SystemExit(f"Tarea sin fixture conocido: {t}")

    por_celda = defaultdict(set)     # (cat, modelo) -> hashes aprobados
    aprobados_globales = set()
    rechazados_con_codigo = defaultdict(list)  # hash -> lista de corridas
    filas_hash_no_coincide = []
    detalle = {}                      # carpeta -> dict
    cuenta_status = defaultdict(int)

    for r in filas:
        carpeta = EXP / r["carpeta"]
        estado = r["status"]
        cuenta_status[(r["categoria"], r["modelo"], estado)] += 1
        h = hash_codigo(carpeta, estado)
        if h != (r["hash_normalizado"] or None):
            filas_hash_no_coincide.append((r["carpeta"], h, r["hash_normalizado"]))
        if estado == "approved":
            por_celda[(r["categoria"], r["modelo"])].add(h)
            aprobados_globales.add(h)
        elif estado == "rejected" and h is not None:
            rechazados_con_codigo[h].append(r["carpeta"])
        detalle[r["carpeta"]] = {"row": r, "hash": h, "mapa": mapa_codigo(carpeta, estado)}

    print("\nHashes del script vs columna hash_normalizado del CSV: diferencias =", len(filas_hash_no_coincide))
    for x in filas_hash_no_coincide[:10]:
        print("  ", x)

    print("\nAprobadas únicas por celda (cat, modelo):")
    total_celda = 0
    for k in sorted(por_celda):
        n = len(por_celda[k])
        total_celda += n
        print(f"  cat{k[0]} {k[1]}: {n}  {sorted(h[:12] for h in por_celda[k])}")
    print("  Suma por celda:", total_celda)

    por_cat = defaultdict(set)
    for (cat, _m), hs in por_celda.items():
        por_cat[cat] |= hs
    print("Aprobadas únicas por categoría (hash compartido cuenta una vez):",
          {c: len(v) for c, v in sorted(por_cat.items())})
    print("Aprobadas únicas globales:", len(aprobados_globales))

    print("\nHashes compartidos entre celdas:")
    cont = defaultdict(list)
    for k, hs in por_celda.items():
        for h in hs:
            cont[h].append(f"cat{k[0]}-{k[1]}")
    for h, c in cont.items():
        if len(c) > 1:
            print("  ", h[:12], c)

    print("\nRechazadas con código, hashes únicos:", len(rechazados_con_codigo))
    for h, lst in sorted(rechazados_con_codigo.items(), key=lambda x: x[1][0]):
        print("  ", h[:12], lst)

    print("\nEstados por celda (valida=si):")
    for k in sorted(cuenta_status):
        print("  ", k, cuenta_status[k])

    # Hash del fixture (referencia): si una rechazada coincide, no cambió código
    fixture_hashes = {}
    for tarea, fx in FIXTURE_DE_TAREA.items():
        fixture_hashes[fx] = hash_codigo(FIX / fx, "approved")
    print("\nHash de cada fixture (referencia):")
    for fx, h in fixture_hashes.items():
        print("  ", fx, h[:12] if h else None)

    # Diffs: un representante por hash distinto (aprobados y rechazados con código)
    representantes = {}
    for carpeta, d in detalle.items():
        h = d["hash"]
        if h is None:
            continue
        if d["row"]["status"] not in ("approved", "rejected"):
            continue
        representantes.setdefault(h, carpeta)

    with SALIDA.open("w", encoding="utf-8") as out:
        for h, carpeta in sorted(representantes.items(), key=lambda x: (detalle[x[1]]["row"]["categoria"], x[0])):
            d = detalle[carpeta]
            r = d["row"]
            fx_name = FIXTURE_DE_TAREA[r["tarea"]]
            fx_src = FIX / fx_name / "src"
            dif = diff_contra_fixture(d["mapa"], fx_src)
            if h in por_celda.get((r["categoria"], r["modelo"]), set()) or r["status"] == "approved":
                tipo = "APROBADA"
            else:
                tipo = "RECHAZADA"
            corridas_h = [x["row"]["carpeta"] for x in detalle.values() if x["hash"] == h and x["row"]["valida"] == "si"]
            out.write("=" * 100 + "\n")
            out.write(f"{tipo} hash={h[:12]} representante={carpeta} fixture={fx_name}\n")
            out.write(f"corridas valid con este hash: {', '.join(sorted(corridas_h))}\n")
            out.write(f"status={r['status']} evaluation_category={r['evaluation_category']} "
                      f"failure_stage={r['failure_stage']} compile={r['compile_success']} tests={r['tests_success']}\n")
            out.write(f"ficheros que difieren del fixture: {len(dif)}\n")
            for rel, (est, dl) in dif.items():
                out.write(f"--- {rel}: {est}\n")
                for l in dl:
                    out.write(l + "\n")
            out.write("\n")
    print(f"\nDiffs escritos en {SALIDA} ({len(representantes)} hashes)")

    # Metadatos de verificación de los rechazados (para la tabla de rechazos)
    print("\nRechazados con código: verificación (metrics.json)")
    for h in sorted(rechazados_con_codigo, key=lambda x: rechazados_con_codigo[x][0]):
        for carpeta in rechazados_con_codigo[h]:
            m = json.loads((EXP / carpeta / "metrics.json").read_text(encoding="utf-8"))
            vr = m.get("verification_reasons")
            print(f"  {h[:12]} {carpeta}: status={m.get('status')} cat={m.get('evaluation_category')} "
                  f"stage={m.get('failure_stage')} compile={m.get('compile_success')} "
                  f"tests={m.get('tests_success')} reasons={str(vr)[:200]}")


if __name__ == "__main__":
    main()
