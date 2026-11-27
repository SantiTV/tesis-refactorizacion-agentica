"""
Resumen de soluciones únicas por celda con el algoritmo de hash_unificado.py.
Solo lee. Imprime por celda: aprobadas, soluciones únicas aprobadas, rechazadas
con código, soluciones únicas rechazadas, y los hashes de 12 caracteres con sus corridas.
"""

import json
import pathlib
import sys
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from hash_unificado import hash_codigo  # noqa: E402

BASE = pathlib.Path(r"c:\Users\Usuario\Documents\Tesis\java_agent\workspace\experiments")

CELDAS = []
for fx in ["inheritance-shapes", "dijkstra-multifile", "godclass-report"]:
    for mo in ["haiku55", "glm45air", "qwen3a3b"]:
        CELDAS.append((f"{fx}", mo, "v3", range(1, 6)))
for mo in ["haiku55", "glm45air", "qwen3a3b"]:
    CELDAS.append(("crossmodule-api", mo, "", range(26, 36)))


def carpeta_de(fx, mo, tanda, n):
    nombre = f"{fx}-{mo}-{tanda}-r{n}" if tanda else f"{fx}-{mo}-r{n}"
    return BASE / nombre.replace("--", "-")


def main() -> int:
    for fx, mo, tanda, rs in CELDAS:
        aprob = defaultdict(list)
        rech = defaultdict(list)
        sin = []
        for n in rs:
            c = carpeta_de(fx, mo, tanda, n)
            if not c.exists() or not (c / "metrics.json").exists():
                continue
            m = json.loads((c / "metrics.json").read_text(encoding="utf-8"))
            st = m.get("status")
            if st not in ("approved", "rejected"):
                sin.append(f"r{n}({st})")
                continue
            h = hash_codigo(c, st)
            if h is None:
                sin.append(f"r{n}(sin codigo)")
                continue
            (aprob if st == "approved" else rech)[h].append(f"r{n}")
        na = sum(len(v) for v in aprob.values())
        nr = sum(len(v) for v in rech.values())
        etiqueta = f"{fx} {mo}" + (f" {tanda}" if tanda else "")
        print(f"{etiqueta}: aprobadas={na} unicas={len(aprob)} | rechazadas_con_codigo={nr} unicas={len(rech)} | sin_codigo={sin or '-'}")
        for h, rs2 in aprob.items():
            print(f"    aprobada {h[:12]}: {', '.join(rs2)}")
        for h, rs2 in rech.items():
            print(f"    rechazada {h[:12]}: {', '.join(rs2)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
