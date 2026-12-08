"""Herramientas de escritura del dominio de apoyos: definición, asignación y retirada segura."""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import N_TO_KN, NM_TO_KNM, num
from ...core.guard import _execute, _resolve, _usage
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session
from .read import read_support_data

DOFS = ("UX", "UY", "UZ", "RX", "RY", "RZ")
OneWayDir = Literal["plus", "minus"]
_SUP_HINT = "Configura resortes, giros locales o apoyos unidireccionales manualmente en Robot (Apoyos)."
_TRANS_SPRINGS = {"UX": ("KX", N_TO_KN), "UY": ("KY", N_TO_KN), "UZ": ("KZ", N_TO_KN)}
_ROT_SPRINGS = {"RX": ("HX", NM_TO_KNM), "RY": ("HY", NM_TO_KNM), "RZ": ("HZ", NM_TO_KNM)}
_ALL_SPRINGS = {**_TRANS_SPRINGS, **_ROT_SPRINGS}


def _snapshot_node_support(om: Any, data: Any) -> dict[str, Any]:
    snap = read_support_data(om, data)
    snap["angles_rad"] = (
        float(getattr(data, "Alpha", 0.0) or 0.0),
        float(getattr(data, "Beta", 0.0) or 0.0),
        float(getattr(data, "Gamma", 0.0) or 0.0),
    )
    return snap


def _write_node_support_data(
    om: Any,
    data: Any,
    fixed: dict[str, bool],
    springs: dict[str, float],
    angles_deg: dict[str, float],
    one_way: dict[str, OneWayDir],
) -> None:
    for dof, value in fixed.items():
        setattr(data, dof, 1 if value else 0)
    for dof, (attr, scale) in _ALL_SPRINGS.items():
        val = springs.get(dof, 0.0)
        if val > 0.0 or hasattr(data, attr):
            if val > 0.0:
                unverified(f"IRobotNodeSupportData.{attr}", lambda a=attr, v=val / scale: setattr(data, a, v), _SUP_HINT)  # API: unverified
            elif getattr(data, attr, 0.0):
                setattr(data, attr, 0.0)
    if any(abs(v) > 1e-9 for v in angles_deg.values()):
        for key in ("alpha", "beta", "gamma"):
            rad = math.radians(angles_deg.get(key, 0.0))
            unverified(f"IRobotNodeSupportData.{key.capitalize()}", lambda k=key.capitalize(), r=rad: setattr(data, k, r), _SUP_HINT)  # API: unverified
    else:
        for key in ("Alpha", "Beta", "Gamma"):
            if abs(float(getattr(data, key, 0.0) or 0.0)) > 1e-9:
                setattr(data, key, 0.0)

    if one_way or hasattr(data, "SetOneDir"):
        fd_enum = getattr(om, "IRobotNodeSupportFixingDirection", None)
        od_enum = getattr(om, "IRobotNodeSupportOneDirectionFixingType", None)
        if one_way and (fd_enum is None or od_enum is None):
            raise ToolError(f"Esta versión de Robot no expone IRobotNodeSupportFixingDirection/OneDirectionFixingType. {_SUP_HINT}")
        if fd_enum is not None and od_enum is not None and (one_way or hasattr(data, "SetOneDir")):
            none_sense = unverified(
                "IRobotNodeSupportOneDirectionFixingType.I_NSODFT_NONE", lambda: od_enum.I_NSODFT_NONE, _SUP_HINT  # API: unverified
            )
            for dof in DOFS:
                if dof not in one_way and not hasattr(data, "SetOneDir"):
                    continue
                if dof in one_way:
                    fd = unverified(f"IRobotNodeSupportFixingDirection.I_NSFD_{dof}", lambda d=dof: getattr(fd_enum, f"I_NSFD_{d}"), _SUP_HINT)  # API: unverified
                    s_mem = "I_NSODFT_PLUS" if one_way[dof] == "plus" else "I_NSODFT_MINUS"
                    sense = unverified(f"IRobotNodeSupportOneDirectionFixingType.{s_mem}", lambda m=s_mem: getattr(od_enum, m), _SUP_HINT)  # API: unverified
                    unverified("IRobotNodeSupportData.SetOneDir", lambda f=fd, se=sense: data.SetOneDir(f, se), _SUP_HINT)  # API: unverified
                elif hasattr(data, "SetOneDir"):
                    fd = getattr(fd_enum, f"I_NSFD_{dof}", None)
                    if fd is not None:
                        try:
                            data.SetOneDir(fd, none_sense)
                        except Exception:
                            pass


def _work_define_support(
    s: Session,
    name: str,
    fixed: dict[str, bool],
    springs: dict[str, float],
    angles_deg: dict[str, float],
    one_way: dict[str, OneWayDir],
    overwrite: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    for dof, stiff in springs.items():
        if fixed[dof]:
            attr = _ALL_SPRINGS[dof][0].lower()
            raise ToolError(f"La dirección {dof} no puede ser fija ({dof.lower()}=true) y elástica ({attr}=...) a la vez.")
    for dof, sense in one_way.items():
        if dof not in DOFS:
            raise ToolError(f"Dirección unidireccional desconocida '{dof}'. Usa UX, UY, UZ, RX, RY o RZ.")
        if sense not in ("plus", "minus"):
            raise ToolError(f"Sentido unidireccional inválido '{sense}' en {dof}. Usa 'plus' o 'minus'.")
        if not fixed[dof] and dof not in springs:
            raise ToolError(f"one_way en {dof} requiere que {dof} esté restringido o tenga resorte elástico.")

    om, labels = s.om, s.structure.Labels
    lt = om.IRobotLabelType.I_LT_SUPPORT
    exists = bool(labels.Exist(lt, name))
    affected = s.structure.Selections.CreateByLabel(om.IRobotObjectType.I_OT_NODE, lt, name).Count if exists else 0
    if exists and not overwrite:
        raise ToolError(
            f"El apoyo '{name}' ya existe y lo usan {affected} nudos. Usa otro nombre, o overwrite=true para redefinirlo."
        )
    spec: dict[str, Any] = {"name": name, "fixed": fixed}
    if springs:
        spec["springs"] = {_ALL_SPRINGS[d][0]: v for d, v in springs.items()}
    if any(abs(v) > 1e-9 for v in angles_deg.values()):
        spec["angles_deg"] = {k: num(v, 3) for k, v in angles_deg.items() if abs(v) > 1e-9}
    if one_way:
        spec["one_way"] = one_way
    plan: dict[str, Any] = {"action": "redefine" if exists else "create", "support": spec, "nodes_affected": affected}
    if not any(fixed.values()) and not springs:
        plan["warning"] = "Todas las direcciones están libres (sin coacciones ni resortes): mecanismo rígido sin apoyo efectivo."

    prev_snap: dict[str, Any] | None = None

    def apply() -> dict[str, Any]:
        nonlocal prev_snap
        if exists:
            prev_snap = _snapshot_node_support(om, om.IRobotNodeSupportData(labels.Get(lt, name).Data))
        label = labels.Get(lt, name) if exists else labels.Create(lt, name)
        data = om.IRobotNodeSupportData(label.Data)
        _write_node_support_data(om, data, fixed, springs, angles_deg, one_way)
        labels.Store(label)
        stored = read_support_data(om, om.IRobotNodeSupportData(labels.Get(lt, name).Data))
        if stored["fixed"] != fixed:
            raise ToolError("Robot no guardó el apoyo con las restricciones pedidas; revísalo en Robot.")
        for dof, stiff in springs.items():
            attr = _ALL_SPRINGS[dof][0]
            got = stored.get("springs", {}).get(attr, 0.0)
            if abs(got - stiff) > max(1e-3, 0.01 * stiff):
                raise ToolError(f"Robot guardó resorte {attr}={got} en vez de {stiff}.")
        out: dict[str, Any] = {"support_after": {"name": name, **stored}}
        if "warning" in plan:
            out["warning"] = plan["warning"]
        return out

    def rollback() -> list[str]:
        if not exists and labels.Exist(lt, name):
            labels.Delete(lt, name)  # API: unverified
            return [name] if not labels.Exist(lt, name) else []
        if exists and prev_snap is not None and labels.Exist(lt, name):
            lbl = labels.Get(lt, name)
            d = om.IRobotNodeSupportData(lbl.Data)
            old_spr = {k_dof: float(prev_snap.get("springs", {}).get(attr, 0.0)) for k_dof, (attr, _) in _ALL_SPRINGS.items() if prev_snap.get("springs", {}).get(attr, 0.0)}
            old_ang = {k: math.degrees(val) for k, val in zip(("alpha", "beta", "gamma"), prev_snap["angles_rad"])}
            _write_node_support_data(om, d, prev_snap["fixed"], old_spr, old_ang, prev_snap.get("one_way", {}))
            labels.Store(lbl)
            return [f"restored:{name}"]
        return []

    return _execute(
        s, tool="robot_define_support", dry_run=dry_run, discard_results=discard_results,
        plan=plan, apply=apply, affects_results=affected > 0, rollback=rollback,
    )


async def robot_define_support(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre del apoyo, p. ej. 'Empotrado'.")],
    ux: Annotated[bool, Field(description="Desplazamiento X restringido.")] = True,
    uy: Annotated[bool, Field(description="Desplazamiento Y restringido.")] = True,
    uz: Annotated[bool, Field(description="Desplazamiento Z restringido.")] = True,
    rx: Annotated[bool, Field(description="Giro X restringido.")] = True,
    ry: Annotated[bool, Field(description="Giro Y restringido.")] = True,
    rz: Annotated[bool, Field(description="Giro Z restringido.")] = True,
    overwrite: Annotated[bool, Field(description="true = redefinir un apoyo existente (afecta a los nudos que lo usan).")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
    kx_kn_m: Annotated[float | None, Field(gt=0, description="Resorte traslacional X en kN/m (exige ux=false).")] = None,
    ky_kn_m: Annotated[float | None, Field(gt=0, description="Resorte traslacional Y en kN/m (exige uy=false).")] = None,
    kz_kn_m: Annotated[float | None, Field(gt=0, description="Resorte traslacional Z en kN/m (exige uz=false).")] = None,
    hx_knm_rad: Annotated[float | None, Field(gt=0, description="Resorte rotacional X en kN·m/rad (exige rx=false).")] = None,
    hy_knm_rad: Annotated[float | None, Field(gt=0, description="Resorte rotacional Y en kN·m/rad (exige ry=false).")] = None,
    hz_knm_rad: Annotated[float | None, Field(gt=0, description="Resorte rotacional Z en kN·m/rad (exige rz=false).")] = None,
    alpha_deg: Annotated[float | None, Field(ge=-360, le=360, description="Giro local Alpha del apoyo en grados.")] = None,
    beta_deg: Annotated[float | None, Field(ge=-360, le=360, description="Giro local Beta del apoyo en grados (p. ej. 30°).")] = None,
    gamma_deg: Annotated[float | None, Field(ge=-360, le=360, description="Giro local Gamma del apoyo en grados.")] = None,
    one_way: Annotated[dict[str, OneWayDir] | None, Field(description="Bloqueo unidireccional por dirección, p. ej. {'UZ':'minus'} para sin tracción.")] = None,
) -> dict[str, Any]:
    """Crea o redefine un apoyo nodal rígido, elástico (resortes kN/m o kN·m/rad), inclinado (alpha/beta/gamma) o unidireccional."""
    fixed = dict(zip(DOFS, (ux, uy, uz, rx, ry, rz)))
    springs = {
        dof: float(val)
        for dof, val in (("UX", kx_kn_m), ("UY", ky_kn_m), ("UZ", kz_kn_m), ("RX", hx_knm_rad), ("RY", hy_knm_rad), ("RZ", hz_knm_rad))
        if val is not None
    }
    angles = {k: float(v or 0.0) for k, v in (("alpha", alpha_deg), ("beta", beta_deg), ("gamma", gamma_deg))}
    return await on_robot(
        lambda s: _work_define_support(s, name, fixed, springs, angles, dict(one_way or {}), overwrite, dry_run, discard_results)
    )


def _work_assign_support(s: Session, selection: str, support: str, dry_run: bool, discard_results: bool) -> dict[str, Any]:
    om = s.om
    node_type, lt = om.IRobotObjectType.I_OT_NODE, om.IRobotLabelType.I_LT_SUPPORT
    chosen, count, not_found = _resolve(s, node_type, selection, "nudos")
    if not s.structure.Labels.Exist(lt, support):
        raise ToolError(f"No existe el apoyo '{support}'. Consulta robot_list_supports con only_used=false o defínelo.")
    current = _usage(s, node_type, lt, selection)
    plan = {
        "support": support,
        "nodes_count": count,
        "not_found": not_found,
        "current_supports": current,
        "nodes_changing": count - current.get(support, 0),
    }

    def apply() -> dict[str, Any]:
        s.structure.Nodes.SetLabel(chosen, lt, support)
        assigned = s.select(node_type, selection, label=(lt, support)).Count
        if assigned != count:
            raise ToolError(f"Robot asignó el apoyo a {assigned} de {count} nudos; revisa el modelo.")
        return {"assigned": assigned}

    return _execute(
        s, tool="robot_assign_support", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=plan["nodes_changing"] > 0
    )


async def robot_assign_support(
    selection: Annotated[str, Field(description="Nudos a apoyar: '1to4', '1 3 5'. Obligatorio.")],
    support: Annotated[str, Field(description="Apoyo existente (ver robot_list_supports con only_used=false).")],
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Asigna un tipo de apoyo existente a los nudos indicados, reemplazando el que tuvieran."""
    return await on_robot(lambda s: _work_assign_support(s, selection, support, dry_run, discard_results))


def register_write(mcp: MCPServer) -> None:
    """Registra las herramientas de definición y asignación de apoyos nodales."""
    mcp.tool(name="robot_define_support", title="Definir tipo de apoyo", annotations=OVERWRITE)(robot_define_support)
    mcp.tool(name="robot_assign_support", title="Asignar apoyo a nudos", annotations=OVERWRITE)(robot_assign_support)
