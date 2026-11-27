"""Prueba A/A: compara las metricas "after" de varias salidas de `verify` (o metrics.json).

Uso (CMD):
  set SONAR_LOGIN=<token>
  python compare_verify.py [--baseline-key refactor-lab-baseline] aa-1.json aa-2.json aa-3.json

Con --baseline-key ademas:
  * compara la corrida 1 con las medidas de proyecto de esa clave en Sonar;
  * suma las medidas por archivo de esa clave y las compara con las de proyecto.
Variables: SONAR_LOGIN (o SONAR_TOKEN), SONAR_HOST_URL (por defecto http://[::1]:9000)
"""
import argparse
import base64
import json
import os
import sys
import urllib.parse
import urllib.request

NAMES = ["cyclomatic_complexity", "cognitive_complexity", "code_smells_count",
         "sqale_index_minutes", "test_coverage_pct", "duplicated_lines_density"]
SONAR = {"complexity": "cyclomatic_complexity", "cognitive_complexity": "cognitive_complexity",
         "code_smells": "code_smells_count", "sqale_index": "sqale_index_minutes",
         "coverage": "test_coverage_pct", "duplicated_lines_density": "duplicated_lines_density"}


def load(path):
    text = open(path, encoding="utf-8-sig", errors="replace").read()
    start = text.find("{")
    if start < 0:
        raise ValueError("no hay JSON")
    data, _ = json.JSONDecoder().raw_decode(text[start:])
    return data


def extract(data):
    v = data.get("verification", data)
    metrics = v.get("metrics") or {}
    after = {k: float(m["after"]) for k, m in metrics.items() if isinstance(m, dict) and "after" in m}
    return after, v.get("sonar_success"), v.get("approved"), v.get("reasons", [])


def api(path, params):
    host = os.environ.get("SONAR_HOST_URL", "http://[::1]:9000").rstrip("/")
    token = os.environ.get("SONAR_LOGIN") or os.environ.get("SONAR_TOKEN")
    if not token:
        raise RuntimeError("Define SONAR_LOGIN en esta consola.")
    req = urllib.request.Request(f"{host}{path}?{urllib.parse.urlencode(params)}")
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{token}:".encode()).decode())
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def project_values(key):
    p = api("/api/measures/component", {"component": key, "metricKeys": ",".join(SONAR)})
    vals = {m["metric"]: m.get("value") for m in p["component"]["measures"]}
    return {SONAR[k]: float(v) for k, v in vals.items() if k in SONAR and v is not None}


def files_sum(key):
    keys = ["complexity", "cognitive_complexity", "code_smells", "sqale_index"]
    totals = {k: 0.0 for k in keys}
    count, page = 0, 1
    while True:
        p = api("/api/measures/component_tree", {"component": key, "qualifiers": "FIL",
                "metricKeys": ",".join(keys), "ps": 500, "p": page})
        for comp in p.get("components", []):
            count += 1
            for m in comp.get("measures", []):
                if m["metric"] in totals and m.get("value") is not None:
                    totals[m["metric"]] += float(m["value"])
        if page * 500 >= p.get("paging", {}).get("total", 0):
            break
        page += 1
    return count, {SONAR[k]: v for k, v in totals.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline-key")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    problems = 0

    runs = []
    for f in a.files:
        try:
            after, ok, approved, reasons = extract(load(f))
        except Exception as exc:
            print(f"[ERROR] {f}: {exc}")
            return 2
        runs.append((os.path.basename(f), after, ok, approved, reasons))

    print("== A/A: metricas 'after' por corrida ==")
    print(f"{'metrica':26}" + "".join(f"{r[0][:14]:>16}" for r in runs) + "   estado")
    for name in NAMES:
        vals = [r[1].get(name) for r in runs]
        same = len({v for v in vals}) == 1 and vals[0] is not None
        if not same:
            problems += 1
        print(f"{name:26}" + "".join(f"{('NA' if v is None else format(v, 'g')):>16}" for v in vals)
              + ("   IGUAL" if same else "   DIFIERE"))
    for r in runs:
        if r[2] is not True:
            print(f"[AVISO] {r[0]}: sonar_success={r[2]}")
            problems += 1
        if r[1].get("cyclomatic_complexity") == 0.0:
            print(f"[AVISO] {r[0]}: ciclomatica 0.0 -> probable medida ausente, no medida real")
            problems += 1

    if a.baseline_key:
        print(f"\n== Corrida 1 contra el proyecto '{a.baseline_key}' en Sonar ==")
        proj = project_values(a.baseline_key)
        for name in NAMES:
            r1, bl = runs[0][1].get(name), proj.get(name)
            ok = r1 is not None and bl is not None and abs(r1 - bl) < 1e-9
            if not ok:
                problems += 1
            print(f"{name:26}{('NA' if r1 is None else format(r1, 'g')):>12}{('NA' if bl is None else format(bl, 'g')):>12}   {'IGUAL' if ok else 'DIFIERE'}")
        print(f"\n== Suma por archivo contra proyecto ('{a.baseline_key}') ==")
        n, sums = files_sum(a.baseline_key)
        print(f"archivos fuente contados: {n}")
        for name in ["cyclomatic_complexity", "cognitive_complexity", "code_smells_count", "sqale_index_minutes"]:
            s, p = sums.get(name), proj.get(name)
            ok = p is not None and abs(s - p) < 1e-9
            if not ok:
                problems += 1
            print(f"{name:26}{format(s, 'g'):>12}{('NA' if p is None else format(p, 'g')):>12}   {'COINCIDE' if ok else 'NO COINCIDE'}")

    print("\nRESULTADO:", "ESTABLE" if problems == 0 else f"{problems} PROBLEMA(S) - revisar")
    return 0 if problems == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
