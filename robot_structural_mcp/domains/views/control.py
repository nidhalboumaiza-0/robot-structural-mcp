"""Control gráfico de vistas y restablecimiento limpio de Robot (9.5)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.schema import Cases
from ...core.session import Session
from ..results.common import _cases

VIEW_ANNOTATIONS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

_VIEW_HINT = "Ajusta la vista manualmente desde Ver > Proyección / Atributos de visualización."

_PROJECTION_ATTR = {
    "3d_xyz": "I_VP_3DXYZ",
    "xy": "I_VP_XY",
    "xz": "I_VP_XZ",
    "yz": "I_VP_YZ",
    "plan_storey": "I_VP_XY",
}

_DIAGRAM_ENUMS: dict[str, tuple[str, ...]] = {
    "FX": ("I_VDRT_NTM_FX",),
    "FY": ("I_VDRT_NTM_FY",),
    "FZ": ("I_VDRT_NTM_FZ",),
    "MX": ("I_VDRT_NTM_MX",),
    "MY": ("I_VDRT_NTM_MY",),
    "MZ": ("I_VDRT_NTM_MZ",),
    "DEFORMED": ("I_VDRT_DEFORMATION", "I_VDRT_EXACT_DEFORMATION"),
    "REACTIONS": (
        "I_VDRT_REACTION_FX",
        "I_VDRT_REACTION_FY",
        "I_VDRT_REACTION_FZ",
        "I_VDRT_REACTION_MX",
        "I_VDRT_REACTION_MY",
        "I_VDRT_REACTION_MZ",
    ),
}


def _active_view(s: Session) -> Any:
    vm = s.project.ViewMngr
    if int(vm.ViewCount) == 0:
        vt = unverified("IRobotViewType.I_VT_STANDARD", lambda: s.om.IRobotViewType.I_VT_STANDARD, _VIEW_HINT)  # API: unverified
        view = vm.CreateView(vt)
    else:
        view = vm.GetView(1)
    try:
        return s.om.IRobotView3(view)
    except Exception:
        return s.om.IRobotView(view)


def _set_display_attr(view: Any, om: Any, attr_name: str, value: bool) -> None:
    vda = unverified("IRobotViewDisplayAttributes", lambda: om.IRobotViewDisplayAttributes, _VIEW_HINT)  # API: unverified
    member = unverified(f"IRobotViewDisplayAttributes.{attr_name}", lambda: getattr(vda, attr_name), _VIEW_HINT)  # API: unverified
    unverified("IRobotViewDisplayParams.Set", lambda: view.ParamsDisplay.Set(member, bool(value)), _VIEW_HINT)  # API: unverified


def _apply_diagrams(view: Any, om: Any, diagrams: list[str], not_possible: list[dict[str, str]]) -> None:
    wanted = set(diagrams)
    try:
        vdrt = unverified("IRobotViewDiagramResultType", lambda: om.IRobotViewDiagramResultType, _VIEW_HINT)  # API: unverified
        pdiag = view.ParamsDiagram
        for key, enum_names in _DIAGRAM_ENUMS.items():
            on = key in wanted
            for ename in enum_names:
                val = getattr(vdrt, ename, None)  # API: unverified
                if val is not None:
                    unverified("IRobotViewDiagramParams.Set", lambda v=val, b=on: pdiag.Set(v, b), _VIEW_HINT)  # API: unverified
    except ToolError as exc:
        not_possible.append(
            {
                "step": "diagrams",
                "reason": str(exc),
                "manual_hint_fr": "Menu Résultats > Diagrammes des barres",
            }
        )
    if "PANEL_MAPS" in wanted or diagrams == []:
        map_on = "PANEL_MAPS" in wanted
        try:
            pfm = view.ParamsFeMap
            unverified("IRobotViewFeMapParams.Set", lambda: pfm.Set(map_on), _VIEW_HINT)  # API: unverified
        except Exception as exc:
            if map_on:
                not_possible.append(
                    {
                        "step": "panel_maps",
                        "reason": str(exc),
                        "manual_hint_fr": "Menu Résultats > Cartographies sur panneaux",
                    }
                )


def _try_step(step: str, manual_fr: str, fn: Any, completed: list[str], not_possible: list[dict[str, str]]) -> None:
    try:
        fn()
        completed.append(step)
    except Exception as exc:
        not_possible.append({"step": step, "reason": str(exc), "manual_hint_fr": manual_fr})


def apply_view_settings(
    s: Session,
    *,
    projection: str | None = None,
    storey: str | None = None,
    zoom_fit: bool = True,
    diagrams: list[str] | None = None,
    diagram_scale: int | None = None,
    normalize_diagrams: bool | None = None,
    cases: str | None = None,
    show_node_numbers: bool | None = None,
    show_bar_numbers: bool | None = None,
    show_sections: bool | None = None,
    show_supports: bool | None = None,
    show_loads: bool | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    """Aplica ajustes de proyección, diagramas, casos y visualización sobre la vista activa."""
    om = s.om
    view = _active_view(s)
    completed: list[str] = []
    not_possible: list[dict[str, str]] = []

    _try_step(
        "activate_window",
        "Menu Fenêtre > Activer la vue graphique",
        lambda: getattr(view, "Window", None) and view.Window.Activate(),
        completed,
        not_possible,
    )
    if projection is not None:
        attr = _PROJECTION_ATTR[projection]
        _try_step(
            f"projection:{projection}",
            "Menu Affichage > Projection",
            lambda: setattr(
                view,
                "Projection",
                unverified(f"IRobotViewProjection.{attr}", lambda: getattr(om.IRobotViewProjection, attr), _VIEW_HINT),  # API: unverified
            ),
            completed,
            not_possible,
        )
    if storey:
        if storey not in s.storey_names():
            raise ToolError(f"No existe el piso '{storey}'. Pisos: {s.storey_names()}.")
        _try_step(
            f"storey_filter:{storey}",
            "Menu Affichage > Vue en plan par étage",
            lambda: view.Selection.Set(
                om.IRobotObjectType.I_OT_BAR,
                s.structure.Selections.CreateByStorey(om.IRobotObjectType.I_OT_BAR, storey),
            ),
            completed,
            not_possible,
        )
    if cases is not None:
        case_list = _cases(s, cases, strict=True)
        csel = s.structure.Selections.Create(om.IRobotObjectType.I_OT_CASE)
        for c in case_list:
            csel.AddOne(c["number"])
        _try_step(
            "cases",
            "Liste déroulante des cas de charge",
            lambda: view.Selection.Set(om.IRobotObjectType.I_OT_CASE, csel),
            completed,
            not_possible,
        )
    if diagrams is not None:
        _apply_diagrams(view, om, diagrams, not_possible)
        if not any(x["step"] == "diagrams" for x in not_possible):
            completed.append("diagrams")
    if diagram_scale is not None:
        _try_step(
            "diagram_scale",
            "Menu Résultats > Diagrammes > Paramètres (Échelle)",
            lambda: setattr(view, "DiagramMagnification", int(diagram_scale)),
            completed,
            not_possible,
        )
    if normalize_diagrams is not None:
        _try_step(
            "normalize_diagrams",
            "Menu Résultats > Diagrammes > Paramètres (Normaliser)",
            lambda: setattr(
                view.ParamsDiagram,
                "PositiveNegative",
                unverified(
                    "IRobotViewDiagramSignDifferType",
                    lambda: (
                        om.IRobotViewDiagramSignDifferType.I_VDSDT_DIFFERENTIATED  # API: unverified
                        if normalize_diagrams
                        else om.IRobotViewDiagramSignDifferType.I_VDSDT_UNIFORM  # API: unverified
                    ),
                    _VIEW_HINT,
                ),
            ),
            completed,
            not_possible,
        )
    display_flags = (
        ("show_node_numbers", show_node_numbers, ("I_VDA_STRUCTURE_NODE_NUMBERS",)),
        ("show_bar_numbers", show_bar_numbers, ("I_VDA_STRUCTURE_BAR_NUMBERS",)),
        ("show_sections", show_sections, ("I_VDA_SECTIONS_SHAPE",)),
        ("show_supports", show_supports, ("I_VDA_STRUCTURE_SUPPORT_SYMBOLS",)),
        ("show_loads", show_loads, ("I_VDA_LOADS_SYMBOLS_CONCENTRATED", "I_VDA_LOADS_SYMBOLS_LINEAR", "I_VDA_LOADS_VALUES")),
    )
    for step_name, flag, attrs in display_flags:
        if flag is not None:
            _try_step(
                step_name,
                "Menu Affichage > Attributs",
                lambda a=attrs, v=flag: [_set_display_attr(view, om, item, v) for item in a],
                completed,
                not_possible,
            )
    if title is not None:
        _try_step("title", "Barre de titre de la vue", lambda: setattr(view, "Title", title), completed, not_possible)
    _try_step("redraw", "Menu Affichage > Redessiner / Zoom tout", lambda: view.Redraw(1 if zoom_fit else 0), completed, not_possible)
    _try_step("refresh", "Actualiser le gestionnaire de vues", lambda: s.project.ViewMngr.Refresh(), completed, not_possible)

    return {
        "updated": True,
        "projection": projection,
        "diagrams": diagrams,
        "zoom_fit": zoom_fit,
        "completed": completed,
        "not_possible": not_possible,
    }


def _work_reset_view(s: Session) -> dict[str, Any]:
    om = s.om
    vm = s.project.ViewMngr
    completed: list[str] = []
    not_possible: list[dict[str, str]] = []

    def _set_std_layout() -> None:
        lid = unverified("IRobotLayoutId", lambda: om.IRobotLayoutId, _VIEW_HINT)  # API: unverified
        std = getattr(lid, "I_LI_START", None) or getattr(lid, "I_LI_GEOMETRY", None)  # API: unverified
        if std is None:
            raise ToolError("Esta versión de Robot no expone I_LI_START / I_LI_GEOMETRY en IRobotLayoutId.")
        vm.CurrentLayout = std

    _try_step("standard_layout", "Menu Bureaux > Démarrage (ou Structure > Géométrie)", _set_std_layout, completed, not_possible)

    def _close_tables() -> None:
        # Cierre siempre FUERA de non_interactive: si Robot abre algún diálogo de confirmación, el usuario debe verlo.
        main_win = getattr(s.app, "Window", None)
        main_hwnd = int(getattr(main_win, "Handle", 0) or 0)
        while int(vm.TableCount) > 0:
            prev_count = int(vm.TableCount)
            tbl = vm.GetTable(prev_count)
            win = getattr(tbl, "Window", None)
            tbl_hwnd = int(getattr(win, "Handle", 0) or 0) if win is not None else 0
            if tbl_hwnd <= 0 or main_hwnd <= 0 or tbl_hwnd == main_hwnd:
                raise ToolError(
                    f"Handle de cuadro inválido o igual a la ventana principal (tbl={tbl_hwnd}, main={main_hwnd}); "
                    "se omite WM_CLOSE por seguridad."
                )
            win.SendMessage(0x0010, 0, 0)  # WM_CLOSE
            after_count = int(vm.TableCount)
            if after_count >= prev_count:
                raise ToolError(f"TableCount no bajó tras WM_CLOSE ({prev_count} -> {after_count}); cierre de cuadros detenido.")

    if int(getattr(vm, "TableCount", 0)) > 0:
        _try_step("close_tables", "Menu Fenêtre > Fermer tous les tableaux", _close_tables, completed, not_possible)

    res = apply_view_settings(
        s,
        projection="3d_xyz",
        zoom_fit=True,
        diagrams=[],
        show_loads=False,
    )
    completed.extend(res["completed"])
    not_possible.extend(res["not_possible"])
    return {
        "reset": True,
        "completed": completed,
        "not_possible": not_possible,
        "view_state": {"projection": "3d_xyz", "diagrams": [], "zoom_fit": True, "show_loads": False},
    }


async def robot_set_view(
    projection: Annotated[Literal["3d_xyz", "xy", "xz", "yz", "plan_storey"] | None, Field(description="Proyección de cámara.")] = None,
    storey: Annotated[str | None, Field(description="Piso a filtrar (útil con 'plan_storey').")] = None,
    zoom_fit: Annotated[bool, Field(description="true = encuadra toda la estructura al redibujar.")] = True,
    diagrams: Annotated[
        list[Literal["FX", "FY", "FZ", "MX", "MY", "MZ", "DEFORMED", "REACTIONS", "PANEL_MAPS"]] | None,
        Field(description="Diagramas a mostrar ([] = apagar todos; null = no tocar)."),
    ] = None,
    diagram_scale: Annotated[int | None, Field(ge=1, le=500, description="Amplificación de diagramas (%).")] = None,
    normalize_diagrams: Annotated[bool | None, Field(description="Diferenciación uniforme/signo de diagramas.")] = None,
    cases: Cases | None = None,
    show_node_numbers: Annotated[bool | None, Field(description="Mostrar números de nudos.")] = None,
    show_bar_numbers: Annotated[bool | None, Field(description="Mostrar números de barras.")] = None,
    show_sections: Annotated[bool | None, Field(description="Mostrar forma real de secciones.")] = None,
    show_supports: Annotated[bool | None, Field(description="Mostrar símbolos de apoyos.")] = None,
    show_loads: Annotated[bool | None, Field(description="Mostrar símbolos y valores de cargas.")] = None,
) -> dict[str, Any]:
    """Configura proyección, diagramas, casos visibles y atributos gráficos sin modificar el modelo."""
    return await on_robot(
        lambda s: apply_view_settings(
            s,
            projection=projection,
            storey=storey,
            zoom_fit=zoom_fit,
            diagrams=diagrams,
            diagram_scale=diagram_scale,
            normalize_diagrams=normalize_diagrams,
            cases=cases,
            show_node_numbers=show_node_numbers,
            show_bar_numbers=show_bar_numbers,
            show_sections=show_sections,
            show_supports=show_supports,
            show_loads=show_loads,
        )
    )


async def robot_reset_view() -> dict[str, Any]:
    """Devuelve Robot a una vista 3D XYZ limpia de la estructura, sin diagramas, encuadrada y en diseño estándar."""
    return await on_robot(_work_reset_view)


def register_view_control(mcp: MCPServer) -> None:
    """Registra robot_set_view y robot_reset_view."""
    mcp.tool(name="robot_set_view", title="Configurar vista gráfica de Robot", annotations=VIEW_ANNOTATIONS)(robot_set_view)
    mcp.tool(name="robot_reset_view", title="Restablecer vista 3D limpia", annotations=VIEW_ANNOTATIONS)(robot_reset_view)
