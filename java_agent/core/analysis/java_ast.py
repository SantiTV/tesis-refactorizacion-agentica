"""Análisis estructural de código Java con tree-sitter.

Extrae firmas públicas exactas, relaciones de herencia, campos públicos mutables y la
cohesión LCOM4 por clase. No usa expresiones regulares sobre el código fuente: todo se
deriva del AST. Los beans (POJO/DTO) quedan excluidos del cálculo de LCOM4.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

_MODIFIER_KEYWORDS = frozenset({
    "public", "protected", "private", "static", "final", "abstract", "default",
    "sealed", "non-sealed", "strictfp", "synchronized", "native", "transient", "volatile",
})
_TYPE_DECLARATIONS = {
    "class_declaration": "class",
    "interface_declaration": "interface",
    "enum_declaration": "enum",
    "record_declaration": "record",
    "annotation_type_declaration": "@interface",
}
_ACCESSOR_NAME = re.compile(r"^(get|is|set)[A-Z0-9_]")


class JavaAstUnavailableError(RuntimeError):
    """tree-sitter o su gramática Java no están disponibles en el entorno."""


@dataclass(frozen=True)
class AstTypeInfo:
    qualified_name: str
    kind: str
    visibility: str
    signature: str
    superclass: str | None
    interfaces: tuple[str, ...]
    is_abstract: bool
    member_signatures: tuple[str, ...]
    public_mutable_fields: tuple[str, ...]
    instance_field_count: int
    lcom4: int | None
    is_bean: bool


@dataclass(frozen=True)
class AstAnalysis:
    package: str | None
    types: tuple[AstTypeInfo, ...]
    has_syntax_errors: bool

    @property
    def public_signatures(self) -> list[str]:
        """Firmas de tipos y miembros públicos/protegidos, en orden de aparición."""
        signatures: list[str] = []
        for info in self.types:
            if info.visibility in {"public", "protected"}:
                signatures.append(info.signature)
            signatures.extend(info.member_signatures)
        return signatures

    @property
    def lcom4_by_type(self) -> dict[str, int | None]:
        return {info.qualified_name: info.lcom4 for info in self.types}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@lru_cache(maxsize=1)
def _load_parser() -> Any:
    try:
        import tree_sitter_java
        from tree_sitter import Language, Parser
    except ImportError as error:  # pragma: no cover - depende del entorno
        raise JavaAstUnavailableError(
            "El análisis AST requiere 'tree-sitter' y 'tree-sitter-java'. "
            "Instálalos con: python -m pip install -r java_agent/requirements.txt "
            "(o: python -m pip install tree-sitter tree-sitter-java)."
        ) from error
    return Parser(Language(tree_sitter_java.language()))


def analyze_source(source: str) -> AstAnalysis:
    """Analiza el texto de un archivo Java."""
    tree = _load_parser().parse(source.encode("utf-8"))
    root = tree.root_node
    package = _package_name(root)
    types: list[AstTypeInfo] = []
    for node in root.named_children:
        if node.type in _TYPE_DECLARATIONS:
            _collect_type(node, package, types, outer_is_interface=False)
    return AstAnalysis(
        package=package,
        types=tuple(types),
        has_syntax_errors=bool(root.has_error),
    )


def analyze_file(path: str | Path) -> AstAnalysis:
    return analyze_source(Path(path).read_text(encoding="utf-8"))


def method_name_at_line(source: str, line: int) -> str | None:
    """Nombre del método declarado más internamente en la línea (1-based), si la hay."""
    root = _load_parser().parse(source.encode("utf-8")).root_node
    row = line - 1
    candidates = [
        node
        for node in _iter(root)
        if node.type == "method_declaration" and node.start_point[0] <= row <= node.end_point[0]
    ]
    if not candidates:
        return None
    innermost = min(candidates, key=lambda node: node.end_point[0] - node.start_point[0])
    name = innermost.child_by_field_name("name")
    return _text(name) if name is not None else None


def public_signatures(source: str) -> list[str]:
    return analyze_source(source).public_signatures


def compute_lcom4(source: str) -> dict[str, int | None]:
    return analyze_source(source).lcom4_by_type


# ---------------------------------------------------------------------------
# Utilidades de AST
# ---------------------------------------------------------------------------

def _text(node: Any) -> str:
    return node.text.decode("utf-8", errors="replace")


def _compact(node: Any) -> str:
    return re.sub(r"\s+", "", _text(node))


def _same(first: Any, second: Any) -> bool:
    return (
        second is not None
        and first.start_byte == second.start_byte
        and first.end_byte == second.end_byte
        and first.type == second.type
    )


def _iter(node: Any) -> Iterator[Any]:
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


def _package_name(root: Any) -> str | None:
    for node in root.named_children:
        if node.type == "package_declaration":
            for child in node.named_children:
                if child.type in {"scoped_identifier", "identifier"}:
                    return _text(child)
    return None


def _modifiers(node: Any) -> list[str]:
    for child in node.children:
        if child.type == "modifiers":
            return [item.type for item in child.children if item.type in _MODIFIER_KEYWORDS]
    return []


def _visibility(modifiers: list[str], in_interface: bool) -> str:
    for visibility in ("public", "protected", "private"):
        if visibility in modifiers:
            return visibility
    return "public" if in_interface else "package"


def _members(body: Any) -> list[Any]:
    if body is None:
        return []
    if body.type == "enum_body":
        declarations = next(
            (child for child in body.children if child.type == "enum_body_declarations"),
            None,
        )
        return list(declarations.named_children) if declarations is not None else []
    return list(body.named_children)


def _type_names(node: Any | None) -> list[str]:
    """Nombres de tipo de un nodo super_interfaces / extends_interfaces / superclass."""
    if node is None:
        return []
    names: list[str] = []
    for child in _iter(node):
        if child.type == "type_list":
            names.extend(_compact(item) for item in child.named_children)
            return names
    for child in node.named_children:
        names.append(_compact(child))
    return names


def _parameter_types(parameters: Any | None) -> list[str]:
    if parameters is None:
        return []
    result: list[str] = []
    for parameter in parameters.named_children:
        if parameter.type == "formal_parameter":
            type_node = parameter.child_by_field_name("type")
            if type_node is None:
                continue
            text = _compact(type_node)
            dimensions = parameter.child_by_field_name("dimensions")
            if dimensions is not None:
                text += _compact(dimensions)
            result.append(text)
        elif parameter.type == "spread_parameter":
            type_node = next(
                (
                    child
                    for child in parameter.named_children
                    if child.type not in {"modifiers", "variable_declarator"}
                ),
                None,
            )
            if type_node is not None:
                result.append(_compact(type_node) + "...")
    return result


def _parameter_names(parameters: Any | None) -> set[str]:
    names: set[str] = set()
    if parameters is None:
        return names
    for parameter in parameters.named_children:
        name = parameter.child_by_field_name("name")
        if name is not None:
            names.add(_text(name))
            continue
        for child in parameter.named_children:
            if child.type == "variable_declarator":
                declared = child.child_by_field_name("name")
                if declared is not None:
                    names.add(_text(declared))
    return names


def _join(parts: list[str]) -> str:
    return " ".join(part for part in parts if part)


# ---------------------------------------------------------------------------
# Recolección por tipo
# ---------------------------------------------------------------------------

def _collect_type(
    node: Any,
    prefix: str | None,
    output: list[AstTypeInfo],
    outer_is_interface: bool,
) -> None:
    kind = _TYPE_DECLARATIONS[node.type]
    name_node = node.child_by_field_name("name")
    if name_node is None:
        return
    qualified = f"{prefix}.{_text(name_node)}" if prefix else _text(name_node)
    modifiers = _modifiers(node)
    is_interface = kind in {"interface", "@interface"}
    if outer_is_interface and "public" not in modifiers:
        modifiers = ["public", *modifiers]

    superclass_node = node.child_by_field_name("superclass")
    superclass = None
    if superclass_node is not None:
        names = _type_names(superclass_node)
        superclass = names[0] if names else None
    interface_nodes = [node.child_by_field_name("interfaces")]
    interface_nodes.extend(child for child in node.children if child.type == "extends_interfaces")
    interfaces: list[str] = []
    for interface_node in interface_nodes:
        interfaces.extend(_type_names(interface_node))

    header = _join([
        " ".join(modifiers),
        kind,
        qualified,
        f"extends {superclass}" if superclass else "",
        (
            ("extends " if is_interface else "implements ") + ",".join(interfaces)
            if interfaces
            else ""
        ),
    ])
    body = node.child_by_field_name("body")
    members = _members(body)

    member_signatures: list[str] = []
    public_mutable_fields: list[str] = []
    instance_fields: list[str] = []
    all_fields_private = True
    nested: list[Any] = []

    for member in members:
        if member.type in _TYPE_DECLARATIONS:
            nested.append(member)
            continue
        member_modifiers = _modifiers(member)
        visibility = _visibility(member_modifiers, is_interface)
        if member.type == "field_declaration":
            declarators = member.children_by_field_name("declarator")
            names = [
                _text(declarator.child_by_field_name("name"))
                for declarator in declarators
                if declarator.child_by_field_name("name") is not None
            ]
            if "static" not in member_modifiers and not is_interface:
                instance_fields.extend(names)
            if visibility != "private":
                all_fields_private = False
            if (
                visibility == "public"
                and not is_interface
                and "final" not in member_modifiers
            ):
                public_mutable_fields.extend(f"{qualified}#{field}" for field in names)
        elif member.type in {"method_declaration", "constructor_declaration"}:
            if visibility not in {"public", "protected"}:
                continue
            member_signatures.append(_member_signature(qualified, member, member_modifiers))

    nested_prefix = qualified
    lcom4: int | None = None
    is_bean = False
    if kind == "class":
        is_bean = _is_bean(members, instance_fields, all_fields_private, bool(nested))
        if not is_bean:
            lcom4 = _lcom4(members, set(instance_fields))

    output.append(AstTypeInfo(
        qualified_name=qualified,
        kind=kind,
        visibility=_visibility(modifiers, False),
        signature=header,
        superclass=superclass,
        interfaces=tuple(interfaces),
        is_abstract=("abstract" in modifiers) or is_interface,
        member_signatures=tuple(member_signatures),
        public_mutable_fields=tuple(public_mutable_fields),
        instance_field_count=len(instance_fields),
        lcom4=lcom4,
        is_bean=is_bean,
    ))
    for nested_node in nested:
        _collect_type(nested_node, nested_prefix, output, outer_is_interface=is_interface)


def _member_signature(owner: str, node: Any, modifiers: list[str]) -> str:
    parameters = _parameter_types(node.child_by_field_name("parameters"))
    type_parameters = node.child_by_field_name("type_parameters")
    throws = next((child for child in node.children if child.type == "throws"), None)
    throws_text = (
        "throws " + ",".join(_compact(item) for item in throws.named_children)
        if throws is not None
        else ""
    )
    if node.type == "constructor_declaration":
        name = "<init>"
        returns = ""
    else:
        name_node = node.child_by_field_name("name")
        name = _text(name_node) if name_node is not None else "?"
        return_type = node.child_by_field_name("type")
        returns = _compact(return_type) if return_type is not None else "void"
    head = _join([
        " ".join(modifiers),
        _compact(type_parameters) if type_parameters is not None else "",
    ])
    signature = f"{owner}#{name}({','.join(parameters)})"
    if returns:
        signature += f": {returns}"
    return _join([head, signature, throws_text])


# ---------------------------------------------------------------------------
# Beans y LCOM4
# ---------------------------------------------------------------------------

def _is_trivial_accessor(method: Any) -> bool:
    name_node = method.child_by_field_name("name")
    body = method.child_by_field_name("body")
    if name_node is None or body is None or not _ACCESSOR_NAME.match(_text(name_node)):
        return False
    statements = body.named_children
    if len(statements) != 1:
        return False
    statement = statements[0]
    if _text(name_node).startswith("set"):
        return statement.type == "expression_statement" and any(
            child.type == "assignment_expression" for child in statement.named_children
        )
    return statement.type == "return_statement"


def _is_trivial_constructor(constructor: Any) -> bool:
    body = constructor.child_by_field_name("body")
    if body is None:
        return False
    for statement in body.named_children:
        if statement.type != "expression_statement":
            return False
        if not any(child.type == "assignment_expression" for child in statement.named_children):
            return False
    return True


def _is_bean(
    members: list[Any],
    instance_fields: list[str],
    all_fields_private: bool,
    has_nested_types: bool,
) -> bool:
    """Clase con solo atributos privados y accesores get/set/is triviales."""
    if not instance_fields or not all_fields_private or has_nested_types:
        return False
    for member in members:
        if member.type == "field_declaration":
            continue
        if member.type == "constructor_declaration":
            if not _is_trivial_constructor(member):
                return False
            continue
        if member.type == "method_declaration":
            if not _is_trivial_accessor(member):
                return False
            continue
        if member.type in {"block", "static_initializer"}:
            return False
    return True


def _shadowed_names(method: Any) -> set[str]:
    names = _parameter_names(method.child_by_field_name("parameters"))
    body = method.child_by_field_name("body")
    for node in _iter(body):
        if node.type in {"variable_declarator", "catch_formal_parameter", "resource"}:
            declared = node.child_by_field_name("name")
            if declared is not None:
                names.add(_text(declared))
        elif node.type == "enhanced_for_statement":
            declared = node.child_by_field_name("name")
            if declared is not None:
                names.add(_text(declared))
        elif node.type == "inferred_parameters":
            names.update(_text(child) for child in node.named_children)
        elif node.type == "lambda_expression":
            parameters = node.child_by_field_name("parameters")
            if parameters is not None and parameters.type == "identifier":
                names.add(_text(parameters))
            elif parameters is not None and parameters.type == "formal_parameters":
                names.update(_parameter_names(parameters))
    return names


def _field_uses(method: Any, fields: set[str]) -> set[str]:
    shadowed = _shadowed_names(method)
    used: set[str] = set()
    for node in _iter(method.child_by_field_name("body")):
        if node.type != "identifier":
            continue
        name = _text(node)
        if name not in fields:
            continue
        parent = node.parent
        if parent is None:
            continue
        if parent.type == "field_access" and _same(node, parent.child_by_field_name("field")):
            target = parent.child_by_field_name("object")
            if target is not None and target.type == "this":
                used.add(name)
            continue
        if parent.type == "method_invocation" and _same(node, parent.child_by_field_name("name")):
            continue
        if parent.type == "variable_declarator" and _same(node, parent.child_by_field_name("name")):
            continue
        if name in shadowed:
            continue
        used.add(name)
    return used


def _own_calls(method: Any) -> set[str]:
    calls: set[str] = set()
    for node in _iter(method.child_by_field_name("body")):
        if node.type != "method_invocation":
            continue
        target = node.child_by_field_name("object")
        if target is not None and target.type != "this":
            continue
        name = node.child_by_field_name("name")
        if name is not None:
            calls.add(_text(name))
    return calls


def _lcom4(members: list[Any], fields: set[str]) -> int | None:
    methods = [
        member
        for member in members
        if member.type == "method_declaration"
        and "static" not in _modifiers(member)
        and member.child_by_field_name("body") is not None
    ]
    if not methods:
        return None
    parent = list(range(len(methods)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(first: int, second: int) -> None:
        root_first, root_second = find(first), find(second)
        if root_first != root_second:
            parent[root_second] = root_first

    names = [_text(method.child_by_field_name("name")) for method in methods]
    field_owner: dict[str, int] = {}
    for index, method in enumerate(methods):
        for field in _field_uses(method, fields):
            if field in field_owner:
                union(index, field_owner[field])
            else:
                field_owner[field] = index
        for called in _own_calls(method):
            for other, other_name in enumerate(names):
                if other_name == called and other != index:
                    union(index, other)
    return len({find(index) for index in range(len(methods))})
