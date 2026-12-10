"""Modelos Pydantic y constantes compartidas del dominio de cargas."""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

from ...core.formatting import enum_name
from ...core.session import Session
from ..geometry.edit_ops import Point3D

NATURES = {
    "PERMANENT": "I_CN_PERMANENT",
    "LIVE": "I_CN_EXPLOATATION",
    "WIND": "I_CN_WIND",
    "SNOW": "I_CN_SNOW",
    "SEISMIC": "I_CN_SEISMIC",
    "ACCIDENTAL": "I_CN_ACCIDENTAL",
    "TEMPERATURE": "I_CN_TEMPERATURE",
}
Nature = Literal["PERMANENT", "LIVE", "WIND", "SNOW", "SEISMIC", "ACCIDENTAL", "TEMPERATURE"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SelfWeightLoad(_Strict):
    type: Literal["self_weight"]
    factor: float = Field(default=1.0, gt=0, description="Multiplicador del peso propio (dirección −Z, toda la estructura).")


class NodeForceLoad(_Strict):
    type: Literal["node_force"]
    nodes: str = Field(description="Nudos cargados: '9 10', '5to8'.")
    fx_kn: float = 0.0
    fy_kn: float = 0.0
    fz_kn: float = Field(default=0.0, description="Fuerza global Z en kN; negativa = hacia abajo.")
    mx_knm: float = 0.0
    my_knm: float = 0.0
    mz_knm: float = 0.0


class BarUniformLoad(_Strict):
    type: Literal["bar_uniform"]
    bars: str = Field(description="Barras cargadas: '9to16'.")
    px_kn_m: float = 0.0
    py_kn_m: float = 0.0
    pz_kn_m: float = Field(default=0.0, description="Carga por metro en Z (kN/m); negativa = hacia abajo.")
    local: bool = Field(default=False, description="true = ejes locales de la barra; false = ejes globales.")


class PanelUniformLoad(_Strict):
    type: Literal["panel_uniform"]
    panels: str = Field(description="Paneles cargados: '100', '340to391'.")
    px_kn_m2: float = 0.0
    py_kn_m2: float = 0.0
    pz_kn_m2: float = Field(default=0.0, description="Carga superficial en Z (kN/m²); negativa = hacia abajo.")
    local: bool = Field(default=False, description="true = ejes locales del panel; false = ejes globales.")


class CladdingUniformLoad(_Strict):
    type: Literal["cladding_uniform"]
    claddings: str = Field(description="Revestimientos/bardages cargados: '19to28'.")
    px_kn_m2: float = 0.0
    py_kn_m2: float = 0.0
    pz_kn_m2: float = Field(default=0.0, description="Carga superficial en Z (kN/m²); negativa = hacia abajo.")
    local: bool = Field(default=False, description="true = ejes locales del revestimiento; false = ejes globales.")
    method: Literal["auto", "robot_cladding", "tributary"] = Field(
        default="auto",
        description="auto = intenta registro Robot sobre cladding y usa anchos tributarios si falla; tributary = convierte a BAR_UNIFORM.",
    )


class BarPointLoad(_Strict):
    type: Literal["bar_point"]
    bars: str = Field(description="Barras cargadas: '1to5'.")
    x: float = Field(ge=0, description="Posición desde el nudo inicial: 0-1 si relative=true, o en m si relative=false.")
    relative: bool = Field(default=True, description="true = coordenada relativa [0..1]; false = distancia en m.")
    fx_kn: float = 0.0
    fy_kn: float = 0.0
    fz_kn: float = Field(default=0.0, description="Fuerza puntual en Z (kN); negativa = hacia abajo.")
    mx_knm: float = 0.0
    my_knm: float = 0.0
    mz_knm: float = 0.0
    local: bool = Field(default=False, description="true = ejes locales de la barra; false = ejes globales.")


class BarTrapezoidLoad(_Strict):
    type: Literal["bar_trapezoid"]
    bars: str = Field(description="Barras cargadas: '1to5'.")
    x1: float = Field(ge=0, description="Posición inicial: 0-1 si relative=true, o m si relative=false.")
    x2: float = Field(gt=0, description="Posición final (> x1): 0-1 si relative=true, o m si relative=false.")
    relative: bool = Field(default=True, description="true = relativo [0..1]; false = absoluto en m.")
    px1_kn_m: float = 0.0
    py1_kn_m: float = 0.0
    pz1_kn_m: float = 0.0
    px2_kn_m: float = 0.0
    py2_kn_m: float = 0.0
    pz2_kn_m: float = 0.0
    local: bool = False
    projected: bool = False


class BarMomentLoad(_Strict):
    type: Literal["bar_moment"]
    bars: str = Field(description="Barras cargadas: '1to5'.")
    mx_knm_m: float = 0.0
    my_knm_m: float = 0.0
    mz_knm_m: float = 0.0
    local: bool = False


class BarThermalLoad(_Strict):
    type: Literal["bar_thermal"]
    bars: str = Field(description="Barras cargadas: '1to5'.")
    dt_c: float = Field(default=0.0, description="Variación uniforme de temperatura ΔT en °C.")
    dty_c: float = Field(default=0.0, description="Gradiente térmico en el espesor según eje local Y (°C).")
    dtz_c: float = Field(default=0.0, description="Gradiente térmico en el canto según eje local Z (°C).")


class PanelContourLoad(_Strict):
    type: Literal["panel_contour"]
    panels: str = Field(description="Paneles o revestimientos destino: '100', '19to28'.")
    points: list[Point3D] = Field(min_length=3, max_length=50, description="Vértices del contorno cargado en m.")
    px_kn_m2: float = 0.0
    py_kn_m2: float = 0.0
    pz_kn_m2: float = 0.0
    local: bool = False
    projected: bool = False


class PanelLinearLoad(_Strict):
    type: Literal["panel_linear"]
    panels: str = Field(description="Paneles o revestimientos cargados: '100', '19to28'.")
    p1: Point3D | None = Field(default=None, description="Inicio de la línea 3D en m (opcional; omitir = carga sobre bordes).")
    p2: Point3D | None = Field(default=None, description="Fin de la línea 3D en m (obligatorio si se indica p1).")
    px_kn_m: float = 0.0
    py_kn_m: float = 0.0
    pz_kn_m: float = 0.0
    mx_knm_m: float = 0.0
    my_knm_m: float = 0.0
    mz_knm_m: float = 0.0
    local: bool = False


class PanelPointLoad(_Strict):
    type: Literal["panel_point"]
    panels: str = Field(description="Paneles o revestimientos cargados: '100', '19to28'.")
    point: Point3D = Field(description="Coordenadas globales (x, y, z) en m del punto de aplicación sobre el panel.")
    fx_kn: float = 0.0
    fy_kn: float = 0.0
    fz_kn: float = 0.0
    mx_knm: float = 0.0
    my_knm: float = 0.0
    mz_knm: float = 0.0


class PanelHydrostaticLoad(_Strict):
    type: Literal["panel_hydrostatic"]
    panels: str = Field(description="Muros, paneles o revestimientos sometidos a empuje hidrostático.")
    fluid_level_z_m: float = Field(description="Cota de la superficie libre del fluido (Z global en m).")
    gamma_kn_m3: float = Field(gt=0, description="Peso específico del fluido en kN/m³ (p. ej. 9.81 o 10.0 para agua).")
    direction: Literal["local_z", "neg_local_z", "global_x", "global_y", "global_z"] = Field(
        default="local_z",
        description="Dirección del empuje p = γ·max(0, cota - z): local_z, neg_local_z o eje global.",
    )


class NodeDisplacementLoad(_Strict):
    type: Literal["node_displacement"]
    nodes: str = Field(description="Nudos con desplazamiento o asiento impuesto: '1to4'.")
    ux_mm: float = 0.0
    uy_mm: float = 0.0
    uz_mm: float = Field(default=0.0, description="Asiento/desplazamiento en Z en mm (negativo = descenso).")
    rx_mrad: float = 0.0
    ry_mrad: float = 0.0
    rz_mrad: float = 0.0


LoadIn = Annotated[
    Union[
        SelfWeightLoad,
        NodeForceLoad,
        BarUniformLoad,
        PanelUniformLoad,
        CladdingUniformLoad,
        BarPointLoad,
        BarTrapezoidLoad,
        BarMomentLoad,
        BarThermalLoad,
        PanelContourLoad,
        PanelLinearLoad,
        PanelPointLoad,
        PanelHydrostaticLoad,
        NodeDisplacementLoad,
    ],
    Field(discriminator="type"),
]


class FactorIn(_Strict):
    case: int = Field(ge=1, description="Número de caso existente.")
    factor: float = Field(description="Factor de mayoración; distinto de 0.")


class CombinationIn(_Strict):
    name: str = Field(min_length=1, max_length=60, description="Nombre, p. ej. '1.2D+1.6L'.")
    factors: list[FactorIn] = Field(min_length=1, max_length=30)
    type: Literal["ULS", "SLS", "ALS"] = Field(default="ULS", description="Estado límite: último, de servicio o accidental.")
    nature: Nature = "PERMANENT"
    number: int | None = Field(default=None, ge=1, description="Número de caso. Omitir = siguiente libre.")


def case_table(s: Session) -> dict[int, tuple[str, str]]:
    """Mapa {número_caso: (nombre, tipo)} de todos los casos del modelo."""
    from ...core.api import as_iface

    col = s.structure.Cases.GetAll()
    table = {}
    for i in range(1, col.Count + 1):
        case = as_iface(col.Get(i), "IRobotCase", s.om)
        table[int(case.Number)] = (str(case.Name), enum_name(case.Type))
    return table
