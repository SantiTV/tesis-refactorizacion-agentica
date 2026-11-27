from java_agent.core.verify import CompilerCheck, TestRunner
from java_agent.core.verify.quality_gate import VerificationPipeline


def compile_project(project_root: str) -> dict:
    return _result_dict(CompilerCheck().run(project_root))


def run_tests(project_root: str) -> dict:
    return _result_dict(TestRunner().run(project_root))


def verify_refactoring(project_root: str, before_metrics: dict, project_key: str | None = None) -> dict:
    key = project_key or project_root.replace("\\", ":").replace("/", ":")
    return VerificationPipeline().run(project_root, key, before_metrics).model_dump()


def _result_dict(result) -> dict:
    return {"success": result.success, "command": result.command, "output": result.output, "return_code": result.return_code}
