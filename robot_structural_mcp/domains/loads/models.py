"""Modelos Pydantic y constantes compartidas del dominio de cargas."""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

from ...core.formatting import enum_name
from ...core.session import Session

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


LoadIn = Annotated[Union[SelfWeightLoad, NodeForceLoad, BarUniformLoad, PanelUniformLoad], Field(discriminator="type")]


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
    col = s.structure.Cases.GetAll()
    table = {}
    for i in range(1, col.Count + 1):
        case = s.om.IRobotCase(col.Get(i))
        table[int(case.Number)] = (str(case.Name), enum_name(case.Type))
    return table
