"""Definición de tipos de barra de acero y grupos de dimensionamiento en RDimServer (8.1)."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.guard import _execute
from ...core.schema import WRITE, DiscardResults, DryRun, Selection
from ...core.session import Session

_STEEL_HINT = "Define tipos de barra o familias manualmente en Robot (Dimensionnement > Acier/Aluminium)."


def rdim_steel_server(s: Session) -> Any:
    """Obtiene la extensión RDimServer en modo acero usando el código activo en preferencias."""
    srv = unverified(
        "IRobotAppKernel.GetExtension('RDimServer')",
        lambda: s.om.IRDimServer(s.app.Kernel.GetExtension("RDimServer")),  # API: unverified
        _STEEL_HINT,
    )
    mode = unverified("IRDimServerMode.I_DSM_STEEL", lambda: s.om.IRDimServerMode.I_DSM_STEEL, _STEEL_HINT)  # API: unverified
    srv.Mode = mode
    return srv


def active_steel_code(s: Session) -> str | None:
    try:
        ct = unverified("IRobotCodeType.I_CT_STEEL_STRUCTURES", lambda: s.om.IRobotCodeType.I_CT_STEEL_STRUCTURES, _STEEL_HINT)  # API: unverified
        val = unverified("IRobotProjectPreferences.GetActiveCode", lambda: s.project.Preferences.GetActiveCode(ct), _STEEL_HINT)  # API: unverified
        return str(val) if val else None
    except Exception:
        return None


def _configure_member_data(
    s: Session,
    data: Any,
    *,
    buckling_coef_y: float | None,
    buckling_coef_z: float | None,
    buckling_length_y_m: float | None,
    buckling_length_z_m: float | None,
    ltb_enabled: bool | None,
    ltb_length_upper_coef: float | None,
    ltb_length_lower_coef: float | None,
    deflection_limit_y_ratio: float | None,
    deflection_limit_z_ratio: float | None,
) -> list[str]:
    """Configura longitudes de pandeo, pandeo lateral y flecha límite sobre IRDimMembDefData."""
    om = s.om
    notes: list[str] = []
    ldt = getattr(om, "IRDimMembDefLengthDataType", None)  # API: unverified
    if buckling_length_y_m is not None and ldt is not None:
        ly_t = unverified("IRDimMembDefLengthDataType.I_DMDLDT_LENGTH_Y", lambda: ldt.I_DMDLDT_LENGTH_Y, _STEEL_HINT)  # API: unverified
        unverified("IRDimMembDefData.SetLengthYZUV", lambda: data.SetLengthYZUV(ly_t, float(buckling_length_y_m)), _STEEL_HINT)  # API: unverified
    if buckling_length_z_m is not None and ldt is not None:
        lz_t = unverified("IRDimMembDefLengthDataType.I_DMDLDT_LENGTH_Z", lambda: ldt.I_DMDLDT_LENGTH_Z, _STEEL_HINT)  # API: unverified
        unverified("IRDimMembDefData.SetLengthYZUV", lambda: data.SetLengthYZUV(lz_t, float(buckling_length_z_m)), _STEEL_HINT)  # API: unverified

    ddt = getattr(om, "IRDimMembDefDeflDataType", None)  # API: unverified
    if ddt is not None and (deflection_limit_y_ratio is not None or deflection_limit_z_ratio is not None):
        for attr, ratio in (("I_DMDDDT_DEFL_Y", deflection_limit_y_ratio), ("I_DMDDDT_DEFL_Z", deflection_limit_z_ratio)):
            if ratio is not None:
                dt = unverified(f"IRDimMembDefDeflDataType.{attr}", lambda a=attr: getattr(ddt, a), _STEEL_HINT)  # API: unverified
                setter = getattr(data, "SetDeflYZ", None) or getattr(data, "SetDeflectionYZ", None)  # API: unverified
                if setter is not None:
                    unverified("IRDimMembDefData.SetDeflYZ", lambda fn=setter, d=dt, r=ratio: fn(d, float(r)), _STEEL_HINT)  # API: unverified
                else:
                    notes.append(f"La API no expone SetDeflYZ para {attr}; ajusta L/{ratio:.0f} manualmente.")

    cp = getattr(data, "CodeParams", None)  # API: unverified
    if cp is not None:
        for attr, val in (
            ("BuckLengthCoeffY", buckling_coef_y),
            ("BuckLengthCoeffZ", buckling_coef_z),
            ("LateralBuckling", ltb_enabled),
            ("LatBuckCoeffUpper", ltb_length_upper_coef),
            ("LatBuckCoeffLower", ltb_length_lower_coef),
        ):
            if val is not None and hasattr(cp, attr):
                setattr(cp, attr, val)
        try:
            data.CodeParams = cp  # API: unverified
        except Exception as exc:
            notes.append(f"No se pudo reescribir CodeParams: {exc}")
    elif any(x is not None for x in (buckling_coef_y, buckling_coef_z, ltb_enabled)):
        notes.append("Esta norma/versión no expone CodeParams directo en IRDimMembDefData.")
    return notes


def _read_member_type(s: Session, name: str) -> dict[str, Any]:
    lt = unverified("IRobotLabelType.I_LT_MEMBER_TYPE", lambda: s.om.IRobotLabelType.I_LT_MEMBER_TYPE, _STEEL_HINT)  # API: unverified
    lbl = s.structure.Labels.Get(lt, name)
    data = getattr(lbl, "Data", None)
    cp = getattr(data, "CodeParams", None)
    out: dict[str, Any] = {
        "name": str(lbl.Name),
        "code": active_steel_code(s),
        "assigned_bars": int(s.structure.Selections.CreateByLabel(s.om.IRobotObjectType.I_OT_BAR, lt, name).Count),
    }
    if cp is not None:
        for attr, key in (
            ("BuckLengthCoeffY", "buckling_coef_y"),
            ("BuckLengthCoeffZ", "buckling_coef_z"),
            ("LateralBuckling", "ltb_enabled"),
            ("LatBuckCoeffUpper", "ltb_length_upper_coef"),
            ("LatBuckCoeffLower", "ltb_length_lower_coef"),
        ):
            val = getattr(cp, attr, None)
            if val is not None:
                out[key] = val
    return out


def _work_define_steel_member_type(
    s: Session,
    name: str,
    buckling_coef_y: float | None,
    buckling_coef_z: float | None,
    buckling_length_y_m: float | None,
    buckling_length_z_m: float | None,
    ltb_enabled: bool | None,
    ltb_length_upper_coef: float | None,
    ltb_length_lower_coef: float | None,
    deflection_limit_y_ratio: float | None,
    deflection_limit_z_ratio: float | None,
    selection: Selection,
    overwrite: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    lt = unverified("IRobotLabelType.I_LT_MEMBER_TYPE", lambda: s.om.IRobotLabelType.I_LT_MEMBER_TYPE, _STEEL_HINT)  # API: unverified
    labels = s.structure.Labels
    existed = bool(labels.Exist(lt, name))
    if existed and not overwrite:
        raise ToolError(f"Ya existe el tipo de barra '{name}'. Usa overwrite=true para actualizarlo.")

    bar_ids: list[int] = []
    if selection:
        bar_sel = s.select(s.om.IRobotObjectType.I_OT_BAR, selection)
        bar_ids = [int(bar_sel.Get(i)) for i in range(1, int(bar_sel.Count) + 1)]
        if not bar_ids:
            raise ToolError(f"La selección '{selection}' no contiene barras.")

    prev_labels = {
        bid: (str(bar.GetLabelName(lt)) if bar.HasLabel(lt) else None)
        for bid in bar_ids
        for bar in (s.om.IRobotBar(s.structure.Bars.Get(bid)),)
    }
    plan = {
        "name": name,
        "code": active_steel_code(s),
        "action": "overwrite" if existed else "create",
        "assign_bars_count": len(bar_ids),
        "params": {
            "buckling_coef_y": buckling_coef_y, "buckling_coef_z": buckling_coef_z,
            "buckling_length_y_m": buckling_length_y_m, "buckling_length_z_m": buckling_length_z_m,
            "ltb_enabled": ltb_enabled, "deflection_limit_y_ratio": deflection_limit_y_ratio, "deflection_limit_z_ratio": deflection_limit_z_ratio,
        },
    }

    def apply() -> dict[str, Any]:
        lbl = labels.Get(lt, name) if existed else labels.Create(lt, name)
        data = s.om.IRDimMembDefData(lbl.Data) if hasattr(s.om, "IRDimMembDefData") else lbl.Data  # API: unverified
        notes = _configure_member_data(
            s,
            data,
            buckling_coef_y=buckling_coef_y,
            buckling_coef_z=buckling_coef_z,
            buckling_length_y_m=buckling_length_y_m,
            buckling_length_z_m=buckling_length_z_m,
            ltb_enabled=ltb_enabled,
            ltb_length_upper_coef=ltb_length_upper_coef,
            ltb_length_lower_coef=ltb_length_lower_coef,
            deflection_limit_y_ratio=deflection_limit_y_ratio,
            deflection_limit_z_ratio=deflection_limit_z_ratio,
        )
        labels.Store(lbl)
        for bid in bar_ids:
            s.om.IRobotBar(s.structure.Bars.Get(bid)).SetLabel(lt, name)
        readback = _read_member_type(s, name)
        return {"readback": readback, **({"notes": notes} if notes else {})}

    def rollback() -> list[Any]:
        reverted: list[Any] = []
        for bid, old_name in prev_labels.items():
            bar = s.om.IRobotBar(s.structure.Bars.Get(bid))
            if old_name:
                bar.SetLabel(lt, old_name)
                reverted.append(bid)
            elif hasattr(bar, "RemoveLabel"):
                bar.RemoveLabel(lt)
                reverted.append(bid)
        if not existed:
            try:
                labels.Delete(lt, name)  # API: unverified
                reverted.append(name)
            except Exception:
                pass
        return reverted

    return _execute(
        s,
        tool="robot_define_steel_member_type",
        plan=plan,
        dry_run=dry_run,
        discard_results=discard_results,
        affects_results=bool(bar_ids) or existed,
        apply=apply,
        rollback=rollback,
    )


def _work_create_steel_design_group(
    s: Session,
    group_no: int,
    name: str | None,
    bars: str,
    sections_family: str | list[str],
    material: str | None,
    overwrite: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    bar_sel = s.select(s.om.IRobotObjectType.I_OT_BAR, bars)
    bar_ids = [int(bar_sel.Get(i)) for i in range(1, int(bar_sel.Count) + 1)]
    if not bar_ids:
        raise ToolError(f"La selección '{bars}' no contiene ninguna barra.")
    rdm = rdim_steel_server(s)
    gs = rdm.GroupsService
    existing_nos = {int(gs.GetUserNo(i)) for i in range(1, int(gs.Count) + 1)}
    existed = group_no in existing_nos
    if existed and not overwrite:
        raise ToolError(f"Ya existe el grupo de dimensionamiento {group_no}. Usa overwrite=true para modificarlo.")
    fam_list = [sections_family] if isinstance(sections_family, str) else list(sections_family)
    if not fam_list:
        raise ToolError("Indica al menos una familia o sección candidata en 'sections_family'.")
    grp_name = name or f"GRP_{group_no}"
    plan = {"group_no": group_no, "name": grp_name, "bars": bar_ids, "sections_family": fam_list, "material": material, "action": "overwrite" if existed else "create"}

    def apply() -> dict[str, Any]:
        grp = gs.Get(group_no) if existed else gs.New(0, group_no)
        if hasattr(grp, "Name"):
            grp.Name = grp_name  # API: unverified
        if hasattr(grp, "SetMembList"):
            st = s.om.IRDimStream(rdm.Connection.GetStream())  # API: unverified
            st.Clear()
            st.WriteText(" ".join(str(b) for b in bar_ids))
            grp.SetMembList(st)  # API: unverified
        if hasattr(grp, "SetProfsList"):
            st_p = s.om.IRDimStream(rdm.Connection.GetStream())  # API: unverified
            st_p.Clear()
            st_p.WriteText(";".join(fam_list))
            grp.SetProfsList(st_p)  # API: unverified
        if material and hasattr(grp, "Material"):
            grp.Material = material  # API: unverified
        gs.Save(grp)
        saved_grp = gs.Get(group_no)
        readback = {"group_no": group_no, "name": str(getattr(saved_grp, "Name", grp_name)), "bars": bar_ids, "sections_family": fam_list}
        return {"readback": readback}

    def rollback() -> list[Any]:
        if not existed:
            gs.Delete(group_no)
            return [group_no]
        return []

    return _execute(
        s,
        tool="robot_create_steel_design_group",
        plan=plan,
        dry_run=dry_run,
        discard_results=discard_results,
        affects_results=False,
        apply=apply,
        rollback=rollback,
    )


async def robot_define_steel_member_type(
    name: Annotated[str, Field(min_length=1, max_length=60, description="Nombre del tipo de barra de acero.")],
    buckling_coef_y: Annotated[float | None, Field(gt=0, description="Coeficiente de longitud de pandeo Ky (eje fuerte).")] = None,
    buckling_coef_z: Annotated[float | None, Field(gt=0, description="Coeficiente de longitud de pandeo Kz (eje débil).")] = None,
    buckling_length_y_m: Annotated[float | None, Field(gt=0, description="Longitud de pandeo absoluta Lcr,y (m).")] = None,
    buckling_length_z_m: Annotated[float | None, Field(gt=0, description="Longitud de pandeo absoluta Lcr,z (m).")] = None,
    ltb_enabled: Annotated[bool | None, Field(description="Habilitar comprobación de pandeo lateral (vuelco).")] = None,
    ltb_length_upper_coef: Annotated[float | None, Field(gt=0, description="Coeficiente de pandeo lateral ala superior.")] = None,
    ltb_length_lower_coef: Annotated[float | None, Field(gt=0, description="Coeficiente de pandeo lateral ala inferior.")] = None,
    deflection_limit_y_ratio: Annotated[float | None, Field(gt=0, description="Flecha admisible L/n en y (p. ej. 250).")] = None,
    deflection_limit_z_ratio: Annotated[float | None, Field(gt=0, description="Flecha admisible L/n en z (p. ej. 300).")] = None,
    selection: Selection = None,
    overwrite: Annotated[bool, Field(description="true = sobrescribe si la etiqueta ya existe.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Define parámetros de barra metálica (pandeo, vuelco lateral, flecha límite) y opcionalmente los asigna a barras."""
    return await on_robot(
        lambda s: _work_define_steel_member_type(
            s,
            name,
            buckling_coef_y,
            buckling_coef_z,
            buckling_length_y_m,
            buckling_length_z_m,
            ltb_enabled,
            ltb_length_upper_coef,
            ltb_length_lower_coef,
            deflection_limit_y_ratio,
            deflection_limit_z_ratio,
            selection,
            overwrite,
            dry_run,
            discard_results,
        )
    )


async def robot_create_steel_design_group(
    group_no: Annotated[int, Field(ge=1, description="Número de grupo de dimensionamiento.")] = 1,
    bars: Annotated[str, Field(description="Selección explícita de barras del grupo (p. ej. '1to6').")] = "",
    sections_family: Annotated[str | list[str], Field(description="Familia o lista de perfiles candidatos (p. ej. 'IPE' o ['IPE 240', 'IPE 270', 'IPE 300']).")] = "IPE",
    name: Annotated[str | None, Field(description="Nombre descriptivo del grupo.")] = None,
    material: Annotated[str | None, Field(description="Material opcional del grupo.")] = None,
    overwrite: Annotated[bool, Field(description="true = sobrescribe si el grupo ya existe.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea o actualiza un grupo de barras metálicas con su familia de perfiles candidatos para dimensionamiento óptimo."""
    return await on_robot(
        lambda s: _work_create_steel_design_group(s, group_no, name, bars, sections_family, material, overwrite, dry_run, discard_results)
    )


def register_steel_setup(mcp: MCPServer) -> None:
    """Registra robot_define_steel_member_type y robot_create_steel_design_group."""
    mcp.tool(name="robot_define_steel_member_type", title="Definir tipo de barra de acero", annotations=WRITE)(robot_define_steel_member_type)
    mcp.tool(name="robot_create_steel_design_group", title="Crear grupo de dimensionamiento metálico", annotations=WRITE)(robot_create_steel_design_group)
