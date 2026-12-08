"""Vuelca la API pública de Interop.RobotOM.dll a JSON (.json.gz por defecto) y un resumen Markdown.

Uso:  .venv\\Scripts\\python.exe scripts\\dump_robotom.py [--plain]
"""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from robot_structural_mcp.core import connection as rc  # noqa: E402

DUMP_GZ_PATH = ROOT / "docs" / "robotom_api.json.gz"
DUMP_JSON_PATH = ROOT / "docs" / "robotom_api.json"


def resolve_dump_path(docs_dir: Path | None = None) -> Path | None:
    """Devuelve la ruta del volcado API, prefiriendo robotom_api.json.gz si existe."""
    base = docs_dir or (ROOT / "docs")
    gz_path = base / "robotom_api.json.gz"
    if gz_path.is_file():
        return gz_path
    json_path = base / "robotom_api.json"
    return json_path if json_path.is_file() else None


def load_dump(path: Path | None = None) -> dict[str, Any]:
    """Carga el volcado de la API descomprimiendo gzip de forma transparente."""
    target = path or resolve_dump_path()
    if target is None or not target.is_file():
        raise FileNotFoundError(f"Falta {DUMP_GZ_PATH} (o {DUMP_JSON_PATH}).")
    raw = target.read_bytes()
    if target.suffix.lower() == ".gz" or raw.startswith(b"\x1f\x8b"):
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8"))


def _type_name(net_type: Any) -> str:
    if net_type is None:
        return "None"
    name = str(net_type.Name)
    if net_type.IsByRef:
        elem = net_type.GetElementType()
        return f"{_type_name(elem)}&" if elem is not None else name
    return name


def _kind(net_type: Any) -> str:
    if net_type.IsEnum:
        return "enum"
    if net_type.IsInterface:
        return "interface"
    if net_type.IsValueType:
        return "struct"
    base = net_type.BaseType
    if base is not None and str(base.FullName) in ("System.MulticastDelegate", "System.Delegate"):
        return "delegate"
    return "class"


def _reflect_type(net_type: Any, binding_flags: Any, system_convert: Any, system_enum: Any) -> dict[str, Any]:
    kind = _kind(net_type)
    info: dict[str, Any] = {
        "kind": kind,
        "namespace": str(net_type.Namespace or ""),
    }
    if net_type.BaseType is not None:
        info["base"] = str(net_type.BaseType.FullName)
    interfaces = sorted(str(iface.Name) for iface in net_type.GetInterfaces())
    if interfaces:
        info["interfaces"] = interfaces

    if kind == "enum":
        names = list(system_enum.GetNames(net_type))
        values = list(system_enum.GetValues(net_type))
        info["members"] = {str(name): int(system_convert.ToInt64(val)) for name, val in zip(names, values)}
        return info

    methods = []
    for method in net_type.GetMethods(binding_flags):
        if method.IsSpecialName:
            continue
        params = []
        for param in method.GetParameters():
            p_info: dict[str, Any] = {
                "name": str(param.Name or ""),
                "type": _type_name(param.ParameterType),
            }
            if param.IsOptional:
                p_info["optional"] = True
            if param.IsOut:
                p_info["out"] = True
            if param.ParameterType.IsByRef:
                p_info["by_ref"] = True
            params.append(p_info)
        m_info: dict[str, Any] = {
            "name": str(method.Name),
            "return_type": _type_name(method.ReturnType),
            "params": params,
        }
        if method.IsStatic:
            m_info["static"] = True
        methods.append(m_info)
    methods.sort(key=lambda item: (item["name"], len(item["params"])))
    info["methods"] = methods

    properties = []
    for prop in net_type.GetProperties(binding_flags):
        p_info = {
            "name": str(prop.Name),
            "type": _type_name(prop.PropertyType),
            "get": bool(prop.CanRead),
            "set": bool(prop.CanWrite),
        }
        getter = prop.GetGetMethod(False)
        setter = prop.GetSetMethod(False)
        if (getter is not None and getter.IsStatic) or (setter is not None and setter.IsStatic):
            p_info["static"] = True
        idx = [{"name": str(ip.Name or ""), "type": _type_name(ip.ParameterType)} for ip in prop.GetIndexParameters()]
        if idx:
            p_info["index_params"] = idx
        properties.append(p_info)
    properties.sort(key=lambda item: item["name"])
    info["properties"] = properties
    return info


def dump_robotom(*, compress: bool = True) -> tuple[dict[str, Any], Path, Path]:
    import clr  # pythonnet

    dll_path = rc.interop_path()
    asm = clr.AddReference(dll_path)

    from System import Convert, Enum  # type: ignore[import-not-found]
    from System.Diagnostics import FileVersionInfo  # type: ignore[import-not-found]
    from System.Reflection import Assembly, BindingFlags, ReflectionTypeLoadException  # type: ignore[import-not-found]

    if asm is None:
        asm = Assembly.LoadFrom(dll_path)

    try:
        raw_types = list(asm.GetExportedTypes())
    except ReflectionTypeLoadException as exc:
        raw_types = [t for t in exc.Types if t is not None and (t.IsPublic or t.IsNestedPublic)]

    flags = BindingFlags.Public | BindingFlags.Instance | BindingFlags.Static | BindingFlags.DeclaredOnly
    types: dict[str, Any] = {}
    for net_type in sorted(raw_types, key=lambda t: str(t.Name)):
        name = str(net_type.Name)
        types[name] = _reflect_type(net_type, flags, Convert, Enum)

    file_ver = str(FileVersionInfo.GetVersionInfo(dll_path).FileVersion or "")
    asm_ver = str(asm.GetName().Version.ToString())
    version = file_ver or asm_ver

    payload = {"version": version, "types": types}
    docs_dir = ROOT / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    dump_path = docs_dir / ("robotom_api.json.gz" if compress else "robotom_api.json")
    summary_path = docs_dir / "robotom_api_summary.md"

    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if compress:
        with gzip.open(dump_path, "wt", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    else:
        with open(dump_path, "w", encoding="utf-8", newline="\r\n") as fh:
            fh.write(text)

    enum_count = sum(1 for item in types.values() if item["kind"] == "enum")
    lines = [
        "# RobotOM API Summary",
        "",
        f"- **Version:** `{version}` (assembly `{asm_ver}`)",
        f"- **Total public types:** {len(types)}",
        f"- **Enums:** {enum_count}",
        f"- **Non-enum types:** {len(types) - enum_count}",
        "",
        "## Public Types",
        "",
    ]
    for name in sorted(types):
        lines.append(f"- `{name}` ({types[name]['kind']})")
    with open(summary_path, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write("\n".join(lines) + "\n")

    return payload, dump_path, summary_path


def main() -> int:
    compress = "--plain" not in sys.argv
    payload, dump_path, summary_path = dump_robotom(compress=compress)
    enum_count = sum(1 for item in payload["types"].values() if item["kind"] == "enum")
    print(f"Dump guardado en {dump_path} ({len(payload['types'])} tipos, {enum_count} enums)")
    print(f"Resumen guardado en {summary_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
