"""Edición, escalado y copia de registros de carga entre casos simples (5.4)."""

from __future__ import annotations

import re
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import as_iface, unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name
from ...core.guard import _delete_created, _execute, _resolve
from ...core.labels import generated_records
from ...core.schema import WRITE, DiscardResults, DryRun
from ...core.session import Session, canonical_selection
from .models import NATURES, Nature, case_table
from .read import _LOAD_VALUES, _describe_record

_MAGNITUDE_RE = re.compile(r"^([PFMC][XYZ]\d?|[UR][XYZ]|MX|MY|MZ|PX|PY|PZ|RO|P|T[XYZ]|Z)$")
_EDIT_HINT = "Edita o copia la carga manualmente en la tabla de cargas de Robot."

_OBJ_MAP = {"NODE": "I_OT_NODE", "BAR": "I_OT_BAR", "PANEL": "I_OT_PANEL", "OBJECT": "I_OT_OBJECT"}


def _simple_records(s: Session, case: int) -> tuple[Any, str]:
    om = s.om
    table = case_table(s)
    if case not in table:
        raise ToolError(f"No existe el caso {case}. Consulta robot_list_load_cases.")
    if table[case][1] != "SIMPLE":
        raise ToolError(f"El caso {case} ('{table[case][0]}') no es un caso simple.")
    rcase = as_iface(s.structure.Cases.Get(case), "IRobotCase", om)
    if enum_name(rcase.AnalizeType) != "STATIC_LINEAR":
        raise ToolError(f"El caso {case} ('{table[case][0]}') no es estático lineal; no admite estas operaciones.")
    return as_iface(rcase, "IRobotSimpleCase", om).Records, table[case][0]


def _enum_id_map(om: Any, kind: str) -> dict[str, int]:
    if kind not in _LOAD_VALUES:
        return {}
    members = getattr(om, _LOAD_VALUES[kind][0], None)
    if members is None:
        return {}
    return {name.split("_", 2)[-1]: int(getattr(members, name)) for name in dir(members) if name.startswith("I_")}


def _scalable_ids(om: Any, kind: str) -> set[int]:
    return {vid for short, vid in _enum_id_map(om, kind).items() if _MAGNITUDE_RE.match(short)}


def _record_points_signature(om: Any, record: Any, kind: str) -> tuple[Any, ...]:
    if kind == "BAR_TRAPEZOIDALE":
        tr = om.IRobotLoadRecordBarTrapezoidal(record)
        return tuple(tuple(round(float(v), 6) for v in tr.GetPoint(p, 0.0, 0.0, 0.0, 0.0)[-4:]) for p in range(1, int(tr.PointCount) + 1))
    if kind in ("IN_3_POINTS", "PRESSURE"):
        try:
            r3 = om.IRobotLoadRecordIn3Points(record)
            return tuple(tuple(round(float(v), 6) for v in r3.GetPoint(p, 0.0, 0.0, 0.0)[-3:]) for p in range(1, 4))
        except Exception:
            return ()
    if kind == "IN_CONTOUR":
        try:
            rc = om.IRobotLoadRecordInContour(record)
            id_map = _enum_id_map(om, kind)
            npts = int(round(float(record.GetValue(id_map["NPOINTS"])))) if "NPOINTS" in id_map else 0
            return tuple(tuple(round(float(v), 6) for v in rc.GetContourPoint(p, 0.0, 0.0, 0.0)[-3:]) for p in range(1, npts + 1))
        except Exception:
            return ()
    if kind == "LINEAR_3D":
        try:
            rl = om.IRobotLoadRecordLinear3D(record)
            return tuple(tuple(round(float(v), 6) for v in rl.GetPoint(p, 0.0, 0.0, 0.0)[-3:]) for p in (1, 2))
        except Exception:
            return ()
    return ()


def record_fingerprint(om: Any, record: Any, *, remap: dict[int, int] | None = None) -> tuple[Any, ...]:
    """Firma canónica de un registro para evitar duplicados al copiar o auditar."""
    kind = enum_name(record.Type)
    id_map = _enum_id_map(om, kind)
    vals = tuple((short, round(float(record.GetValue(vid)), 5)) for short, vid in sorted(id_map.items()) if float(record.GetValue(vid)) != 0.0)
    try:
        objs = tuple(sorted(remap.get(int(record.Objects.Get(j)), int(record.Objects.Get(j))) if remap else int(record.Objects.Get(j)) for j in range(1, int(record.Objects.Count) + 1)))
    except Exception:
        objs = ()
    return (kind, vals, _record_points_signature(om, record, kind), objs)


def _clone_record_to(s: Session, src: Any, dst_records: Any, factor: float, remap: dict[int, int] | None) -> None:
    om = s.om
    kind = enum_name(src.Type)
    kind_attr = f"I_LRT_{kind}"
    rec_type = unverified(f"IRobotLoadRecordType.{kind_attr}", lambda: getattr(om.IRobotLoadRecordType, kind_attr), _EDIT_HINT)
    dst = dst_records.Get(dst_records.New(rec_type))
    scalable = _scalable_ids(om, kind)
    for _, vid in _enum_id_map(om, kind).items():
        val = float(src.GetValue(vid))
        if val != 0.0:
            dst.SetValue(vid, val * factor if vid in scalable else val)
    if kind == "BAR_TRAPEZOIDALE":
        tr_s = om.IRobotLoadRecordBarTrapezoidal(src)
        tr_d = om.IRobotLoadRecordBarTrapezoidal(dst)
        for p in range(1, int(tr_s.PointCount) + 1):
            px, py, pz, x = tr_s.GetPoint(p, 0.0, 0.0, 0.0, 0.0)[-4:]
            tr_d.SetPoint(p, px * factor, py * factor, pz * factor, float(x))
    elif kind == "IN_CONTOUR":
        rc_s, rc_d = om.IRobotLoadRecordInContour(src), om.IRobotLoadRecordInContour(dst)
        npts = int(round(float(src.GetValue(_enum_id_map(om, kind).get("NPOINTS", -1))))) if "NPOINTS" in _enum_id_map(om, kind) else 0
        for p in range(1, npts + 1):
            x, y, z = rc_s.GetContourPoint(p, 0.0, 0.0, 0.0)[-3:]
            rc_d.SetContourPoint(p, x, y, z)
    elif kind == "IN_3_POINTS":
        r3_s, r3_d = om.IRobotLoadRecordIn3Points(src), om.IRobotLoadRecordIn3Points(dst)
        for p in range(1, 4):
            r3_d.SetPoint(p, *r3_s.GetPoint(p, 0.0, 0.0, 0.0)[-3:])
    elif kind == "LINEAR_3D":
        rl_s, rl_d = om.IRobotLoadRecordLinear3D(src), om.IRobotLoadRecordLinear3D(dst)
        for p in (1, 2):
            rl_d.SetPoint(p, *rl_s.GetPoint(p, 0.0, 0.0, 0.0)[-3:])
    elif kind in ("NODE_FORCE_IN_POINT", "POINT_AUXILIARY"):
        try:
            x, y, z = src.GetPoint(1, 0.0, 0.0, 0.0)[-3:]
            dst.SetPoint(1, x, y, z)
        except Exception:
            pass
    try:
        otype_name = enum_name(src.ObjectType)
        ot_attr = _OBJ_MAP.get(otype_name)
        if ot_attr and int(src.Objects.Count) > 0:
            sel = s.structure.Selections.Create(getattr(om.IRobotObjectType, ot_attr))
            for j in range(1, int(src.Objects.Count) + 1):
                oid = int(src.Objects.Get(j))
                sel.AddOne(remap.get(oid, oid) if remap else oid)
            dst.Objects.Add(sel)
    except Exception:
        pass


def _select_user_records(
    s: Session, case: int, indexes: list[int] | None, load_types: list[str] | None, verb: str
) -> tuple[Any, str, set[int], list[tuple[int, Any]]]:
    om = s.om
    records, name = _simple_records(s, case)
    gen = generated_records(om, records)
    chosen = sorted(set(indexes)) if indexes is not None else [i for i in range(1, int(records.Count) + 1) if i not in gen]
    bad = [i for i in chosen if not 1 <= i <= int(records.Count)]
    if bad:
        raise ToolError(f"El caso {case} no tiene los registros {bad}.")
    if any(i in gen for i in chosen):
        raise ToolError(f"No se pueden {verb} registros autogenerados por Robot.")
    allowed_types = {t.strip().upper() for t in load_types} if load_types else None
    selected = [(idx, records.Get(idx)) for idx in chosen if allowed_types is None or enum_name(records.Get(idx).Type) in allowed_types]
    if not selected:
        raise ToolError(f"No hay cargas coincidentes para {verb} en el caso {case}.")
    return records, name, gen, selected


def _work_copy_loads(
    s: Session,
    source_case: int,
    target_case: int,
    target_name: str | None,
    target_nature: Nature,
    indexes: list[int] | None,
    load_types: list[str] | None,
    factor: float,
    object_remap: dict[int, int] | None,
    allow_duplicates: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    if factor == 0:
        raise ToolError("El factor de escala al copiar cargas no puede ser 0.")
    _, src_name, _, selected = _select_user_records(s, source_case, indexes, load_types, "copiar")
    if object_remap:
        for oid in object_remap.values():
            if not (s.structure.Nodes.Exist(oid) or s.structure.Bars.Exist(oid) or s.structure.Objects.Exist(oid)):
                raise ToolError(f"El objeto destino {oid} del mapeo no existe en el modelo.")
    cases_srv = s.structure.Cases
    create_case = not cases_srv.Exist(target_case)
    if create_case and not target_name:
        raise ToolError(f"No existe el caso destino {target_case}. Indícalo con target_name si deseas crearlo.")
    existing_fps: set[tuple[Any, ...]] = set()
    if not create_case:
        dst_records, dst_name = _simple_records(s, target_case)
        dst_gen = generated_records(om, dst_records)
        existing_fps = {record_fingerprint(om, dst_records.Get(i)) for i in range(1, int(dst_records.Count) + 1) if i not in dst_gen}
    else:
        dst_name = target_name or f"Copia_{src_name}"
    to_copy, skipped = [], []
    for idx, rec in selected:
        fp = _scaled_fingerprint(om, rec, factor, object_remap)
        if not allow_duplicates and fp in existing_fps:
            skipped.append(idx)
        else:
            existing_fps.add(fp)
            to_copy.append((idx, rec))
    plan = {
        "source_case": {"number": source_case, "name": src_name},
        "target_case": {"number": target_case, "name": dst_name, "will_create": create_case},
        "factor": factor,
        "to_copy_indexes": [idx for idx, _ in to_copy],
        "skipped_duplicates": skipped,
        "copied_count": len(to_copy),
    }
    created_case_nums: list[int] = []
    dst_before = 0 if create_case else int(om.IRobotSimpleCase(cases_srv.Get(target_case)).Records.Count)

    def apply() -> dict[str, Any]:
        if create_case:
            cases_srv.CreateSimple(target_case, dst_name, getattr(om.IRobotCaseNature, NATURES[target_nature]), om.IRobotCaseAnalizeType.I_CAT_STATIC_LINEAR)
            created_case_nums.append(target_case)
        dst_rec_mngr = om.IRobotSimpleCase(cases_srv.Get(target_case)).Records
        for _, src_rec in to_copy:
            _clone_record_to(s, src_rec, dst_rec_mngr, factor, object_remap)
        dst_gen_after = generated_records(om, dst_rec_mngr)
        return {"records_after": int(dst_rec_mngr.Count) - len(dst_gen_after)}

    def rollback() -> list[Any]:
        if created_case_nums:
            return list(_delete_created(s, om.IRobotObjectType.I_OT_CASE, created_case_nums))
        dst_rec_mngr = om.IRobotSimpleCase(cases_srv.Get(target_case)).Records
        removed = []
        for idx in range(int(dst_rec_mngr.Count), dst_before, -1):
            dst_rec_mngr.Delete(idx)
            removed.append(idx)
        return removed

    return _execute(s, tool="robot_copy_loads", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, rollback=rollback)


def _scaled_fingerprint(om: Any, rec: Any, factor: float, remap: dict[int, int] | None) -> tuple[Any, ...]:
    kind = enum_name(rec.Type)
    scalable = _scalable_ids(om, kind)
    vals = tuple(
        (short, round(float(rec.GetValue(vid)) * (factor if vid in scalable else 1.0), 5))
        for short, vid in sorted(_enum_id_map(om, kind).items())
        if float(rec.GetValue(vid)) != 0.0
    )
    pts = _record_points_signature(om, rec, kind)
    if kind == "BAR_TRAPEZOIDALE":
        pts = tuple((round(px * factor, 6), round(py * factor, 6), round(pz * factor, 6), x) for px, py, pz, x in pts)
    try:
        objs = tuple(sorted(remap.get(int(rec.Objects.Get(j)), int(rec.Objects.Get(j))) if remap else int(rec.Objects.Get(j)) for j in range(1, int(rec.Objects.Count) + 1)))
    except Exception:
        objs = ()
    return (kind, vals, pts, objs)


async def robot_copy_loads(
    source_case: Annotated[int, Field(ge=1, description="Caso simple origen.")],
    target_case: Annotated[int, Field(ge=1, description="Caso simple destino (existente o a crear con target_name).")],
    target_name: Annotated[str | None, Field(min_length=1, max_length=60, description="Nombre si target_case no existe y se debe crear.")] = None,
    target_nature: Nature = "PERMANENT",
    indexes: Annotated[list[int] | None, Field(min_length=1, max_length=100, description="Índices concretos de robot_list_loads. Omitir = todos.")] = None,
    load_types: Annotated[list[str] | None, Field(description="Filtro por tipo (BAR_UNIFORM, NODE_FORCE…).")] = None,
    factor: Annotated[float, Field(description="Multiplicador de las magnitudes copiadas (p. ej. 1.0, -1.0, 1.5).")] = 1.0,
    object_remap: Annotated[dict[int, int] | None, Field(description="Reasignación opcional {id_origen: id_destino}.")] = None,
    allow_duplicates: Annotated[bool, Field(description="false = omite cargas ya presentes idénticas en target_case.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Copia registros de carga de un caso simple a otro con escalado, remapeo y filtro antiduplicados."""
    return await on_robot(
        lambda s: _work_copy_loads(s, source_case, target_case, target_name, target_nature, indexes, load_types, factor, object_remap, allow_duplicates, dry_run, discard_results)
    )


def _scale_one_record(om: Any, rec: Any, factor: float) -> dict[str, Any]:
    kind = enum_name(rec.Type)
    snap: dict[str, Any] = {"kind": kind, "values": {}, "points": []}
    for vid in _scalable_ids(om, kind):
        old_v = float(rec.GetValue(vid))
        snap["values"][vid] = old_v
        if old_v != 0.0:
            rec.SetValue(vid, old_v * factor)
    if kind == "BAR_TRAPEZOIDALE":
        tr = om.IRobotLoadRecordBarTrapezoidal(rec)
        for p in range(1, int(tr.PointCount) + 1):
            px, py, pz, x = tr.GetPoint(p, 0.0, 0.0, 0.0, 0.0)[-4:]
            snap["points"].append((p, px, py, pz, x))
            tr.SetPoint(p, px * factor, py * factor, pz * factor, float(x))
    return snap


def _work_scale_loads(
    s: Session, case: int, factor: float, indexes: list[int] | None, load_types: list[str] | None, dry_run: bool, discard_results: bool
) -> dict[str, Any]:
    om = s.om
    if factor == 0:
        raise ToolError("El factor de escala no puede ser 0.")
    _, name, gen, targets = _select_user_records(s, case, indexes, load_types, "escalar")
    plan = {"case": {"number": case, "name": name}, "factor": factor, "indexes": [i for i, _ in targets]}
    backups: list[tuple[Any, dict[str, Any]]] = []

    def apply() -> dict[str, Any]:
        for _, rec in targets:
            backups.append((rec, _scale_one_record(om, rec, factor)))
        return {"scaled_items": [_describe_record(om, rec, idx, gen) for idx, rec in targets]}

    def rollback() -> list[int]:
        restored = []
        for (rec, snap), (idx, _) in zip(backups, targets):
            for vid, old_v in snap["values"].items():
                rec.SetValue(vid, old_v)
            if snap["points"]:
                tr = om.IRobotLoadRecordBarTrapezoidal(rec)
                for p, px, py, pz, x in snap["points"]:
                    tr.SetPoint(p, px, py, pz, x)
            restored.append(idx)
        return restored

    return _execute(s, tool="robot_scale_loads", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, rollback=rollback)


async def robot_scale_loads(
    case: Annotated[int, Field(ge=1, description="Número del caso simple.")],
    factor: Annotated[float, Field(description="Factor multiplicador para las magnitudes (distinto de 0).")],
    indexes: Annotated[list[int] | None, Field(min_length=1, max_length=100, description="Índices de robot_list_loads a escalar. Omitir = todos.")] = None,
    load_types: Annotated[list[str] | None, Field(description="Filtro por tipo de registro.")] = None,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Multiplica las magnitudes de cargas existentes en un caso simple por un factor."""
    return await on_robot(lambda s: _work_scale_loads(s, case, factor, indexes, load_types, dry_run, discard_results))


def _to_api_value(kind: str, short: str, val: float) -> float:
    if re.match(r"^[PFMC][XYZ]\d?$", short) or (kind == "PRESSURE" and short == "RO"):
        return float(val) * 1e3
    if kind == "NODE_DISPLACEMENT" and re.match(r"^[UR][XYZ]$", short):
        return float(val) * 1e-3
    return float(val)


def _work_edit_load(
    s: Session, case: int, index: int, values: dict[str, float] | None, objects: str | None, dry_run: bool, discard_results: bool
) -> dict[str, Any]:
    om = s.om
    if not values and objects is None:
        raise ToolError("Indica 'values' y/o 'objects' para modificar el registro.")
    records, name = _simple_records(s, case)
    gen = generated_records(om, records)
    if not 1 <= index <= int(records.Count):
        raise ToolError(f"El caso {case} no tiene el registro {index} (tiene {records.Count}).")
    if index in gen:
        raise ToolError(f"El registro {index} es autogenerado por Robot; edita la carga del panel o cladding.")
    rec = records.Get(index)
    kind = enum_name(rec.Type)
    id_map = _enum_id_map(om, kind)
    updates: dict[int, float] = {}
    if values:
        for k, v in values.items():
            key = k.strip().upper()
            if key not in id_map:
                raise ToolError(f"La componente '{k}' no existe en cargas tipo '{kind}'. Disponibles: {sorted(id_map)}.")
            updates[id_map[key]] = _to_api_value(kind, key, v)
    new_sel = None
    if objects is not None:
        ot_attr = _OBJ_MAP.get(enum_name(rec.ObjectType))
        if not ot_attr:
            raise ToolError(f"El registro {index} ({kind}) no admite selección de objetos.")
        new_sel, _, _ = _resolve(s, getattr(om.IRobotObjectType, ot_attr), objects, "elementos")
    before_desc = _describe_record(om, rec, index, gen)
    plan = {"case": {"number": case, "name": name}, "index": index, "before": before_desc, "values": values, "objects": canonical_selection(str(new_sel.ToText())) if new_sel else None}
    old_vals = {vid: float(rec.GetValue(vid)) for vid in updates}
    old_obj_text = str(rec.Objects.ToText()) if objects is not None else ""

    def apply() -> dict[str, Any]:
        for vid, api_v in updates.items():
            rec.SetValue(vid, api_v)
        if new_sel is not None:
            rec.Objects.Clear()
            rec.Objects.Add(new_sel)
        return {"after": _describe_record(om, rec, index, gen)}

    def rollback() -> list[int]:
        for vid, ov in old_vals.items():
            rec.SetValue(vid, ov)
        if objects is not None:
            rec.Objects.Clear()
            if old_obj_text.strip():
                rec.Objects.FromText(old_obj_text)
        return [index]

    return _execute(s, tool="robot_edit_load", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, rollback=rollback)


async def robot_edit_load(
    case: Annotated[int, Field(ge=1, description="Número del caso simple.")],
    index: Annotated[int, Field(ge=1, description="Índice 1-based del registro en robot_list_loads.")],
    values: Annotated[dict[str, float] | None, Field(description="Componentes a cambiar en las unidades de robot_list_loads (kN, kN/m, kN/m², °C, mm/mrad).")] = None,
    objects: Annotated[str | None, Field(description="Nueva selección explícita de elementos (ej. '1to4').")] = None,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Modifica las componentes o elementos asignados de un registro de carga concreto con lectura de comprobación."""
    return await on_robot(lambda s: _work_edit_load(s, case, index, values, objects, dry_run, discard_results))


def register_write(mcp: MCPServer) -> None:
    """Registra las herramientas de copia, escalado y edición de cargas."""
    mcp.tool(name="robot_copy_loads", title="Copiar cargas entre casos", annotations=WRITE)(robot_copy_loads)
    mcp.tool(name="robot_scale_loads", title="Escalar cargas de un caso", annotations=WRITE)(robot_scale_loads)
    mcp.tool(name="robot_edit_load", title="Editar un registro de carga", annotations=WRITE)(robot_edit_load)
