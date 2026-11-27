from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class JavaAnalysis:
    path: str
    lines: int
    classes: int
    methods: int
    fields: int
    imports: int
    cyclomatic_complexity: int
    code_smells: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


class JavaStaticAnalyzer:
    """Analizador heurístico, sin dependencias de LLM ni de un parser externo."""

    _method_pattern = re.compile(r"\b(?:public|private|protected|static|final|synchronized|abstract|native|\s)+[\w<>\[\], ?]+\s+\w+\s*\([^;{}]*\)\s*(?:throws [^{]+)?\{")

    def analyze(self, path: str | Path, content: str | None = None) -> JavaAnalysis:
        file_path = Path(path)
        source = file_path.read_text(encoding="utf-8") if content is None else content
        code = self._without_comments(source)
        methods = len(self._method_pattern.findall(code))
        complexity = 1 + len(re.findall(r"\b(if|for|while|case|catch)\b|&&|\|\|", code))
        smells: list[str] = []
        if len(source.splitlines()) > 300:
            smells.append("large_class")
        if methods > 20:
            smells.append("too_many_methods")
        if re.search(r"\bSystem\.out\.println\s*\(", code):
            smells.append("console_output")
        if re.search(r"\b(?:TODO|FIXME)\b", source, re.IGNORECASE):
            smells.append("todo_comment")
        if re.search(r"catch\s*\([^)]*Exception[^)]*\)\s*\{\s*\}", code):
            smells.append("empty_catch")
        return JavaAnalysis(
            path=str(file_path),
            lines=len(source.splitlines()),
            classes=len(re.findall(r"\b(?:class|interface|enum|record)\s+\w+", code)),
            methods=methods,
            fields=len(re.findall(r"\b(?:private|protected|public)\s+[\w<>\[\], ?]+\s+\w+\s*(?:=|;)", code)),
            imports=len(re.findall(r"^\s*import\s+[^;]+;", code, re.MULTILINE)),
            cyclomatic_complexity=complexity,
            code_smells=smells,
        )

    @staticmethod
    def _without_comments(source: str) -> str:
        return re.sub(r"//.*?$|/\*.*?\*/", "", source, flags=re.MULTILINE | re.DOTALL)
