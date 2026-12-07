"""Verifica los nombres de la API RobotOM usados en el código contra docs/robotom_api.json.

Escanea robot_structural_mcp\\*.py y tests\\*.py en busca de:
- Cadenas de atributos sobre el módulo om (om.IRobotX.I_Y, s.om.IRobotX, alias locales)
- Patrones getattr(om.IRobotX, f"...") y getattr(om, f"...")
- Métodos y propiedades llamados sobre objetos Robot cuyo tipo se puede resolver

Sale con código 1 si encuentra algún tipo, miembro de enum, método o propiedad desconocido.
Uso:  .venv\\Scripts\\python.exe tools\\check_api_names.py
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DUMP_PATH = ROOT / "docs" / "robotom_api.json"
SCAN_DIRS = (ROOT / "robot_structural_mcp", ROOT / "tests")

# Aliases de raíz en Session y parámetros comunes
SESSION_PROPS = {
    "app": "IRobotApplication",
    "project": "IRobotProject",
    "structure": "IRobotStructure",
}


class ApiIndex:
    def __init__(self, types: dict[str, Any]) -> None:
        self.types = types
        self._members_cache: dict[str, dict[str, tuple[str, str | None]]] = {}

    def has_type(self, name: str) -> bool:
        return name in self.types

    def members(self, type_name: str) -> dict[str, tuple[str, str | None]]:
        """{member_name: (kind, return_or_prop_type)} incluyendo interfaces/base."""
        if type_name in self._members_cache:
            return self._members_cache[type_name]
        out: dict[str, tuple[str, str | None]] = {}
        seen: set[str] = set()
        stack = [type_name]
        while stack:
            current = stack.pop()
            if current in seen or current not in self.types:
                continue
            seen.add(current)
            info = self.types[current]
            if info["kind"] == "enum":
                for m_name in info.get("members", {}):
                    out.setdefault(m_name, ("enum_member", current))
                continue
            for prop in info.get("properties", []):
                out.setdefault(prop["name"], ("property", prop.get("type")))
            for method in info.get("methods", []):
                out.setdefault(method["name"], ("method", method.get("return_type")))
            for iface in info.get("interfaces", []):
                if iface in self.types:
                    stack.append(iface)
            base = info.get("base", "")
            base_short = base.rsplit(".", 1)[-1] if base else ""
            if base_short in self.types:
                stack.append(base_short)
        self._members_cache[type_name] = out
        return out


def _extract_constants(tree: ast.Module) -> dict[str, list[str]]:
    """Extrae constantes simples de módulo (tuplas/listas/dicts/Literal) para expandir f-strings."""
    consts: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            vals = _literal_strings(node.value)
            if vals:
                consts[name] = vals
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            name = node.target.id
            vals = _literal_strings(node.value)
            if vals:
                consts[name] = vals
    return consts


def _literal_strings(node: ast.AST) -> list[str]:
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        out = []
        for elt in node.elts:
            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                out.append(elt.value)
            else:
                return []
        return out
    if isinstance(node, ast.Dict):
        out = []
        for val in node.values:
            if isinstance(val, ast.Constant) and isinstance(val.value, str):
                out.append(val.value)
        return out
    return []


def _expand_fstring(joined: ast.JoinedStr, consts: dict[str, list[str]]) -> tuple[list[str], str]:
    """Devuelve (valores_concretos_si_se_pueden_expandir, regex_de_patron)."""
    regex_parts = ["^"]
    combos: list[str] = [""]
    exact = True
    for part in joined.values:
        if isinstance(part, ast.Constant) and isinstance(part.value, str):
            text = part.value
            regex_parts.append(re.escape(text))
            combos = [c + text for c in combos]
        elif isinstance(part, ast.FormattedValue):
            regex_parts.append(".+")
            candidates: list[str] | None = None
            if isinstance(part.value, ast.Name) and part.value.id in consts:
                candidates = consts[part.value.id]
            elif isinstance(part.value, ast.Subscript) and isinstance(part.value.value, ast.Name):
                if part.value.value.id in consts:
                    candidates = consts[part.value.value.id]
            if candidates and len(combos) * len(candidates) <= 200:
                combos = [c + cand for c in combos for cand in candidates]
            else:
                exact = False
    regex_parts.append("$")
    return (combos if exact else []), "".join(regex_parts)


class Checker(ast.NodeVisitor):
    def __init__(self, path: Path, api: ApiIndex, consts: dict[str, list[str]]) -> None:
        self.path = path
        self.api = api
        self.consts = consts
        self.scopes: list[dict[str, tuple[str, str]]] = [{}]
        self.checked = 0
        self.errors: list[str] = []

    def _set_var(self, name: str, kind: str, value: str) -> None:
        self.scopes[-1][name] = (kind, value)

    def _get_var(self, name: str) -> tuple[str, str] | None:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def _record_error(self, lineno: int, msg: str) -> None:
        rel = self.path.relative_to(ROOT)
        self.errors.append(f"{rel}:{lineno}: {msg}")

    def _check_type(self, type_name: str, lineno: int) -> bool:
        self.checked += 1
        if not self.api.has_type(type_name):
            self._record_error(lineno, f"Tipo RobotOM desconocido: '{type_name}'")
            return False
        return True

    def _check_member(self, type_name: str, member: str, lineno: int) -> str | None:
        if not self.api.has_type(type_name):
            return None
        self.checked += 1
        members = self.api.members(type_name)
        if member not in members:
            self._record_error(lineno, f"Miembro desconocido en {type_name}: '{member}'")
            return None
        return members[member][1]

    def _resolve_expr(self, node: ast.AST) -> tuple[str, str] | None:
        """Devuelve ('om_root', '') | ('om_type', 'IRobotX') | ('instance', 'IRobotX') | None."""
        if isinstance(node, ast.Name):
            if node.id == "om":
                return ("om_root", "")
            return self._get_var(node.id)
        if isinstance(node, ast.Attribute):
            base = self._resolve_expr(node.value)
            if base is None:
                return None
            b_kind, b_name = base
            if b_kind == "om_root":
                if node.attr == "om":
                    return ("om_root", "")
                if self._check_type(node.attr, node.lineno):
                    return ("om_type", node.attr)
                return None
            if b_kind == "om_type":
                ret = self._check_member(b_name, node.attr, node.lineno)
                return ("instance", ret) if ret and self.api.has_type(ret) else None
            if b_kind == "session":
                if node.attr == "om":
                    return ("om_root", "")
                if node.attr in SESSION_PROPS:
                    return ("instance", SESSION_PROPS[node.attr])
                return None
            if b_kind == "instance":
                ret = self._check_member(b_name, node.attr, node.lineno)
                if ret and self.api.has_type(ret):
                    return ("instance", ret)
                return None
        if isinstance(node, ast.Call):
            # Cast tipo om.IRobotBar(x)
            if isinstance(node.func, ast.Attribute):
                base = self._resolve_expr(node.func.value)
                if base == ("om_root", ""):
                    if self._check_type(node.func.attr, node.lineno):
                        return ("instance", node.func.attr)
                    return None
            res = self._resolve_expr(node.func)
            if res is not None:
                return res
        return None

    def _check_getattr(self, node: ast.Call) -> None:
        if len(node.args) < 2:
            return
        target = self._resolve_expr(node.args[0])
        if target is None:
            return
        t_kind, t_name = target
        arg = node.args[1]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            if t_kind == "om_root":
                self._check_type(arg.value, node.lineno)
            elif t_kind in ("om_type", "instance"):
                self._check_member(t_name, arg.value, node.lineno)
        elif isinstance(arg, ast.JoinedStr):
            combos, pattern = _expand_fstring(arg, self.consts)
            if t_kind == "om_root":
                if combos:
                    for name in combos:
                        self._check_type(name, node.lineno)
                else:
                    self.checked += 1
                    rx = re.compile(pattern)
                    if not any(rx.match(k) for k in self.api.types):
                        self._record_error(node.lineno, f"Ningún tipo en RobotOM coincide con el patrón '{pattern}'")
            elif t_kind in ("om_type", "instance") and self.api.has_type(t_name):
                members = self.api.members(t_name)
                if combos:
                    for name in combos:
                        self._check_member(t_name, name, node.lineno)
                else:
                    self.checked += 1
                    rx = re.compile(pattern)
                    if not any(rx.match(m) for m in members):
                        self._record_error(node.lineno, f"Ningún miembro en {t_name} coincide con el patrón '{pattern}'")

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name == "RobotOM":
                self._set_var(alias.asname or "RobotOM", "om_root", "")

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_func(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_func(node)

    def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.scopes.append({})
        for arg in node.args.args:
            if arg.arg in ("s", "session") or (
                arg.annotation is not None and isinstance(arg.annotation, ast.Name) and arg.annotation.id == "Session"
            ):
                self._set_var(arg.arg, "session", "")
        self.generic_visit(node)
        self.scopes.pop()

    def _bind_target(self, target: ast.AST, resolved: tuple[str, str] | None) -> None:
        if resolved is None:
            return
        if isinstance(target, ast.Name):
            self._set_var(target.id, resolved[0], resolved[1])

    def visit_Assign(self, node: ast.Assign) -> None:
        self.generic_visit(node)
        if len(node.targets) == 1:
            t = node.targets[0]
            if isinstance(t, ast.Name):
                self._bind_target(t, self._resolve_expr(node.value))
            elif isinstance(t, (ast.Tuple, ast.List)) and isinstance(node.value, (ast.Tuple, ast.List)):
                if len(t.elts) == len(node.value.elts):
                    for sub_t, sub_v in zip(t.elts, node.value.elts):
                        self._bind_target(sub_t, self._resolve_expr(sub_v))

    def visit_Attribute(self, node: ast.Attribute) -> None:
        self._resolve_expr(node)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name) and node.func.id == "getattr":
            self._check_getattr(node)
        self._resolve_expr(node)
        self.generic_visit(node)


def main() -> int:
    if not DUMP_PATH.is_file():
        print(f"Falta {DUMP_PATH}. Ejecuta primero tools\\dump_robotom.py.", file=sys.stderr)
        return 2
    data = json.loads(DUMP_PATH.read_text(encoding="utf-8"))
    api = ApiIndex(data["types"])

    total_checked = 0
    all_errors: list[str] = []
    files = sorted(p for d in SCAN_DIRS for p in d.glob("*.py"))
    for path in files:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        consts = _extract_constants(tree)
        checker = Checker(path, api, consts)
        checker.visit(tree)
        total_checked += checker.checked
        all_errors.extend(checker.errors)

    # Eliminar duplicados preservando orden
    unique_errors = list(dict.fromkeys(all_errors))
    print(f"Archivos escaneados: {len(files)} | Nombres comprobados: {total_checked} | Desconocidos: {len(unique_errors)}")
    for err in unique_errors:
        print("  " + err)
    return 1 if unique_errors else 0


if __name__ == "__main__":
    sys.exit(main())
