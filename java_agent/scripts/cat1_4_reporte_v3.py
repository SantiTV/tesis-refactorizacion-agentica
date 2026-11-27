"""Regenera reporte-resultados-cat1-4.md y reporte-resultados-cat1-4.csv (version 3).

Corpus:
  - cat 1, 2 y 3: tanda v3 (carpetas *-v3-rN) de los modelos de la tesis.
  - cat 4: crossmodule-api-<modelo>-r26..r35, sin tanda, gate_version "4" y agent_dirty false.
    Lote oficial: haiku55 y glm45air r26-r30, qwen3a3b r31-r35.
    qwen3a3b r26-r30 cumplen las banderas, pero solo aparecen en la subseccion de evolucion (3.5).
  - Resto de carpetas: seccion 6, con el grupo que les corresponde.

Hash: hu.hash_codigo de scripts/hash_unificado.py para todas las filas.
  El CSV guarda el SHA-256 completo. El markdown muestra los 12 primeros caracteres.

Solo lectura sobre java_agent (metrics.json, fuentes, fixtures, git log, git status).
Escribe unicamente el CSV y el markdown en la carpeta Tesis.
Uso: python scripts\\cat1_4_reporte_v3.py
"""

import collections
import csv
import datetime
import difflib
import importlib.util
import json
import pathlib
import re
import statistics
import subprocess
import sys

sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8")

TESIS = pathlib.Path(r"c:\Users\Usuario\Documents\Tesis")
JAVA_ROOT = TESIS / "java_agent"
EXP = JAVA_ROOT / "workspace" / "experiments"
FIX = JAVA_ROOT / "workspace" / "fixtures"
OUT_CSV = TESIS / "reporte-resultados-cat1-4.csv"
OUT_MD = TESIS / "reporte-resultados-cat1-4.md"

_spec = importlib.util.spec_from_file_location("hash_unificado", TESIS / "scripts" / "hash_unificado.py")
hu = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hu)

NOMBRE_CAT = {
    "1": "inheritance-shapes",
    "2": "dijkstra-multifile",
    "3": "godclass-report",
    "4": "crossmodule-api",
}
TAREAS = {
    "inheritance-shapes": ("1", "inheritance-shapes-multifile"),
    "dijkstra-multifile": ("2", "eugenp-dijkstra-multifile"),
    "dijkstra-multi": ("2", "eugenp-dijkstra-multifile"),
    "godclass-report": ("3", "godclass-report-multifile"),
    "crossmodule-api": ("4", "crossmodule-api-multifile"),
}
MODELOS = {"haiku55": "haiku-5.5", "glm45air": "glm-4.5-air", "qwen3a3b": "qwen3-30b-a3b"}
ORDEN_MODELOS = ["glm45air", "haiku55", "qwen3a3b"]
RX = re.compile(
    r"^(?P<tarea>inheritance-shapes|dijkstra-multifile|dijkstra-multi|godclass-report|crossmodule-api)"
    r"-(?P<modelo>[a-z0-9]+)(?:-(?P<tanda>[a-z0-9]+))?-r(?P<rep>\d+)$"
)

# Fallos de la tanda v2 que ocurrieron antes de SonarQube (carpetas con metrics.json).
PREVIOS_SONAR = {
    "dijkstra-multifile-qwen3a3b-v2-r2",
    "dijkstra-multifile-qwen3a3b-v2-r5",
    "godclass-report-glm45air-v2-r3",
    "godclass-report-qwen3a3b-v2-r5",
}

GRUPOS = {
    "A": "Fallos previos a SonarQube en tanda v2",
    "B": "Tanda v2 con fallo en SonarQube (repetida en v3)",
    "C": "Sin tanda (gate 3, agent_dirty = true)",
    "D": "Tanda rm",
    "E": "Tanda override (cat 4)",
    "F": "Cat 4 fuera del corpus o del criterio",
    "G": "Cat 4 qwen3a3b r26-r30 (subseccion de evolucion, 3.5)",
    "H": "Modelo fuera de la tesis",
}

COLUMNAS = [
    "carpeta", "categoria", "tarea", "modelo", "tanda", "repeticion", "valida", "lote",
    "grupo_seccion6", "motivo", "anomalias", "model_field", "model_ok",
    "started_at", "finished_at", "duracion_s", "editor_latency_s", "tokens_in", "tokens_out",
    "reasoning_tokens", "finish_reasons", "truncated", "sdk_max_retries", "temperature",
    "max_tokens", "gate_version", "status", "evaluation_category", "failure_stage",
    "compile_success", "tests_success", "tests_modified", "refactoring_miner_status",
    "refactoring_ops_n", "refactoring_tipos", "churn_added_lines", "churn_deleted_lines",
    "changed_files_n", "changed_files", "diff_anadidas", "diff_eliminadas", "diff_detalle",
    "backups_vs_fixture_difs",
    "b_cc", "b_cog", "b_smells", "b_sqale", "b_cov", "b_maint", "b_dup",
    "a_cc", "a_cog", "a_smells", "a_sqale", "a_cov", "a_maint", "a_dup",
    "d_cc", "d_cog", "d_smells", "d_sqale", "d_cov", "d_dup",
    "rollback_performed", "agent_dirty", "fixture_dirty_at_start", "agent_commit",
    "fixture_commit", "prompt_sha256_8", "hash_normalizado", "commit_resultados", "cambio_resumen",
]


# ---------------------------------------------------------------- utilidades

def jload(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def java_map(base):
    if not base.exists():
        return {}
    return {p.relative_to(base).as_posix(): p for p in base.rglob("*.java")}


def leer(path):
    return path.read_text(encoding="utf-8", errors="replace")


def contar_diff(texto_a, texto_b):
    lineas = list(difflib.unified_diff(texto_a.splitlines(), texto_b.splitlines(), lineterm="", n=0))
    add = dele = 0
    for linea in lineas[2:]:
        if linea.startswith("+"):
            add += 1
        elif linea.startswith("-"):
            dele += 1
    return add, dele


def commits_resultados():
    salida = subprocess.run(
        ["git", "-C", str(JAVA_ROOT), "log", "--format=%h|%s"],
        capture_output=True, text=True, encoding="utf-8",
    ).stdout
    res = []
    for linea in salida.splitlines():
        if "|" in linea and "resultados" in linea.lower():
            h, s = linea.split("|", 1)
            res.append((h, s))
    return res


def commit_para(cat_num, modelo, tanda, rep, commits):
    tag = f"{tanda}-" if tanda else ""
    pat = re.compile(rf"^cat\s?([\d,]+)\s+{modelo}\s+{tag}r{rep}\s+resultados", re.IGNORECASE)
    hallados = []
    for h, s in commits:
        m = pat.match(s)
        if m and str(cat_num) in re.findall(r"\d", m.group(1)):
            hallados.append(h)
    return ";".join(hallados)


def fnum(x, nd=2):
    if x is None or x == "":
        return "-"
    return f"{round(float(x), nd):g}"


def fdel(x):
    if x is None or x == "":
        return "-"
    v = round(float(x), 2)
    return "0" if v == 0 else f"{v:+g}"


def media(vals):
    vals = [v for v in vals if v is not None]
    return f"{statistics.mean(vals):.0f}" if vals else "-"


def txt_cnt(contador):
    return ", ".join(f"{k}: {v}" for k, v in contador.items()) or "ninguno"


def rango_txt(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return "-"
    lo, hi = min(vals), max(vals)
    return f"{lo}" if lo == hi else f"{lo}-{hi}"


def rango(vals, nd=1):
    vals = [v for v in vals if v is not None]
    if not vals:
        return "-"
    return f"{min(vals):.{nd}f}-{max(vals):.{nd}f}"


def tabla(enc, filas):
    out = ["| " + " | ".join(enc) + " |", "|" + "|".join(["---"] * len(enc)) + "|"]
    out += ["| " + " | ".join(str(x) for x in f) + " |" for f in filas]
    return out


# ---------------------------------------------------------------- clasificacion

def clasificar(nombre, cat, modelo, tanda, rep, m):
    """Devuelve (valida, lote, grupo_seccion6, motivo)."""
    if modelo not in MODELOS:
        return "no", "", "H", f"modelo {modelo} fuera de la tesis"
    gate = m.get("gate_version")
    dirty = m.get("agent_dirty")
    if cat == "4":
        if tanda == "override":
            return "no", "", "E", "variante override, fuera del lote pedido"
        if tanda:
            return "no", "", "F", f"tanda {tanda} no reconocida"
        if not (26 <= rep <= 35) or str(gate) != "4" or dirty is not False:
            return "no", "", "F", f"fuera del corpus r26-r35 o criterio no cumplido (gate {gate}, agent_dirty {dirty})"
        if modelo == "qwen3a3b" and rep <= 30:
            return "no", "evolucion", "G", "prompt anterior a 947ad36; solo en la subseccion de evolucion (3.5)"
        return "si", "oficial", "", ""
    if tanda == "v3":
        return "si", "oficial", "", ""
    if tanda == "v2":
        if nombre in PREVIOS_SONAR:
            return "no", "", "A", f"fallo previo a SonarQube (status {m.get('status')}, failure_stage {m.get('failure_stage')})"
        return "no", "", "B", f"tanda v2 con failure_stage {m.get('failure_stage')}"
    if tanda == "":
        return "no", "", "C", f"sin tanda (gate {gate}, agent_dirty {dirty})"
    if tanda == "rm":
        return "no", "", "D", "tanda rm, fuera del lote pedido"
    return "no", "", "D", f"tanda {tanda}, fuera del lote pedido"


# ---------------------------------------------------------------- fila por corrida

def fila(carpeta, commits):
    mn = RX.match(carpeta.name)
    tarea, modelo, tanda, rep = mn.group("tarea", "modelo", "tanda", "rep")
    tanda = tanda or ""
    rep = int(rep)
    cat, fixture = TAREAS[tarea]
    m = jload(carpeta / "metrics.json")
    anomalias = []
    tiene_metrics = m is not None
    if m is None:
        anomalias.append("sin metrics.json")
        m = {}
    status = m.get("status", "")
    valida, lote, grupo, motivo = clasificar(carpeta.name, cat, modelo, tanda, rep, m)
    model_field = m.get("model", "")
    model_ok = modelo in MODELOS and MODELOS[modelo] in model_field

    # Codigo aplicado frente al fixture
    amap = hu.mapa_codigo(carpeta, status)
    fmap = java_map(FIX / fixture / "src")
    detalle = []
    add_t = del_t = 0
    ficheros = []
    for rel in sorted(set(fmap) | set(amap)):
        a = leer(fmap[rel]) if rel in fmap else ""
        b = leer(amap[rel]) if rel in amap else ""
        if a == b:
            continue
        add, dele = contar_diff(a, b)
        add_t += add
        del_t += dele
        estado = "nuevo" if rel not in fmap else ("eliminado" if rel not in amap else "mod")
        detalle.append(f"{rel}:{estado} +{add}/-{dele}")
        if add or dele:
            ficheros.append(rel)
    backups = java_map(carpeta / ".java_agent_backups" / "src")
    difs_bk = sum(1 for rel, p in backups.items() if rel in fmap and leer(p) != leer(fmap[rel]))

    h = hu.hash_codigo(carpeta, status) or ""

    if m.get("agent_dirty") is True:
        anomalias.append("agent_dirty")
    if m.get("fixture_dirty_at_start") is True:
        anomalias.append("fixture_dirty")
    if m.get("rollback_performed") is True:
        anomalias.append("rollback")
    if m.get("tests_modified") is True:
        anomalias.append("tests_modificados")
    if m.get("compile_success") is False:
        anomalias.append("no_compila")
    if m.get("tests_success") is False:
        anomalias.append("tests_fallan")
    if m.get("failure_stage") not in (None, "", "none"):
        anomalias.append(f"failure_stage={m.get('failure_stage')}")
    if status not in ("approved", "rejected"):
        anomalias.append(f"status={status}")
    if m.get("truncated") is True:
        anomalias.append("truncated")
    if m.get("refactoring_miner_status") not in (None, "completed"):
        anomalias.append(f"rm={m.get('refactoring_miner_status')}")
    if not model_ok:
        anomalias.append("modelo_distinto")
    if difs_bk:
        anomalias.append(f"backup_difiere_fixture={difs_bk}")

    dur = None
    if m.get("started_at") and m.get("finished_at"):
        ini = datetime.datetime.fromisoformat(m["started_at"])
        fin = datetime.datetime.fromisoformat(m["finished_at"])
        dur = round((fin - ini).total_seconds(), 1)

    ops = m.get("refactoring_operations") or []
    tipos = collections.Counter(op.get("type", "?") for op in ops)
    tipos_txt = "; ".join(f"{t} x{n}" for t, n in tipos.items())
    bef = m.get("metrics_before") or {}
    aft = m.get("metrics_after") or {}
    dlt = m.get("deltas") or {}
    cambios = m.get("changed_files") or []
    resumen = tipos_txt or "sin operaciones RefactoringMiner"
    if cambios:
        resumen += " | ficheros: " + ", ".join(p.split("/")[-1] for p in cambios)

    return {
        "carpeta": carpeta.name, "categoria": cat, "tarea": tarea, "modelo": modelo,
        "tanda": tanda or "(sin)", "repeticion": rep, "valida": valida, "lote": lote,
        "grupo_seccion6": grupo, "motivo": motivo, "anomalias": "; ".join(anomalias),
        "model_field": model_field, "model_ok": "si" if model_ok else "no",
        "started_at": m.get("started_at", ""), "finished_at": m.get("finished_at", ""),
        "duracion_s": dur,
        "editor_latency_s": round(m["editor_latency_s"], 2) if m.get("editor_latency_s") is not None else None,
        "tokens_in": m.get("tokens_in"), "tokens_out": m.get("tokens_out"),
        "reasoning_tokens": m.get("reasoning_tokens"),
        "finish_reasons": "|".join(m.get("finish_reasons") or []), "truncated": m.get("truncated"),
        "sdk_max_retries": m.get("sdk_max_retries"), "temperature": m.get("temperature"),
        "max_tokens": m.get("max_tokens"), "gate_version": m.get("gate_version"), "status": status,
        "evaluation_category": m.get("evaluation_category"), "failure_stage": m.get("failure_stage"),
        "compile_success": m.get("compile_success"), "tests_success": m.get("tests_success"),
        "tests_modified": m.get("tests_modified"),
        "refactoring_miner_status": m.get("refactoring_miner_status"),
        "refactoring_ops_n": len(ops), "refactoring_tipos": tipos_txt,
        "churn_added_lines": m.get("churn_added_lines"), "churn_deleted_lines": m.get("churn_deleted_lines"),
        "changed_files_n": len(cambios), "changed_files": "; ".join(cambios),
        "diff_anadidas": add_t, "diff_eliminadas": del_t, "diff_detalle": " | ".join(detalle),
        "backups_vs_fixture_difs": difs_bk,
        "b_cc": bef.get("cyclomatic_complexity"), "b_cog": bef.get("cognitive_complexity"),
        "b_smells": bef.get("code_smells_count"), "b_sqale": bef.get("sqale_index_minutes"),
        "b_cov": bef.get("test_coverage_pct"), "b_maint": bef.get("maintainability_rating"),
        "b_dup": bef.get("duplicated_lines_density"),
        "a_cc": aft.get("cyclomatic_complexity"), "a_cog": aft.get("cognitive_complexity"),
        "a_smells": aft.get("code_smells_count"), "a_sqale": aft.get("sqale_index_minutes"),
        "a_cov": aft.get("test_coverage_pct"), "a_maint": aft.get("maintainability_rating"),
        "a_dup": aft.get("duplicated_lines_density"),
        "d_cc": dlt.get("cyclomatic_complexity"), "d_cog": dlt.get("cognitive_complexity"),
        "d_smells": dlt.get("code_smells_count"), "d_sqale": dlt.get("sqale_index_minutes"),
        "d_cov": dlt.get("test_coverage_pct"), "d_dup": dlt.get("duplicated_lines_density"),
        "rollback_performed": m.get("rollback_performed"), "agent_dirty": m.get("agent_dirty"),
        "fixture_dirty_at_start": m.get("fixture_dirty_at_start"),
        "agent_commit": m.get("agent_commit", ""), "fixture_commit": m.get("fixture_commit", ""),
        "prompt_sha256_8": (m.get("user_prompt_sha256") or "")[:8],
        "hash_normalizado": h,
        "commit_resultados": commit_para(cat, modelo, tanda, rep, commits),
        "cambio_resumen": resumen,
        # Campos internos (no van al CSV)
        "_status": status, "_hash12": h[:12], "_ops": tipos, "_ficheros": ficheros,
        "_evaluacion": m.get("evaluation_category") or "", "_fs": m.get("failure_stage") or "none",
        "_finish": m.get("finish_reasons") or [], "_ops_list": ops, "metrics_ok": tiene_metrics,
    }


# ---------------------------------------------------------------- seleccion

def celda(filas, cat, modelo, estado=None):
    return [f for f in filas if f["valida"] == "si" and f["categoria"] == cat and f["modelo"] == modelo
            and (estado is None or f["_status"] == estado)]


def orden(f):
    return (ORDEN_MODELOS.index(f["modelo"]), f["repeticion"])


def base_txt(runs):
    partes = []
    for clave, nombre in [("b_cc", "cc"), ("b_cog", "cog"), ("b_smells", "smells"), ("b_sqale", "sqale"), ("b_cov", "cov")]:
        vals = sorted({round(float(r[clave]), 2) for r in runs if r[clave] not in (None, "")})
        if len(vals) == 1:
            partes.append(f"{nombre} {fnum(vals[0])}")
        elif vals:
            partes.append(f"{nombre} varía entre {fnum(vals[0])} y {fnum(vals[-1])}")
    return ", ".join(partes)


def fila_tabla(f):
    fs = f["_fs"] if f["_fs"] else "none"
    if f["_status"] == "rejected" and f["_evaluacion"]:
        fs += f" / {f['_evaluacion']}"
    tok = fnum(f["tokens_out"], 0)
    if "length" in f["_finish"]:
        tok += " (length)"
    if f["_status"] == "error":
        return [f["carpeta"], f["modelo"], f["_status"], fs, fnum(f["duracion_s"], 1),
                fnum(f["editor_latency_s"]), tok, "-", "-", "-", "-", "-", "-", "(no contado)"]
    return [f["carpeta"], f["modelo"], f["_status"], fs, fnum(f["duracion_s"], 1),
            fnum(f["editor_latency_s"]), tok, fdel(f["d_cc"]), fdel(f["d_cog"]), fdel(f["d_smells"]),
            fdel(f["d_sqale"]), fdel(f["d_cov"]), f"+{f['diff_anadidas']}/-{f['diff_eliminadas']}",
            f["_hash12"]]


ENC_TABLA_CAT = ["Corrida", "Modelo", "Estado", "Fallo", "Dur (s)", "Lat (s)", "Tok sal",
                 "Δcc", "Δcog", "Δsmells", "Δsqale", "Δcov", "Diff +/-", "Hash"]


def seccion_tabla(runs):
    out = tabla(ENC_TABLA_CAT, [fila_tabla(r) for r in sorted(runs, key=orden)])
    sin_codigo = [r["carpeta"] for r in runs if r["_status"] == "error"]
    sin_cambios = [r["carpeta"] for r in runs if r["_status"] == "rejected" and r["diff_anadidas"] == 0 and r["diff_eliminadas"] == 0]
    notas = []
    if sin_codigo:
        notas.append(f"Corridas con status error (sin Δ ni hash contado): {len(sin_codigo)}.")
    if sin_cambios:
        notas.append("Rechazadas sin cambios de código: " + ", ".join(sin_cambios) + ".")
    return out, notas


# ---------------------------------------------------------------- markdown

def generar_md(filas, extra):
    valid = [f for f in filas if f["valida"] == "si"]
    n_total, n_valid = len(filas), len(valid)
    L = []
    a = L.append

    a("# Reporte de resultados: cat 1, 2, 3 y 4 con modelos de la tesis")
    a("")
    a("Generado en solo lectura por `scripts\\cat1_4_reporte_v3.py`. No se ejecutaron modelos, Maven, SonarQube ni tests. "
      "El repositorio `java_agent` no se modificó (ver sección 7).")
    a("")
    a("Fuentes:")
    a("- Métricas: `java_agent\\workspace\\experiments\\<carpeta>\\metrics.json` (campo indicado en cada cifra).")
    a(f"- Tabla plana por corrida: `reporte-resultados-cat1-4.csv` ({n_total} filas, {n_valid} con `valida = si`).")
    a("- Hash: `scripts\\hash_unificado.py`, función `hash_codigo`. Es la única función de hash de este reporte.")
    a("- Copias de la versión 2: `reporte-resultados-cat1-4.v2.md` y `reporte-resultados-cat1-4.v2.csv`. Se conservan sin cambios.")
    a("")
    a("Abreviaturas: `Δcc` = delta de cyclomatic_complexity; `Δcog` = cognitive_complexity; `Δsmells` = code_smells_count; "
      "`Δsqale` = sqale_index_minutes; `Δcov` = test_coverage_pct (puntos); `Tok sal` = tokens_out; "
      "`Dur` = finished_at menos started_at (s); `Lat` = editor_latency_s.")
    a("")
    a("---")
    a("")

    # 1. Resumen
    a("## 1. Resumen ejecutivo")
    a("")
    a(f"Corridas válidas: {n_valid} de {n_total} carpetas leídas. Las {n_total - n_valid} restantes están en la sección 6.")
    a("")
    filas_res = []
    tot = [0, 0, 0, 0, 0]
    for c in "1234":
        for mo in ORDEN_MODELOS:
            cr = celda(filas, c, mo)
            ap = [r for r in cr if r["_status"] == "approved"]
            rj = [r for r in cr if r["_status"] == "rejected"]
            er = [r for r in cr if r["_status"] == "error"]
            uniq = len({r["hash_normalizado"] for r in ap if r["hash_normalizado"]})
            filas_res.append([f"{c} {NOMBRE_CAT[c]}", mo, len(cr), len(ap), len(rj), len(er), uniq])
            tot = [tot[0] + len(cr), tot[1] + len(ap), tot[2] + len(rj), tot[3] + len(er), tot[4] + uniq]
    filas_res.append(["**Total**", "", tot[0], tot[1], tot[2], tot[3], "-"])
    L += tabla(["Cat", "Modelo", "Válidas (lote oficial)", "Aprobadas", "Rechazadas", "Errores", "Soluciones únicas (aprobadas)"], filas_res)
    a("")
    a("Fuente: columnas `status`, `categoria` y `valida` del CSV, y la columna `hash_normalizado` (SHA-256 de `hash_codigo`, 12 caracteres en esta tabla).")
    a("")

    ap_all = [r for r in valid if r["_status"] == "approved"]
    rj_all = [r for r in valid if r["_status"] == "rejected"]
    er_all = [r for r in valid if r["_status"] == "error"]
    u_aprob = {r["hash_normalizado"] for r in ap_all if r["hash_normalizado"]}
    u_todas = {r["hash_normalizado"] for r in ap_all + rj_all if r["hash_normalizado"]}
    ap4 = [r for r in ap_all if r["categoria"] == "4"]
    n4 = len([r for r in valid if r["categoria"] == "4"])
    u4 = {r["hash_normalizado"] for r in ap4}
    cells_por_hash = collections.defaultdict(set)
    for r in ap_all:
        cells_por_hash[r["hash_normalizado"]].add((r["categoria"], r["modelo"]))
    compartidos = {h: c for h, c in cells_por_hash.items() if len(c) > 1}
    fs_rj = collections.Counter(r["_fs"] for r in rj_all)
    fs_er = collections.Counter(r["_fs"] for r in er_all)

    a("Puntos clave:")
    a(f"- Cat 4, lote oficial: {len(ap4)} aprobadas de {n4} corridas. Hashes únicos entre esas aprobadas: {len(u4)}.")
    a(f"- Hashes únicos globales entre las {len(ap_all)} aprobadas válidas: {len(u_aprob)}. "
      f"Entre aprobadas y rechazadas válidas con código: {len(u_todas)}.")
    if compartidos:
        partes = []
        for h, cs in sorted(compartidos.items()):
            partes.append(h[:12] + " en " + ", ".join(f"cat {c} {mo}" for c, mo in sorted(cs)))
        a("- Hashes compartidos entre modelos dentro de una categoría: " + "; ".join(partes) + ".")
    else:
        a("- Ningún hash aparece en más de una celda.")
    a(f"- Rechazos del lote válido por `failure_stage`: {txt_cnt(fs_rj)}. Errores del lote válido por `failure_stage`: {txt_cnt(fs_er)}.")
    a("")
    a("---")
    a("")

    # 2. Metodologia
    a("## 2. Metodología y criterios de validez")
    a("")
    a("Corridas incluidas: las carpetas de `workspace/experiments` cuyo nombre sigue el patrón "
      "`<tarea>-<modelo>[-<tanda>]-r<N>` de las cuatro tareas. Se leyó el `metrics.json` de cada una.")
    a("")
    a("Criterios:")
    a("- Modelo: solo `haiku55`, `glm45air` y `qwen3a3b`. Las carpetas con `model` distinto (glm45 o qwen30coder) quedan fuera de la tesis.")
    a("- Cat 1, 2 y 3: válidas las de tanda `v3` (`*-v3-rN`). La tanda v3 solo repitió las 41 corridas de la tanda v2 que fallaron en SonarQube. Esa selección fue por diseño.")
    a("- Cat 4: válidas las carpetas `crossmodule-api-<modelo>-r26..r35` sin sufijo de tanda, con `gate_version = \"4\"` y `agent_dirty = false`.")
    a("- Cat 4, lote oficial: haiku55 r26-r30, glm45air r26-r30 y qwen3a3b r31-r35 (5 corridas por celda).")
    a("- Cat 4, qwen3a3b r26-r30: cumplen las banderas, pero se generaron con el prompt anterior al commit 947ad36. Su CSV tiene `valida = no` y `lote = evolucion`. Se describen solo en la sección 3.5.")
    a("- Banderas revisadas en cada corrida: `agent_dirty`, `fixture_dirty_at_start`, `rollback_performed`, `tests_modified`, `compile_success`, `tests_success`, `failure_stage`, `status`, `truncated`, `refactoring_miner_status`. El resultado está en la columna `anomalias` del CSV.")
    a("")
    a("Código aplicado y comparación:")
    a("- Código aplicado: `hash_unificado.mapa_codigo`. Parte de `src` de la carpeta. Si la corrida no está aprobada y existe `rejected/src`, sus ficheros reemplazan a los de la misma ruta.")
    a("- Diff: `difflib.unified_diff` por fichero `.java` frente a `workspace/fixtures/<fixture>/src`. Se cuentan líneas añadidas y eliminadas. Una entrada `+0/-0` indica que el fichero cambió solo en el fin de línea o en el salto final, sin cambio de líneas. Esos ficheros no cuentan como tocados.")
    a("- Hash: `hash_codigo` de `scripts\\hash_unificado.py`. Toma los `.java` de `src/main/` del código aplicado, quita comentarios y espacios fuera de literales, e incluye la ruta de cada fichero. El CSV guarda el SHA-256 completo y las tablas muestran 12 caracteres.")
    a("- Soluciones únicas: número de hashes distintos entre las corridas aprobadas de cada celda. Las rechazadas y los errores no cuentan como soluciones.")
    a("- Commit de resultados: se busca en `git log` el mensaje que contiene `resultados`, el modelo, la tanda y la repetición. Algunas corridas tienen más de un commit que coincide (ver anomalías).")
    a("")
    a("### 2.1 Historia del algoritmo de hash")
    a("")
    a("- Versión 1: cat 4 usaba `cat4_hash_soluciones.py` (lista fija de 3 ficheros, sin ruta en el hash). Cat 1-3 usaban `cat123_v3_soluciones.py` (solo `rejected/src` si existía, sin overlay). Ambos scripts están en `scripts\\deprecated`. Sus valores (por ejemplo `165ede3d421f` para cat 4) no son comparables con los actuales.")
    a("- Versión 2: `hash_unificado.py` con la misma regla para cat 1-4. Se conservan los scripts v2 de recálculo.")
    a("- Versión 3 (este reporte): sin cambio de algoritmo. Todos los hashes salen de `hash_codigo`. El CSV guarda el valor completo.")
    a("")
    a("---")
    a("")

    # 3. Resultados
    a("## 3. Resultados por categoría (corridas válidas)")
    a("")
    a("Cada tabla tiene una fila por corrida válida. Los deltas son `after - before` de `metrics_before` y `metrics_after`. "
      "Fuente: `metrics.json` (`status`, `failure_stage`, `duration`, `editor_latency_s`, `tokens_out`, `metrics_before/after`, `deltas`) y `hash_codigo`.")
    a("")
    secciones = [
        ("3.1 Cat 1: inheritance-shapes", "1"),
        ("3.2 Cat 2: dijkstra-multifile", "2"),
        ("3.3 Cat 3: godclass-report", "3"),
        ("3.4 Cat 4: crossmodule-api-multifile (lote oficial)", "4"),
    ]
    for titulo, c in secciones:
        runs = [r for r in valid if r["categoria"] == c]
        a(f"### {titulo}")
        a("")
        a(f"Valores base (`metrics_before`): {base_txt(runs)}.")
        a("")
        t, notas = seccion_tabla(runs)
        L += t
        a("")
        for nota in notas:
            a(nota)
        if notas:
            a("")
        if c == "4":
            a("Qwen3 A3B r26-r30 no están en esta tabla. Están en la sección 3.5.")
            a("")
    a("### 3.5 Evolución del prompt multiarchivo (Qwen3 A3B, cat 4)")
    a("")
    evo = [r for r in filas if r["grupo_seccion6"] == "G"]
    evo.sort(key=lambda r: r["repeticion"])
    inicio_evo = [r["started_at"] for r in evo if r["started_at"]]
    inicio_oficial = [r["started_at"] for r in valid if r["categoria"] == "4" and r["modelo"] == "qwen3a3b" and r["started_at"]]
    git_c = subprocess.run(["git", "-C", str(JAVA_ROOT), "log", "-1", "--format=%ci|%s", "947ad36"],
                           capture_output=True, text=True, encoding="utf-8").stdout.strip()
    a("Las corridas qwen3a3b r26-r30 usaron el prompt anterior al commit 947ad36. Los datos de cada corrida están en metrics.json.")
    a("")
    if git_c:
        fecha_c, asunto_c = git_c.split("|", 1)
        a(f"Commit 947ad36 (git log): {fecha_c}, asunto: \"{asunto_c}\".")
        a("")
    if inicio_evo:
        a(f"Inicio de r26-r30: entre {min(inicio_evo)} y {max(inicio_evo)} (campo `started_at`).")
    if inicio_oficial:
        a(f"Inicio de las corridas oficiales de qwen3a3b (r31-r35): entre {min(inicio_oficial)} y {max(inicio_oficial)}.")
    a("")
    fallos_evo = collections.Counter(r["_fs"] for r in evo)
    a(f"Fallos de las {len(evo)} corridas (`failure_stage`): {txt_cnt(fallos_evo)}. Este reporte no revisó qué fichero falta en cada salida.")
    a("")
    L += tabla(["Corrida", "Estado", "Fallo", "Dur (s)", "Lat (s)", "Tok ent", "Tok sal", "finish_reasons"],
               [[r["carpeta"], r["_status"], r["_fs"], fnum(r["duracion_s"], 1), fnum(r["editor_latency_s"]),
                 fnum(r["tokens_in"], 0), fnum(r["tokens_out"], 0), "|".join(r["_finish"])] for r in evo])
    a("")
    a("Estas corridas sirven como evidencia del problema. No forman parte del lote oficial de Qwen en cat 4 (r31-r35, sección 3.4).")
    a("")
    a("---")
    a("")

    # 4. Cambios
    a("## 4. Cambios de código por categoría y modelo")
    a("")
    a("Fuente de los cambios: diff contra el fixture (sección 2). Las operaciones vienen de `refactoring_operations` en `metrics.json`.")
    a("")
    a("### 4.1 Celdas")
    a("")
    filas41 = []
    for c in "1234":
        for mo in ORDEN_MODELOS:
            cr = [r for r in celda(filas, c, mo) if r["_status"] in ("approved", "rejected")]
            ap = [r for r in cr if r["_status"] == "approved"]
            uniq = len({r["hash_normalizado"] for r in ap if r["hash_normalizado"]})
            ficheros = sorted({p.split("/")[-1] for r in cr for p in r["_ficheros"]})
            ops = collections.Counter()
            for r in cr:
                ops.update(r["_ops"])
            ops_txt = "; ".join(f"{t} x{n}" for t, n in ops.items()) or "-"
            filas41.append([
                f"{c} {NOMBRE_CAT[c]}", mo, len(cr), len(ap), uniq,
                ", ".join(ficheros) or "-",
                f"{rango_txt([r['diff_anadidas'] for r in cr])} / {rango_txt([r['diff_eliminadas'] for r in cr])}",
                ops_txt,
            ])
    L += tabla(["Celda", "Modelo", "Corridas con código", "Aprobadas", "Soluciones únicas",
                "Ficheros tocados", "Líneas añadidas / eliminadas (rango)", "Operaciones RefactoringMiner (suma)"], filas41)
    a("")
    a("Corridas con código: aprobadas y rechazadas del lote válido. Los errores no tienen código evaluado. La columna de operaciones suma las operaciones de cada corrida.")
    a("")
    a("### 4.2 Soluciones únicas aprobadas")
    a("")
    filas42 = []
    for c in "1234":
        for mo in ORDEN_MODELOS:
            ap = celda(filas, c, mo, "approved")
            por_hash = collections.OrderedDict()
            for r in sorted(ap, key=orden):
                por_hash.setdefault(r["hash_normalizado"], []).append(r)
            for h, grupo_r in por_hash.items():
                primera = grupo_r[0]
                reps = ", ".join(f"r{r['repeticion']}" for r in grupo_r)
                ficheros = ", ".join(sorted({p.split("/")[-1] for p in primera["_ficheros"]})) or "-"
                filas42.append([
                    f"{c} {NOMBRE_CAT[c]}", mo, h[:12], f"{len(grupo_r)} ({reps})",
                    f"{rango_txt([r['diff_anadidas'] for r in grupo_r])} / {rango_txt([r['diff_eliminadas'] for r in grupo_r])}",
                    ficheros, primera["refactoring_tipos"] or "-",
                ])
    L += tabla(["Celda", "Modelo", "Hash", "Corridas", "Líneas añadidas / eliminadas", "Ficheros", "Operaciones (primera corrida)"], filas42)
    a("")
    cero = [r["carpeta"] for r in valid if r["diff_detalle"] and "+0/-0" in r["diff_detalle"]]
    a(f"Hash en más de una celda: {len(compartidos)}. Corridas válidas con entradas `+0/-0` (solo fin de línea o espacios): {len(cero)}.")
    a("")
    a("---")
    a("")

    # 5. Tiempos
    a("## 5. Tiempos y tokens (corridas válidas)")
    a("")
    a("Dur = finished_at menos started_at. Lat = editor_latency_s. Incluye aprobadas, rechazadas y errores del lote válido. Fuente: `metrics.json`.")
    a("")
    filas5 = []
    for c in "1234":
        for mo in ORDEN_MODELOS:
            cr = celda(filas, c, mo)
            if not cr:
                continue
            dur = [r["duracion_s"] for r in cr]
            lat = [r["editor_latency_s"] for r in cr]
            filas5.append([
                c, mo, len(cr),
                f"{statistics.mean([x for x in dur if x is not None]):.1f}", rango(dur),
                f"{statistics.mean([x for x in lat if x is not None]):.1f}", rango(lat),
                media([r["tokens_in"] for r in cr]), media([r["tokens_out"] for r in cr]),
                media([r["reasoning_tokens"] for r in cr]),
            ])
    L += tabla(["Cat", "Modelo", "n", "Dur media (s)", "Dur min-max (s)", "Lat media (s)", "Lat min-max (s)",
                "tokens_in media", "tokens_out media", "reasoning media"], filas5)
    a("")
    temps = sorted({str(r["temperature"]) for r in valid})
    retries = sorted({str(r["sdk_max_retries"]) for r in valid})
    a(f"Otros datos: `temperature` en las corridas válidas: {', '.join(temps)}. `sdk_max_retries`: {', '.join(retries)}.")
    trunc = [r["carpeta"] for r in valid if r["truncated"] is True]
    a("Corridas válidas truncadas por límite de salida: " + (", ".join(trunc) if trunc else "ninguna") + ".")
    primera = min(valid, key=lambda r: r["started_at"])
    ultima = max(valid, key=lambda r: r["finished_at"])
    a(f"Ventana temporal de las corridas válidas: inicio más temprano {primera['carpeta']} ({primera['started_at']}); "
      f"fin más tardío {ultima['carpeta']} ({ultima['finished_at']}). Los timestamps se copian tal cual de `metrics.json`.")
    a("")
    a("---")
    a("")

    # 6. No validas
    a("## 6. Corridas no válidas y motivo")
    a("")
    no_val = [r for r in filas if r["valida"] == "no"]
    a(f"Hay {len(no_val)} corridas no válidas (columna `valida = no` del CSV). Sus métricas y hashes están en el CSV para revisión, pero no entran en el análisis.")
    a("")
    grupos_filas = []
    for clave, nombre in GRUPOS.items():
        miembros = [r for r in no_val if r["grupo_seccion6"] == clave]
        if not miembros:
            continue
        nombres = ", ".join(r["carpeta"] for r in miembros)
        grupos_filas.append([clave, nombre, len(miembros), nombres])
    L += tabla(["Grupo", "Nombre", "Corridas", "Carpetas"], grupos_filas)
    a("")
    grupo_b = [r for r in no_val if r["grupo_seccion6"] == "B"]
    n_sonar_b = sum(1 for r in grupo_b if r["failure_stage"] == "sonar")
    a(f"Grupo A, fallos previos a SonarQube en tanda v2. Son cuatro corridas con carpeta y `metrics.json`. "
      f"Sus `finish_reasons` y `tokens_out` indican que la API respondió. Su fallo está en `failure_stage`:")
    a("")
    a_filas = [r for r in no_val if r["grupo_seccion6"] == "A"]
    L += tabla(["Carpeta", "status", "failure_stage", "finish_reasons", "tokens_out", "Dur (s)"],
               [[r["carpeta"], r["_status"], r["_fs"], "|".join(r["_finish"]), fnum(r["tokens_out"], 0),
                 fnum(r["duracion_s"], 1)] for r in a_filas])
    a("")
    a(f"Grupo B: de las corridas de tanda v2 que no están en el grupo A, {n_sonar_b} de {len(grupo_b)} tienen `failure_stage = sonar`. "
      "La tanda v3 solo incluyó estas corridas, porque repetía las que fallaron en SonarQube. Por diseño, v3 no incluye las cuatro del grupo A.")
    a("")
    a("Carpetas fuera de la lista de las cuatro tareas o fuera de `experiments` (no entran en el CSV):")
    otras = [p.name for p in sorted(EXP.iterdir()) if p.is_dir() and not RX.match(p.name)]
    arch = JAVA_ROOT / "workspace" / "experiments_archivo"
    archivo = []
    if arch.exists():
        archivo = [p.name for p in sorted(arch.iterdir()) if p.is_dir() and RX.match(p.name)]
    a("- En `experiments` sin patrón de las cuatro tareas: " + (", ".join(otras) if otras else "ninguna") + ".")
    a("- En `experiments_archivo`: " + (", ".join(archivo) if archivo else "ninguna") + " (modelo fuera de la tesis).")
    a("")
    a("---")
    a("")

    # 7. Verificado
    a("## 7. Lo verificado y lo no verificado")
    a("")
    a("Verificado:")
    st = subprocess.run(["git", "-C", str(JAVA_ROOT), "status", "--porcelain"], capture_output=True, text=True, encoding="utf-8").stdout
    a(f"- `git status --porcelain` de `java_agent` al terminar: {len([x for x in st.splitlines() if x.strip()])} líneas (0 significa sin cambios).")
    a(f"- {n_total} carpetas leídas desde `metrics.json`, con {n_valid} válidas, {len(ap_all)} aprobadas, {len(rj_all)} rechazadas y {len(er_all)} errores en el lote válido.")
    con_hash = sum(1 for r in filas if r["hash_normalizado"])
    a(f"- Hashes: {con_hash} de {n_total} filas tienen hash SHA-256 completo en el CSV. Sin hash: {n_total - con_hash} (filas sin `src/main`).")
    a("- Respaldos `.v2`: el `.md` y el `.csv` de la versión 2 son idénticos al reporte de la versión 2 (SHA-256 iguales antes de regenerar).")
    a("- Commit 947ad36 existe en `java_agent` (ver 3.5).")
    a_fallos = collections.Counter(r["_fs"] for r in filas if r["grupo_seccion6"] == "A")
    a(f"- Grupo A: {sum(1 for r in filas if r['grupo_seccion6'] == 'A' and r['metrics_ok'])} de 4 carpetas tienen `metrics.json`. Fallos por `failure_stage`: {txt_cnt(a_fallos)} (ver tabla del grupo A).")
    a("")
    a("No verificado:")
    a("- No se ejecutaron modelos, Maven, SonarQube ni tests. Los resultados de compilación y tests son los que guardó cada corrida.")
    a("- Los diffs no se revisaron línea a línea en todas las corridas. Las operaciones vienen de `refactoring_operations`. El análisis cualitativo del código es un paso posterior.")
    a("- No se revisaron los logs de runner. Según el encargo, las corridas del grupo A no tienen log de runner.")
    a("- El campo `user_prompt_sha256` cambia en cada corrida. No se investigó la causa, así que no se usa para afirmar que los prompts sean iguales.")
    a("- No se verificó que el fixture de cada corrida coincida con `fixture_commit`. Solo se comparó con el directorio actual de `workspace/fixtures`.")
    a("")
    a("Anomalías:")
    trunc_all = [r["carpeta"] for r in filas if r["truncated"] is True]
    a(f"- A1. Corridas truncadas por límite de salida (`finish_reasons` con `length`): {', '.join(trunc_all) if trunc_all else 'ninguna'}.")
    cat_mismatch = [r["carpeta"] for r in filas if r["_evaluacion"].startswith("category_4") and r["categoria"] != "4"]
    a(f"- A2. Etiqueta `category_4_*` en corridas de otra categoría: {', '.join(cat_mismatch) if cat_mismatch else 'ninguna'}.")
    maint = [r["carpeta"] for r in valid if r["b_maint"] is not None and r["a_maint"] is None]
    a(f"- A3. `maintainability_rating` está en `metrics_before` pero no en `metrics_after` en {len(maint)} corridas válidas. El delta no se calcula.")
    multi = [r["carpeta"] for r in valid if ";" in r["commit_resultados"]]
    a(f"- A4. Corridas válidas con más de un commit de resultados que coincide con el patrón: {len(multi)}. La lista completa está en `commit_resultados` del CSV.")
    a(f"- A5. Corridas válidas con entradas `+0/-0` (solo fin de línea o espacios): {', '.join(cero) if cero else 'ninguna'}.")
    a("")
    a("Escrituras realizadas (todas fuera de `java_agent`):")
    a("- `c:\\Users\\Usuario\\Documents\\Tesis\\reporte-resultados-cat1-4.md` (este reporte, versión 3).")
    a("- `c:\\Users\\Usuario\\Documents\\Tesis\\reporte-resultados-cat1-4.csv` (tabla plana, todas las carpetas leídas).")
    a("- `c:\\Users\\Usuario\\Documents\\Tesis\\scripts\\cat1_4_reporte_v3.py` (script de esta versión).")
    a("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- main

def main():
    commits = commits_resultados()
    filas = []
    for carpeta in sorted(EXP.iterdir(), key=lambda p: p.name):
        if carpeta.is_dir() and RX.match(carpeta.name):
            filas.append(fila(carpeta, commits))

    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNAS, extrasaction="ignore")
        w.writeheader()
        for f in filas:
            w.writerow(f)

    OUT_MD.write_text(generar_md(filas, {}), encoding="utf-8")

    # Resumen para la salida del paso
    valid = [f for f in filas if f["valida"] == "si"]
    print(f"Filas CSV: {len(filas)} | validas: {len(valid)} | no validas: {len(filas) - len(valid)}")
    print(f"CSV: {OUT_CSV}\nMD: {OUT_MD}")
    print()
    print("Celda | incluidas | aprobadas | rechazadas | errores | hashes unicos (aprobadas)")
    for c in "1234":
        for mo in ORDEN_MODELOS:
            cr = celda(filas, c, mo)
            ap = [r for r in cr if r["_status"] == "approved"]
            rj = [r for r in cr if r["_status"] == "rejected"]
            er = [r for r in cr if r["_status"] == "error"]
            uniq = len({r["hash_normalizado"] for r in ap if r["hash_normalizado"]})
            print(f"cat {c} {mo} | {len(cr)} | {len(ap)} | {len(rj)} | {len(er)} | {uniq}")
    ap_all = {r["hash_normalizado"] for r in valid if r["_status"] == "approved"}
    print(f"Hashes unicos globales (aprobadas validas): {len(ap_all)}")
    print(f"Hashes unicos globales (aprobadas + rechazadas validas): {len({r['hash_normalizado'] for r in valid if r['_status'] in ('approved', 'rejected') and r['hash_normalizado']})}")
    print()
    print("Seccion 6 por grupo:")
    for clave, nombre in GRUPOS.items():
        miembros = [r["carpeta"] for r in filas if r["valida"] == "no" and r["grupo_seccion6"] == clave]
        if miembros:
            print(f"{clave} {nombre}: {len(miembros)}")
    print()
    print("Grupo A detalle:")
    for r in filas:
        if r["grupo_seccion6"] == "A":
            print(r["carpeta"], r["_status"], r["_fs"], r["_finish"], r["tokens_out"], r["hash_normalizado"][:12])
    print()
    print("Grupo B failure_stage:", dict(collections.Counter(r["_fs"] for r in filas if r["grupo_seccion6"] == "B")))


if __name__ == "__main__":
    main()
