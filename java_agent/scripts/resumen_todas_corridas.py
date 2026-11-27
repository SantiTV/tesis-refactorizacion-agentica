"""
Resumen de todas las corridas de cat 1-4 agrupadas por condicion de validez.
Solo lee metrics.json. Imprime un bloque LaTeX (draft) y el detalle por grupo.

Grupos (en este orden, cada corrida cae en el primero que cumple):
  A. Fallo de SonarQube (failure_stage = sonar).
  B. Invalida: agent_dirty = true o fixture_dirty_at_start = true.
  C. Gate v3 (gate_version != 4).
  D. Gate v4, prompt previo a 947ad36 (started_at < 2026-11-17 23:00 UTC).
  E. Gate v4, prompt vigente, valida (lote de la tesis).
Las corridas de modelos fuera de la tesis o de tareas no incluidas se cuentan aparte.
"""

import json
import pathlib
import re
from collections import defaultdict

BASE = pathlib.Path(r"c:\Users\Usuario\Documents\Tesis\java_agent\workspace\experiments")
PATRON = re.compile(r"^(inheritance-shapes|dijkstra-multifile|godclass-report|crossmodule-api)-(haiku55|glm45air|qwen3a3b)(-v[0-9])?-r[0-9]+$")
CORTE_PROMPT = "2026-11-17T23:00"

grupos = defaultdict(lambda: defaultdict(int))
detalle = defaultdict(list)
fuera = []

for c in sorted(BASE.iterdir()):
    if not c.is_dir():
        continue
    m_path = c / "metrics.json"
    if not m_path.exists():
        continue
    if not PATRON.match(c.name):
        fuera.append(c.name)
        continue
    m = json.loads(m_path.read_text(encoding="utf-8"))
    st = m.get("status")
    stage = m.get("failure_stage")
    gate = str(m.get("gate_version"))
    started = (m.get("started_at") or "")[:16]
    dirty = bool(m.get("agent_dirty")) or bool(m.get("fixture_dirty_at_start"))
    cat = c.name.split("-")[0] if not c.name.startswith("crossmodule") else "cat4"
    if c.name.startswith("crossmodule"):
        cat = "cat4"
    else:
        cat = {"inheritance": "cat1", "dijkstra": "cat2", "godclass": "cat3"}[c.name.split("-")[0]]

    if stage == "sonar":
        g = "A. Fallo de SonarQube"
    elif dirty:
        g = "B. Invalida (repositorio o fixture sucio)"
    elif gate != "4":
        g = "C. Gate v3"
    elif started < CORTE_PROMPT:
        g = "D. Gate v4, prompt previo a 947ad36"
    elif "-v2-" in c.name:
        g = "F. Tanda v2, fallo distinto de SonarQube (no repetido en v3)"
    else:
        g = "E. Gate v4, prompt vigente (valida)"

    grupos[g][st or "sin estado"] += 1
    grupos[g]["total"] += 1
    detalle[g].append(f"{cat} {c.name}")

print("% Draft: resumen de todas las corridas por condicion de validez.")
print("% Generado por scripts\\resumen_todas_corridas.py. Revisar antes de integrar.")
print()
for g in sorted(grupos):
    total = grupos[g]["total"]
    st = {k: v for k, v in grupos[g].items() if k != "total"}
    print(f"{g}: total={total} estados={st}")
    print(f"    {', '.join(sorted(detalle[g]))}")
print()
print("Fuera de alcance (no coinciden con el patron de cat 1-4 o son modelos ajenos):")
for n in fuera:
    print("   ", n)
