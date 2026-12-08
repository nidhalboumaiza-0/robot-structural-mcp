"""Sesión RobotOM, traductor de selecciones multiidioma y filtros de barras."""

from __future__ import annotations

import re
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from .formatting import enum_name

MAX_EXPLICIT_NUMBERS = 20000

_WORD = r"[^\W\d_]+"  # palabra clave de rango/paso en cualquier idioma: to, A, By, CA…
_SEL_TOKEN = re.compile(rf"^(\d+)(?:{_WORD}(\d+)(?:{_WORD}(\d+))?)?$")
_SEL_SPACED = re.compile(rf"(\d)\s+({_WORD})\s+(?=\d)")
_RANGE_IN_TEXT = re.compile(rf"\d({_WORD})\d")
_RANGE_ANY = re.compile(rf"(\d+){_WORD}(\d+)(?:{_WORD}(\d+))?")


def parse_selection(text: str) -> list[tuple[int, int, int]]:
    """'1to10By2 15' -> [(1, 10, 2), (15, 15, 1)]. Acepta la palabra clave de cualquier idioma."""
    ranges = []
    for token in re.split(r"[\s,;]+", _SEL_SPACED.sub(r"\1\2", text.strip())):
        if not token:
            continue
        match = _SEL_TOKEN.match(token)
        first = int(match.group(1)) if match else 0
        last = int(match.group(2) or first) if match else 0
        step = int(match.group(3) or 1) if match else 0
        if not match or last < first or step < 1:
            raise ToolError(
                f"Selección no válida: '{token}'. Formatos admitidos: '5', '1to10', '1to20By2', "
                "separados por espacios. Para todos los elementos, omite la selección."
            )
        ranges.append((first, last, step))
    return ranges


def canonical_selection(text: str) -> str:
    """Texto de selección de Robot (en su idioma) -> forma estable '1to4 9to12', '1to7By2'."""

    def fix(match: re.Match[str]) -> str:
        return f"{match.group(1)}to{match.group(2)}" + (f"By{match.group(3)}" if match.group(3) else "")

    return " ".join(_RANGE_ANY.sub(fix, text).split())


class Session:
    """Lo que recibe cada función que se ejecuta en el hilo COM."""

    def __init__(self, om: Any, app: Any) -> None:
        self.om = om
        self.app = app

    @property
    def project(self) -> Any:
        return self.app.Project

    @property
    def structure(self) -> Any:
        return self.app.Project.Structure

    def require_project(self) -> None:
        if not self.app.Project.IsActive:
            raise ToolError("Robot está abierto pero no hay ningún proyecto activo. Abre o crea un modelo y reintenta.")

    def select(
        self,
        obj_type: Any,
        text: str | None = None,
        *,
        storey: str | None = None,
        label: tuple[Any, str] | None = None,
    ) -> Any:
        """Selección de Robot: texto ('1to10 15'), piso y/o etiqueta, combinados con AND."""
        factory = self.structure.Selections
        if text and text.strip():
            sel = self._from_text(obj_type, text)
        else:
            sel = factory.CreateFull(obj_type)
        if storey:
            names = self.storey_names()
            if storey not in names:
                raise ToolError(f"No existe el piso '{storey}'. Pisos definidos: {names or 'ninguno'}.")
            sel.And(factory.CreateByStorey(obj_type, storey))
        if label:
            label_type, label_name = label
            if not self.structure.Labels.Exist(label_type, label_name):
                raise ToolError(f"No existe la etiqueta '{label_name}' en el proyecto. Lista las disponibles primero.")
            sel.And(factory.CreateByLabel(obj_type, label_type, label_name))
        return sel

    def _from_text(self, obj_type: Any, text: str) -> Any:
        """Traduce '1to10By2' a la sintaxis del idioma de Robot antes de FromText.

        La palabra clave de rango depende del idioma ('to' en inglés, 'A' en español) y un
        texto que Robot no entiende puede seleccionarlo TODO ('1to4' en español = todos), así
        que la palabra clave se aprende del propio Robot y los rangos con paso se expanden.
        """
        ranges = parse_selection(text)
        factory = self.structure.Selections
        found = _RANGE_IN_TEXT.search(str(factory.CreateFull(obj_type).ToText()))
        keyword = found.group(1) if found else None
        parts: list[str] = []
        requested = 0
        for first, last, step in ranges:
            size = (last - first) // step + 1
            requested += size
            if first == last:
                parts.append(str(first))
            elif step == 1 and keyword:
                parts.append(f"{first}{keyword}{last}")
            else:
                if size > MAX_EXPLICIT_NUMBERS:
                    raise ToolError(f"El rango {first}-{last} es demasiado grande para expandirlo; divídelo en tramos.")
                parts.extend(str(n) for n in range(first, last + 1, step))
        sel = factory.Create(obj_type)
        sel.FromText(" ".join(parts))
        if sel.Count > requested:  # Robot interpretó otra cosa: nunca devolver de más
            raise ToolError(f"Robot no interpretó la selección '{text}' como se esperaba. Usa números sueltos: '1 2 3'.")
        return sel

    def storey_names(self) -> list[str]:
        mngr = self.structure.Storeys
        return [str(mngr.Get(i).Name) for i in range(1, mngr.Count + 1)]


def bar_selection(
    s: Session,
    selection: str | None = None,
    section: str | None = None,
    storey: str | None = None,
    structural_type: str | None = None,
) -> Any:
    """Selección de barras combinando números, sección, piso y tipo estructural (AND).

    Robot no selecciona por tipo estructural, así que ese filtro recorre las barras que
    pasan los otros filtros (una lectura por barra).
    """
    om = s.om
    bar_type = om.IRobotObjectType.I_OT_BAR
    label = (om.IRobotLabelType.I_LT_BAR_SECTION, section) if section else None
    chosen = s.select(bar_type, selection, storey=storey, label=label)
    if not structural_type:
        return chosen
    server = s.structure.Bars
    kept = s.structure.Selections.Create(bar_type)
    for i in range(1, chosen.Count + 1):
        number = chosen.Get(i)
        if enum_name(server.GetStructuralType(number)) == structural_type:
            kept.AddOne(number)
    return kept
