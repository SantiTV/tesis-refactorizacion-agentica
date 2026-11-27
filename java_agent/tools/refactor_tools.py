from pathlib import Path

from java_agent.core.analysis import JavaStaticAnalyzer
from java_agent.core.refactor import PatchApplier
from java_agent.core.refactor.editor import build_editor_prompt
from java_agent.tools.schemas import RefactoringPlan


def propose_refactor(path: str, goal: str) -> dict:
    analysis = JavaStaticAnalyzer().analyze(path)
    return {"path": str(Path(path)), "goal": goal, "analysis": analysis.to_dict(), "status": "proposal_only"}


def apply_refactor(path: str, new_content: str) -> dict:
    target = Path(path).resolve()
    project_root = next(
        (parent for parent in (target.parent, *target.parents) if (parent / "pom.xml").is_file()),
        target.parent,
    )
    backup = PatchApplier().apply_text(target, new_content, project_root)
    return {"path": str(Path(path)), "backup": str(backup), "status": "applied"}


def editor_prompt(plan: dict, source: str, dependencies: dict[str, str] | None = None) -> str:
    return build_editor_prompt(RefactoringPlan.model_validate(plan), source, dependencies)
