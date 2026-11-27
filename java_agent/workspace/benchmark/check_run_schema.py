"""Verifica que metrics.json (schema_version 2) y results.jsonl cumplen el contrato de trazabilidad.

Uso:
  python check_run_schema.py ruta\\metrics.json [otro\\metrics.json ...] [--jsonl workspace\\results.jsonl]
Opcion --real: ademas exige valores reales (no null) en una corrida con modelo y Sonar reales,
y comprueba los campos del seguimiento (jdk_version, agent_dirty, sdk_max_retries, editor_calls[].files).
Codigo de salida 0 si todo cumple, 1 si hay problemas (los AVISO no cuentan como fallo).
"""
import json
import os
import re
import sys

# Claves obligatorias (el valor puede ser null cuando se indica en NULLABLE)
REQUIRED = [
    "schema_version", "run_id", "started_at", "finished_at", "command", "task_id", "repetition",
    "plan_mode", "plan_override_sha256", "model", "model_returned", "provider_host",
    "temperature", "max_tokens", "extra_body", "truncated", "finish_reasons", "usage_available",
    "tokens_in", "tokens_out", "reasoning_tokens", "editor_latency_s", "editor_calls",
    "system_prompt_sha256", "user_prompt_sha256", "plan_sha256",
    "fixture_commit", "fixture_dirty_at_start", "agent_commit", "gate_version", "metrics_scope",
    "sonar_version", "jdk_version", "maven_version", "python_version",
    "tests_tree_sha256_before", "tests_tree_sha256_after", "tests_modified",
    "failure_stage", "status", "compile_success", "tests_success", "rollback_performed",
    "no_candidates", "verification_reasons", "metrics_before", "metrics_after", "deltas",
    "changed_files", "target_files", "baseline_missing_metrics",
]
NULLABLE = {
    "plan_override_sha256", "model_returned", "extra_body", "tokens_in", "tokens_out",
    "reasoning_tokens", "editor_latency_s", "system_prompt_sha256", "user_prompt_sha256",
    "plan_sha256", "fixture_commit", "agent_commit", "sonar_version", "jdk_version",
    "maven_version", "tests_tree_sha256_before", "tests_tree_sha256_after", "tests_modified",
    "compile_success", "tests_success", "task_id", "repetition", "finished_at",
}
FAILURE_STAGES = {"none", "no_candidates", "editor_error", "editor_output_invalid",
                  "editor_no_change", "analysis", "tests_modified",
                  "compile", "tests", "sonar", "gate"}
PLAN_MODES = {"auto", "enriched"}
SECRET_PATTERNS = [re.compile(p, re.I) for p in (r"sk-[a-z0-9_-]{16,}", r"bearer\s+[a-z0-9._-]{16,}",
                                                 r"api[_-]?key\s*[:=]\s*\S{8,}")]


def walk_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from walk_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_strings(v)


def check_record(data, label):
    problems = []
    missing = [k for k in REQUIRED if k not in data]
    if missing:
        problems.append(f"faltan claves: {', '.join(missing)}")
    for k in REQUIRED:
        if k in data and data[k] is None and k not in NULLABLE:
            problems.append(f"'{k}' es null y no deberia")
    if data.get("schema_version") != 2:
        problems.append(f"schema_version={data.get('schema_version')} (se esperaba 2)")
    stage = data.get("failure_stage")
    if stage not in FAILURE_STAGES:
        problems.append(f"failure_stage invalido: {stage}")
    if data.get("plan_mode") not in PLAN_MODES:
        problems.append(f"plan_mode invalido: {data.get('plan_mode')}")
    if (stage == "none") != (data.get("status") == "approved"):
        problems.append("failure_stage y status no son coherentes (none <=> approved)")
    if data.get("no_candidates") is True and stage != "no_candidates":
        problems.append("no_candidates=true pero failure_stage != no_candidates")
    reasons = data.get("finish_reasons") or []
    if isinstance(reasons, list) and ("length" in reasons) != bool(data.get("truncated")):
        problems.append("truncated no coincide con finish_reasons ('length')")
    host = data.get("provider_host")
    if isinstance(host, str) and re.search(r"[/@?:]", host.replace("[::1]", "")) and not re.fullmatch(r"[\w.-]+(:\d+)?", host):
        problems.append(f"provider_host contiene algo mas que el host: {host}")
    if data.get("usage_available") is False and data.get("tokens_in") not in (None,):
        problems.append("usage_available=false pero tokens_in no es null")
    for text in walk_strings(data):
        if any(p.search(text) for p in SECRET_PATTERNS):
            problems.append("posible secreto (clave/token) en el registro")
            break
    return problems


def jdk_major(text):
    m = re.match(r"\s*(\d+)(?:\.(\d+))?", str(text))
    if not m:
        return None
    first, second = int(m.group(1)), m.group(2)
    return int(second) if first == 1 and second else first


def check_real(data):
    fails, warns = [], []
    stage = data.get("failure_stage")
    editor_ran = bool(data.get("editor_calls"))
    must = ["provider_host", "jdk_version", "maven_version", "sonar_version", "fixture_commit",
            "agent_commit", "tests_tree_sha256_before", "started_at", "finished_at"]
    if editor_ran:
        must += ["model_returned", "system_prompt_sha256", "user_prompt_sha256", "plan_sha256"]
    if stage not in ("no_candidates", "editor_error"):
        must += ["tests_tree_sha256_after", "tests_modified"]
    for k in must:
        if data.get(k) is None:
            fails.append(f"[real] '{k}' es null en una corrida real")
    if editor_ran and stage != "editor_error" and data.get("usage_available") is True:
        for k in ("tokens_in", "tokens_out"):
            if data.get(k) is None:
                fails.append(f"[real] '{k}' es null con usage_available=true")
    jdk = data.get("jdk_version")
    if isinstance(jdk, str):
        if "\n" in jdk or "java version" in jdk.lower():
            fails.append("[real] jdk_version no esta normalizado a una linea con solo la version")
        major = jdk_major(jdk)
        if major is not None and major < 17:
            fails.append(f"[real] jdk_version={jdk} (<17): no puede ser el JDK que usa Maven con release 17")
    for k in ("agent_dirty", "sdk_max_retries"):
        if k not in data:
            fails.append(f"[real] falta la clave '{k}' (seguimiento)")
    if isinstance(data.get("sdk_max_retries"), bool) or (
            "sdk_max_retries" in data and not isinstance(data.get("sdk_max_retries"), int)):
        fails.append("[real] sdk_max_retries debe ser entero")
    if data.get("agent_dirty") is True:
        warns.append("agent_dirty=true: el codigo del agente tiene cambios sin confirmar; haz commit y etiqueta antes de la corrida oficial")
    if data.get("fixture_dirty_at_start") is True:
        warns.append("fixture_dirty_at_start=true: la carpeta de la corrida no estaba limpia al empezar")
    if data.get("tests_modified") is True:
        warns.append("tests_modified=true: el Editor modifico archivos de src/test (no cuenta como exito funcional)")
    for i, call in enumerate(data.get("editor_calls") or []):
        if "file" in call and "files" not in call:
            fails.append(f"[real] editor_calls[{i}] usa 'file' en lugar de 'files'")
        elif editor_ran and not isinstance(call.get("files"), list):
            fails.append(f"[real] editor_calls[{i}].files debe ser una lista")
    if editor_ran and stage != "editor_error" and not (data.get("editor_calls") or []):
        fails.append("[real] editor_calls esta vacio aunque el Editor se ejecuto")
    return fails, warns


def main():
    args = sys.argv[1:]
    real = False
    if "--real" in args:
        real = True
        args.remove("--real")
    jsonl = None
    if "--jsonl" in args:
        i = args.index("--jsonl")
        jsonl = args[i + 1]
        args = args[:i] + args[i + 2:]
    bad = 0
    for path in args:
        print("=" * 70)
        print(path)
        try:
            data = json.load(open(path, encoding="utf-8-sig"))
        except Exception as exc:
            print(f"  [ERROR] no se pudo leer: {exc}")
            bad += 1
            continue
        problems = check_record(data, path)
        warns = []
        if real:
            f, warns = check_real(data)
            problems += f
        for w in warns:
            print(f"  [AVISO] {w}")
        if problems:
            bad += 1
            for p in problems:
                print(f"  [FALLA] {p}")
        else:
            print(f"  OK  run_id={data.get('run_id')}  model={data.get('model')}  stage={data.get('failure_stage')}")
    if jsonl:
        print("=" * 70)
        print(jsonl)
        ids, n = set(), 0
        try:
            lines = open(jsonl, encoding="utf-8-sig").read().splitlines()
        except Exception as exc:
            print(f"  [ERROR] no se pudo leer: {exc}")
            return 1
        for i, line in enumerate(lines, 1):
            if not line.strip():
                continue
            n += 1
            try:
                rec = json.loads(line)
            except Exception:
                print(f"  [FALLA] linea {i}: no es JSON valido")
                bad += 1
                continue
            rid = rec.get("run_id")
            if not rid:
                print(f"  [FALLA] linea {i}: sin run_id")
                bad += 1
            elif rid in ids:
                print(f"  [FALLA] linea {i}: run_id duplicado {rid}")
                bad += 1
            ids.add(rid)
        print(f"  {n} registros, {len(ids)} run_id distintos")
    print("\nRESULTADO:", "CUMPLE" if bad == 0 else f"{bad} archivo(s) con problemas")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
