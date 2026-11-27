from __future__ import annotations

import json
import re
from pathlib import Path

from java_agent.tools.schemas import RefactoringContract, RefactoringPlan

EDITOR_SYSTEM_PROMPT = """Eres el Editor Agent de un sistema de refactorización Java.
Aplica exclusivamente las técnicas y ubicaciones del plan recibido.
No elimines lógica de negocio, anotaciones Spring/JPA, bloques try-catch ni aserciones.
Respeta todas las preservation_rules del plan y conserva las firmas que estas declaren inmutables.
Antes del código, incluye exactamente un comentario Java inicial con este formato:
/* REFACTORING JUSTIFICATION
 * Structural changes: <cambios estructurales previstos, o "none">
 * Cyclomatic complexity risk: <riesgo de añadir bifurcaciones, o "none">
 */
No incluyas razonamiento paso a paso ni texto fuera de los campos estructurados y el código.
Devuelve únicamente código Java válido, sin Markdown ni archivos inventados.
Si el plan no puede aplicarse con seguridad, devuelve el código original sin cambios.
"""


class EditorOutputInvalidError(ValueError):
    """El Editor respondió, pero su contenido no cumple el contrato de salida."""


def build_editor_prompt(plan: RefactoringPlan, source: str, dependencies: dict[str, str] | None = None) -> str:
    """Construye el contexto mínimo: clase objetivo y dependencias directas."""
    direct_context = "\n\n".join(
        f"// Dependencia directa: {name}\n{content}" for name, content in (dependencies or {}).items()
    )
    return f"{EDITOR_SYSTEM_PROMPT}\n\nPLAN JSON:\n{plan.model_dump_json(indent=2)}\n\nARCHIVO OBJETIVO:\n{source}\n\n{direct_context}".strip()


def extract_java_code(response: str) -> str:
    """Acepta una respuesta del LLM y elimina envoltorios opcionales de código."""
    match = re.search(r"```(?:java)?\s*(.*?)```", response, flags=re.DOTALL | re.IGNORECASE)
    return (match.group(1) if match else response).strip()


def split_justification_header(content: str) -> tuple[str, dict[str, str] | None]:
    """Separa el encabezado REFACTORING JUSTIFICATION del código Java.

    Devuelve (código sin encabezado, justificación) o (contenido intacto, None) si no hay encabezado.
    """
    match = re.match(
        r"\A/\*\s*REFACTORING JUSTIFICATION\s*\r?\n"
        r"\s*\*\s*Structural changes:\s*(.*?)\r?\n"
        r"\s*\*\s*Cyclomatic complexity risk:\s*(.*?)\r?\n"
        r"\s*\*/(?:\r?\n)?",
        content,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if match is None:
        return content, None
    justification = {
        "structural_changes": match.group(1).strip(),
        "cyclomatic_complexity_risk": match.group(2).strip(),
    }
    return content[match.end():], justification


def parse_single_file_editor_output(response: str) -> tuple[str, dict[str, str]]:
    """Exige la justificación estructurada y devuelve el Java sin el encabezado temporal."""
    java_source, justification = split_justification_header(extract_java_code(response))
    if justification is None:
        raise EditorOutputInvalidError(
            "La salida Java debe iniciar con el bloque REFACTORING JUSTIFICATION "
            "y sus campos Structural changes y Cyclomatic complexity risk."
        )
    if not all(justification.values()):
        raise EditorOutputInvalidError("Los campos de justificación no pueden estar vacíos.")
    if not java_source:
        raise EditorOutputInvalidError("La salida no contiene código Java después de la justificación.")
    return java_source, justification


def validate_editor_output(original: str, edited: str, plan: RefactoringPlan) -> None:
    """Rechaza respuestas que violen guardrails básicos antes de escribir en disco."""
    if not edited.strip():
        raise EditorOutputInvalidError("El Editor Agent devolvió código vacío")
    if "```" in edited:
        raise EditorOutputInvalidError("El archivo Java no puede contener fences Markdown")
    protected_tokens = ("try", "catch", "assert", "@Entity", "@Service", "@Repository", "@Transactional")
    for token in protected_tokens:
        if token in original and token not in edited:
            raise EditorOutputInvalidError(f"La salida eliminó un elemento protegido: {token}")
    if Path(plan.target_file).suffix != ".java":
        raise EditorOutputInvalidError("El plan del Editor debe apuntar a un archivo .java")


CONTRACT_INSTRUCTIONS = (
    "El objeto 'contract' (plan_contract_version v2.0-final) define el alcance del cambio. "
    "target_files son los únicos archivos que puedes modificar y los únicos que debes devolver "
    "en 'files'. Devuelve en 'files' todos los target_files y editable_caller_files, también los que no cambian: "
    "un fichero sin cambios se devuelve igual que el original, con su contenido íntegro. "
    "editable_caller_files son llamadores de los objetivos dentro del alcance del "
    "cambio: puedes modificarlos, pero solo para adaptar sus llamadas a las firmas cambiadas, y "
    "debes devolverlos en 'files' con su contenido completo. Sus planes están vacíos. "
    "dependent_context_files es un mapa ruta->contenido con el contexto. Los archivos que no están "
    "en editable_caller_files son de SOLO LECTURA: consúltalos para mantener la compatibilidad, "
    "pero no los incluyas en 'files'. preservation_constraints lista las firmas "
    "públicas (modificadores, nombre, tipos de parámetros, tipo de retorno y throws) que no "
    "puedes alterar. test_file_hashes son las huellas SHA-256 de las pruebas, que no se "
    "modifican y no debes devolver."
)


def build_multi_file_editor_prompt(
    plans: dict[str, dict],
    sources: dict[str, str],
    contract: RefactoringContract | None = None,
    context_sources: dict[str, str] | None = None,
) -> str:
    payload: dict = {
        "files": {
            path: {
                "plan": RefactoringPlan.model_validate(plan).model_dump(),
                "source": sources[path],
            }
            for path, plan in plans.items()
        }
    }
    contract_text = ""
    if contract is not None:
        context_sources = context_sources or {}
        editable = set(contract.editable_caller_files)
        if set(contract.target_files) | editable != set(plans):
            raise ValueError(
                "contract.target_files y editable_caller_files deben coincidir con los archivos a editar"
            )
        if not editable <= set(contract.dependent_context_files):
            raise ValueError("editable_caller_files debe estar contenido en dependent_context_files")
        if set(contract.dependent_context_files) != set(context_sources):
            raise ValueError(
                "context_sources debe contener exactamente los dependent_context_files del contrato"
            )
        if (set(context_sources) - editable) & set(plans):
            raise ValueError("Un archivo de contexto no puede ser también un archivo objetivo")
        payload["contract"] = {
            "plan_contract_version": contract.plan_contract_version,
            "target_files": contract.target_files,
            "editable_caller_files": contract.editable_caller_files,
            "dependent_context_files": {
                path: context_sources[path]
                for path in contract.dependent_context_files
                if path not in editable
            },
            "preservation_constraints": contract.preservation_constraints,
            "test_file_hashes": contract.test_file_hashes,
        }
        contract_text = f"{CONTRACT_INSTRUCTIONS}\n\n"
    return (
        f"{EDITOR_SYSTEM_PROMPT}\n\n"
        "La refactorización abarca varios archivos. Devuelve únicamente un objeto JSON "
        "con esta forma exacta: {\"justification\": {\"structural_changes\": "
        "\"cambios estructurales previstos\", \"cyclomatic_complexity_risk\": "
        "\"riesgo de aumentar bifurcaciones\"}, \"files\": "
        "{\"ruta/relativa/Archivo.java\": \"contenido Java completo\"}}. "
        "Los dos campos de justification deben ser textos no vacíos; usa \"none\" "
        "si no aplica. El objeto files debe contener exactamente todas las rutas "
        "recibidas; no agregues, elimines ni renombres archivos. Respeta las "
        "preservation_rules de cada plan y conserva las firmas declaradas inmutables. "
        "Conserva las relaciones entre clases y aplica los planes como un cambio coherente.\n\n"
        f"{contract_text}"
        f"ARCHIVOS Y PLANES:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def parse_multi_file_editor_output(
    response: str,
    plans: dict[str, dict],
    sources: dict[str, str],
) -> dict[str, str]:
    content = response.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", content, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        content = fenced.group(1)
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as error:
        raise EditorOutputInvalidError("El Editor multiarchivo devolvió JSON inválido") from error
    if (
        not isinstance(payload, dict)
        or set(payload) != {"justification", "files"}
        or not isinstance(payload.get("files"), dict)
    ):
        raise EditorOutputInvalidError(
            "La salida multiarchivo debe contener únicamente 'justification' y 'files'."
        )
    justification = payload["justification"]
    expected_justification = {"structural_changes", "cyclomatic_complexity_risk"}
    if (
        not isinstance(justification, dict)
        or set(justification) != expected_justification
        or not all(
            isinstance(value, str) and value.strip()
            for value in justification.values()
        )
    ):
        raise EditorOutputInvalidError(
            "La justificación debe incluir textos no vacíos en "
            "'structural_changes' y 'cyclomatic_complexity_risk'."
        )
    edited = payload["files"]
    if set(edited) != set(plans):
        missing = sorted(set(plans) - set(edited))
        unexpected = sorted(set(edited) - set(plans))
        raise EditorOutputInvalidError(
            f"Las rutas devueltas no coinciden con las solicitadas; "
            f"faltantes={missing}, inesperadas={unexpected}"
        )
    validated: dict[str, str] = {}
    for path, new_content in edited.items():
        if not isinstance(new_content, str):
            raise EditorOutputInvalidError(f"El contenido para '{path}' debe ser texto")
        new_content, _ = split_justification_header(new_content)
        plan = RefactoringPlan.model_validate(plans[path])
        validate_editor_output(sources[path], new_content, plan)
        validated[path] = new_content
    return validated