"""
Verificación de solo lectura de las 14 soluciones aprobadas (sección 4bis.2).

Uso: python cat1_4_verificacion_partA.py <prefijo_hash> [<prefijo_hash> ...]
Para cada hash imprime: corridas válidas con ese hash y el diff, línea a línea,
de un representante contra el fixture (src). No ejecuta modelos, Maven ni tests.
Los diffs se imprimen por consola; no se escriben ficheros.
"""

import csv
import difflib
import pathlib
import sys
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from hash_unificado import hash_codigo, mapa_codigo  # noqa: E402
from cat1_4_analisis_cualitativo import FIXTURE_DE_TAREA, FIX, EXP, CSV  # noqa: E402


def main(prefijos):
    filas = []
    with CSV.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["valida"] == "si":
                filas.append(r)

    por_hash = defaultdict(list)
    for r in filas:
        h = r["hash_normalizado"]
        if h:
            por_hash[h].append(r)

    for pre in prefijos:
        hs = [h for h in por_hash if h.startswith(pre)]
        if len(hs) != 1:
            print(f"PREFIJO {pre}: {len(hs)} coincidencias")
            continue
        h = hs[0]
        corridas = por_hash[h]
        print("=" * 100)
        print(f"HASH {h[:12]}")
        for r in sorted(corridas, key=lambda x: x["carpeta"]):
            print(f"  {r['carpeta']} | cat={r['categoria']} modelo={r['modelo']} status={r['status']} "
                  f"stage={r['failure_stage']} ops={r['refactoring_tipos']} ")
        rep = corridas[0]
        carpeta = EXP / rep["carpeta"]
        estado = rep["status"]
        fx_src = FIX / FIXTURE_DE_TAREA[rep["tarea"]] / "src"
        mapa = mapa_codigo(carpeta, estado)
        print(f"  representante: {rep['carpeta']} | fixture: {fx_src.parent.name}")
        for rel in sorted(set(mapa) | {p.relative_to(fx_src).as_posix() for p in fx_src.rglob('*.java')}):
            ref = fx_src / rel
            if rel not in mapa:
                print(f"  [{rel}] ELIMINADO")
                continue
            if not ref.exists():
                print(f"  [{rel}] NUEVO")
                continue
            a = ref.read_text(encoding="utf-8", errors="replace").splitlines()
            b = mapa[rel].read_text(encoding="utf-8", errors="replace").splitlines()
            if a == b:
                print(f"  [{rel}] IGUAL al fixture")
                continue
            print(f"  [{rel}] DIFIERE")
            # Para comparar con líneas numeradas, se muestra también el número de línea del fixture
            for l in difflib.unified_diff(a, b, "fixture", "corrida", n=0, lineterm=""):
                print("    " + l)


if __name__ == "__main__":
    main(sys.argv[1:])
