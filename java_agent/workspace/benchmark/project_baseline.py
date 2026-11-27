"""Imprime las metricas a nivel de PROYECTO de una clave de Sonar,
con las claves que espera `java_agent.main verify` y las comillas escapadas para CMD.

Uso (CMD):
  set SONAR_LOGIN=<token>
  python project_baseline.py refactor-lab-baseline
Variables opcionales: SONAR_HOST_URL (por defecto http://[::1]:9000)
"""
import base64
import json
import os
import sys
import urllib.parse
import urllib.request

MAPPING = {
    "complexity": "cyclomatic_complexity",
    "cognitive_complexity": "cognitive_complexity",
    "code_smells": "code_smells_count",
    "sqale_index": "sqale_index_minutes",
    "coverage": "test_coverage_pct",
    "duplicated_lines_density": "duplicated_lines_density",
}


def main() -> int:
    if len(sys.argv) < 2:
        print("Uso: project_baseline.py <project_key>", file=sys.stderr)
        return 2
    key = sys.argv[1]
    host = os.environ.get("SONAR_HOST_URL", "http://[::1]:9000").rstrip("/")
    token = os.environ.get("SONAR_LOGIN") or os.environ.get("SONAR_TOKEN")
    if not token:
        print("Define SONAR_LOGIN en esta consola.", file=sys.stderr)
        return 2

    metric_keys = ",".join(list(MAPPING) + ["sqale_rating"])
    query = urllib.parse.urlencode({"component": key, "metricKeys": metric_keys})
    request = urllib.request.Request(f"{host}/api/measures/component?{query}")
    auth = base64.b64encode(f"{token}:".encode()).decode()
    request.add_header("Authorization", f"Basic {auth}")

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.load(response)
    except Exception as exc:
        print(f"Error consultando Sonar: {exc}", file=sys.stderr)
        return 1

    values = {m["metric"]: m.get("value") for m in payload.get("component", {}).get("measures", [])}
    result = {}
    missing = []
    for sonar_key, name in MAPPING.items():
        if values.get(sonar_key) is None:
            missing.append(sonar_key)
        else:
            result[name] = float(values[sonar_key])
    if values.get("sqale_rating") is not None:
        result["maintainability_rating"] = str(float(values["sqale_rating"]))
    if missing:
        print(f"Faltan medidas en Sonar: {', '.join(missing)}", file=sys.stderr)
        return 1

    print(json.dumps(result).replace('"', '\\"'))
    return 0


if __name__ == "__main__":
    sys.exit(main())
