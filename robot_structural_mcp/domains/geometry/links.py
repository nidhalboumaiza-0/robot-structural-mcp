"""Uniones rígidas (master-slave) y compatibilidades entre nudos."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.guard import _execute
from ...core.schema import OVERWRITE, READ_ONLY, WRITE, DiscardResults, DryRun
from ...core.session import Session

DofName = Literal["UX", "UY", "UZ", "RX", "RY", "RZ"]
_ALL_DOFS: tuple[DofName, ...] = ("UX", "UY", "UZ", "RX", "RY", "RZ")
_RLINK_HINT = "Define o consulta las uniones rígidas manualmente en Robot (Geometría > Atributos adicionales > Uniones rígidas)."
_COMP_HINT = "Define o consulta nudos compatibles manualmente en Robot (Geometría > Atributos adicionales > Nudos compatibles)."


def _resolve_dofs(preset: Literal["rigid"] | None, dofs: list[DofName] | None) -> tuple[DofName, ...]:
    if dofs is not None:
        unique = tuple(d for d in _ALL_DOFS if d in set(dofs))
        if not unique:
            raise ToolError("Debes indicar al menos un grado de libertad en dofs (UX, UY, UZ, RX, RY, RZ).")
        return unique
    if preset == "rigid":
        return _ALL_DOFS
    raise ToolError("Indica preset='rigid' o una lista explícita de dofs.")


def _set_dof_flags(data: Any, active_dofs: tuple[DofName, ...], iface_name: str, hint: str) -> None:
    def _write() -> None:
        active = set(active_dofs)
        data.UX = "UX" in active  # API: unverified
        data.UY = "UY" in active  # API: unverified
        data.UZ = "UZ" in active  # API: unverified
        data.RX = "RX" in active  # API: unverified
        data.RY = "RY" in active  # API: unverified
        data.RZ = "RZ" in active  # API: unverified

    unverified(f"{iface_name}.UX..RZ", _write, hint)


def _read_dof_flags(data: Any, iface_name: str, hint: str) -> list[str]:
    def _read() -> list[str]:
        flags = (
            ("UX", bool(data.UX)),  # API: unverified
            ("UY", bool(data.UY)),  # API: unverified
            ("UZ", bool(data.UZ)),  # API: unverified
            ("RX", bool(data.RX)),  # API: unverified
            ("RY", bool(data.RY)),  # API: unverified
            ("RZ", bool(data.RZ)),  # API: unverified
        )
        return [name for name, val in flags if val]

    return unverified(f"{iface_name}.UX..RZ", _read, hint)


def _parse_slave_numbers(s: Session, text: str) -> list[int]:
    if not text or not text.strip():
        return []
    sel = s.select(s.om.IRobotObjectType.I_OT_NODE, text)
    return [int(sel.Get(i)) for i in range(1, sel.Count + 1)]


def _read_rigid_links_list(s: Session) -> list[dict[str, Any]]:
    om = s.om
    labels = s.structure.Labels
    lt_rl = om.IRobotLabelType.I_LT_NODE_RIGID_LINK
    srv = unverified("IRobotNodeServer.RigidLinks", lambda: s.structure.Nodes.RigidLinks, _RLINK_HINT)  # API: unverified
    count = int(unverified("IRobotNodeRigidLinkServer.Count", lambda: srv.Count, _RLINK_HINT))  # API: unverified
    items: list[dict[str, Any]] = []
    for i in range(1, count + 1):
        defn = unverified("IRobotNodeRigidLinkServer.Get", lambda idx=i: srv.Get(idx), _RLINK_HINT)  # API: unverified
        master = int(unverified("IRobotNodeRigidLinkDef.Master", lambda d=defn: d.Master, _RLINK_HINT))  # API: unverified
        slaves_txt = str(unverified("IRobotNodeRigidLinkDef.Slaves", lambda d=defn: d.Slaves, _RLINK_HINT))  # API: unverified
        lbl_name = str(unverified("IRobotNodeRigidLinkDef.LabelName", lambda d=defn: d.LabelName, _RLINK_HINT))  # API: unverified
        entry: dict[str, Any] = {
            "index": i,
            "master_node": master,
            "slave_nodes": _parse_slave_numbers(s, slaves_txt),
            "label": lbl_name,
        }
        if lbl_name and labels.Exist(lt_rl, lbl_name):
            rdata = om.IRobotNodeRigidLinkData(labels.Get(lt_rl, lbl_name).Data)
            entry["dofs"] = _read_dof_flags(rdata, "IRobotNodeRigidLinkData", _RLINK_HINT)
        items.append(entry)
    return items


def _work_list_rigid_links(s: Session) -> dict[str, Any]:
    items = _read_rigid_links_list(s)
    return {"total": len(items), "items": items}


async def robot_list_rigid_links() -> dict[str, Any]:
    """Lista las uniones rígidas (master-slave) del modelo con sus nudos esclavos y GDL bloqueados."""
    return await on_robot(_work_list_rigid_links)


def _ensure_nodes_exist(s: Session, nums: list[int]) -> None:
    srv = s.structure.Nodes
    missing = [n for n in nums if not srv.Exist(n)]
    if missing:
        raise ToolError(f"No existen los nudos {missing} en el modelo.")


def _work_create_rigid_link(
    s: Session,
    master: int,
    slaves: list[int],
    preset: Literal["rigid"] | None,
    dofs: list[DofName] | None,
    label_name: str | None,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    labels = s.structure.Labels
    lt_rl = om.IRobotLabelType.I_LT_NODE_RIGID_LINK
    unique_slaves = list(dict.fromkeys(slaves))
    if master in unique_slaves:
        raise ToolError(f"El nudo maestro {master} no puede aparecer también en slave_nodes.")
    _ensure_nodes_exist(s, [master, *unique_slaves])
    chosen_dofs = _resolve_dofs(preset, dofs)
    existing = _read_rigid_links_list(s)
    slave_to_master = {sn: row["master_node"] for row in existing for sn in row["slave_nodes"]}
    conflicts = {sn: slave_to_master[sn] for sn in unique_slaves if sn in slave_to_master and slave_to_master[sn] != master}
    if conflicts:
        raise ToolError(f"Nudos esclavos ya vinculados a otro nudo maestro: {conflicts}. Quita la unión previa primero.")

    chosen_label = label_name.strip() if label_name else ("MCP_RLINK_RIGID" if chosen_dofs == _ALL_DOFS else f"MCP_RLINK_{'_'.join(chosen_dofs)}")
    slaves_text = " ".join(str(n) for n in unique_slaves)
    had_master = any(row["master_node"] == master for row in existing)
    had_label = bool(labels.Exist(lt_rl, chosen_label))
    plan = {
        "action": "replace" if had_master else "create",
        "rigid_link": {"master_node": master, "slave_nodes": unique_slaves, "dofs": list(chosen_dofs), "label": chosen_label},
    }

    def apply() -> dict[str, Any]:
        lbl = labels.Get(lt_rl, chosen_label) if labels.Exist(lt_rl, chosen_label) else labels.Create(lt_rl, chosen_label)
        _set_dof_flags(om.IRobotNodeRigidLinkData(lbl.Data), chosen_dofs, "IRobotNodeRigidLinkData", _RLINK_HINT)
        labels.Store(lbl)
        srv = unverified("IRobotNodeServer.RigidLinks", lambda: s.structure.Nodes.RigidLinks, _RLINK_HINT)  # API: unverified
        unverified("IRobotNodeRigidLinkServer.Set", lambda: srv.Set(master, slaves_text, chosen_label), _RLINK_HINT)  # API: unverified
        links_now = _read_rigid_links_list(s)
        found = next((row for row in links_now if row["master_node"] == master), None)
        if found is None or not set(unique_slaves).issubset(set(found["slave_nodes"])):
            raise ToolError(f"Robot no confirmó la unión rígida del maestro {master} con esclavos {unique_slaves}.")
        return {"rigid_link_after": found}

    def rollback() -> list[str]:
        reverted: list[str] = []
        if not had_master:
            srv = unverified("IRobotNodeServer.RigidLinks", lambda: s.structure.Nodes.RigidLinks, _RLINK_HINT)  # API: unverified
            unverified("IRobotNodeRigidLinkServer.Delete", lambda: srv.Delete(master), _RLINK_HINT)  # API: unverified
            reverted.append(f"rigid_link:{master}")
        if not had_label and labels.Exist(lt_rl, chosen_label):
            unverified("IRobotLabelServer.Delete", lambda: labels.Delete(lt_rl, chosen_label), _RLINK_HINT)  # API: unverified
            reverted.append(f"label:{chosen_label}")
        return reverted

    return _execute(
        s, tool="robot_create_rigid_link", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=True, rollback=rollback
    )


async def robot_create_rigid_link(
    master_node: Annotated[int, Field(ge=1, description="Número del nudo maestro (principal).")],
    slave_nodes: Annotated[list[int], Field(min_length=1, max_length=200, description="Números de nudos esclavos vinculados al maestro.")],
    preset: Annotated[Literal["rigid"] | None, Field(description="Preselección 'rigid' = vincula los 6 GDL (UX..RZ).")] = "rigid",
    dofs: Annotated[
        list[DofName] | None,
        Field(description="Lista explícita de GDL acoplados: ['UX','UY','UZ','RX','RY','RZ']. Si se indica, prevalece sobre preset."),
    ] = None,
    label_name: Annotated[str | None, Field(min_length=1, max_length=40, description="Nombre de etiqueta de unión rígida. Omitir = automático.")] = None,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea o actualiza una unión rígida entre un nudo maestro y uno o más nudos esclavos.

    Valida que todos los nudos existan, que el maestro no esté entre los esclavos y que ningún esclavo
    pertenezca ya a otro maestro. Relee la unión creada desde Robot.
    """
    return await on_robot(lambda s: _work_create_rigid_link(s, master_node, slave_nodes, preset, dofs, label_name, dry_run, discard_results))


def _read_compatibilities_list(s: Session) -> list[dict[str, Any]]:
    om = s.om
    labels = s.structure.Labels
    lt_cp = om.IRobotLabelType.I_LT_NODE_COMPATIBILITY
    srv = unverified("IRobotNodeServer.CompatibleNodes", lambda: s.structure.Nodes.CompatibleNodes, _COMP_HINT)  # API: unverified
    count = int(unverified("IRobotNodeCompatibilityServer.Count", lambda: srv.Count, _COMP_HINT))  # API: unverified
    items: list[dict[str, Any]] = []
    for i in range(1, count + 1):
        defn = unverified("IRobotNodeCompatibilityServer.Get", lambda idx=i: srv.Get(idx), _COMP_HINT)  # API: unverified
        main_n = int(unverified("IRobotNodeCompatibilityDef.Main", lambda d=defn: d.Main, _COMP_HINT))  # API: unverified
        comp_n = int(unverified("IRobotNodeCompatibilityDef.Compatible", lambda d=defn: d.Compatible, _COMP_HINT))  # API: unverified
        lbl_name = str(unverified("IRobotNodeCompatibilityDef.LabelName", lambda d=defn: d.LabelName, _COMP_HINT))  # API: unverified
        entry: dict[str, Any] = {"index": i, "main_node": main_n, "compatible_node": comp_n, "label": lbl_name}
        if lbl_name and labels.Exist(lt_cp, lbl_name):
            cdata = om.IRobotNodeCompatibilityData(labels.Get(lt_cp, lbl_name).Data)
            entry["dofs"] = _read_dof_flags(cdata, "IRobotNodeCompatibilityData", _COMP_HINT)
        items.append(entry)
    return items


async def robot_list_node_compatibilities() -> dict[str, Any]:
    """Lista las compatibilidades entre nudos definidas en el modelo (si esta versión de Robot las expone vía COM)."""
    return await on_robot(lambda s: {"total": len(items := _read_compatibilities_list(s)), "items": items})


def _work_create_node_compatibility(
    s: Session,
    main_node: int,
    compatible_node: int,
    dofs: list[DofName],
    label_name: str | None,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    labels = s.structure.Labels
    lt_cp = om.IRobotLabelType.I_LT_NODE_COMPATIBILITY
    if main_node == compatible_node:
        raise ToolError("main_node y compatible_node deben ser nudos distintos.")
    _ensure_nodes_exist(s, [main_node, compatible_node])
    chosen_dofs = _resolve_dofs(None, dofs)
    srv = unverified("IRobotNodeServer.CompatibleNodes", lambda: s.structure.Nodes.CompatibleNodes, _COMP_HINT)  # API: unverified
    existing = _read_compatibilities_list(s)
    chosen_label = label_name.strip() if label_name else f"MCP_COMP_{'_'.join(chosen_dofs)}"
    had_pair = any(r["main_node"] == main_node and r["compatible_node"] == compatible_node for r in existing)
    had_label = bool(labels.Exist(lt_cp, chosen_label))
    plan = {
        "action": "replace" if had_pair else "create",
        "compatibility": {"main_node": main_node, "compatible_node": compatible_node, "dofs": list(chosen_dofs), "label": chosen_label},
    }

    def apply() -> dict[str, Any]:
        lbl = labels.Get(lt_cp, chosen_label) if labels.Exist(lt_cp, chosen_label) else labels.Create(lt_cp, chosen_label)
        _set_dof_flags(om.IRobotNodeCompatibilityData(lbl.Data), chosen_dofs, "IRobotNodeCompatibilityData", _COMP_HINT)
        labels.Store(lbl)
        unverified("IRobotNodeCompatibilityServer.Set", lambda: srv.Set(main_node, compatible_node, chosen_label), _COMP_HINT)  # API: unverified
        after = next(
            (r for r in _read_compatibilities_list(s) if r["main_node"] == main_node and r["compatible_node"] == compatible_node),
            None,
        )
        if after is None:
            raise ToolError(f"Robot no confirmó la compatibilidad entre {main_node} y {compatible_node}.")
        return {"compatibility_after": after}

    def rollback() -> list[str]:
        reverted: list[str] = []
        if not had_pair:
            unverified("IRobotNodeCompatibilityServer.Delete", lambda: srv.Delete(main_node, compatible_node), _COMP_HINT)  # API: unverified
            reverted.append(f"compat:{main_node}-{compatible_node}")
        if not had_label and labels.Exist(lt_cp, chosen_label):
            unverified("IRobotLabelServer.Delete", lambda: labels.Delete(lt_cp, chosen_label), _COMP_HINT)  # API: unverified
            reverted.append(f"label:{chosen_label}")
        return reverted

    return _execute(
        s, tool="robot_create_node_compatibility", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=True, rollback=rollback
    )


async def robot_create_node_compatibility(
    main_node: Annotated[int, Field(ge=1, description="Número del nudo principal.")],
    compatible_node: Annotated[int, Field(ge=1, description="Número del nudo compatible.")],
    dofs: Annotated[list[DofName], Field(min_length=1, max_length=6, description="GDL acoplados entre ambos nudos: ['UX','UY',...].")],
    label_name: Annotated[str | None, Field(min_length=1, max_length=40, description="Nombre de etiqueta de compatibilidad. Omitir = automático.")] = None,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Define una compatibilidad de grados de libertad entre dos nudos existentes (requiere soporte COM en Robot)."""
    return await on_robot(lambda s: _work_create_node_compatibility(s, main_node, compatible_node, dofs, label_name, dry_run, discard_results))


def register_read(mcp: MCPServer) -> None:
    """Registra lectura de uniones rígidas y compatibilidades."""
    mcp.tool(name="robot_list_rigid_links", title="Listar uniones rígidas", annotations=READ_ONLY)(robot_list_rigid_links)
    mcp.tool(name="robot_list_node_compatibilities", title="Listar compatibilidades nodales", annotations=READ_ONLY)(
        robot_list_node_compatibilities
    )


def register_write(mcp: MCPServer) -> None:
    """Registra creación de uniones rígidas y compatibilidades."""
    mcp.tool(name="robot_create_rigid_link", title="Crear unión rígida entre nudos", annotations=OVERWRITE)(robot_create_rigid_link)
    mcp.tool(name="robot_create_node_compatibility", title="Crear compatibilidad nodal", annotations=WRITE)(robot_create_node_compatibility)
