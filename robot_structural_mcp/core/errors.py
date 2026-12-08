"""Traducción de errores COM de Robot y mensajes compartidos."""

from __future__ import annotations

from mcp.server.mcpserver.exceptions import ToolError

STARTING_MESSAGE = "Robot todavía está arrancando. Espera a que termine de abrirse y reintenta en unos segundos."


def _translate(exc: Exception) -> ToolError:
    """Convierte excepciones COM/.NET de Robot en mensajes claros en español."""
    hresult = getattr(exc, "HResult", None)
    code = f" (HRESULT 0x{hresult & 0xFFFFFFFF:08X})" if isinstance(hresult, int) else ""
    message = str(getattr(exc, "Message", None) or exc)
    if (isinstance(hresult, int) and (hresult & 0xFFFFFFFF) == 0x80080005) or "80080005" in message.upper():
        return ToolError(
            f"Robot no respondió a la activación COM{code}: {message}. "
            "Es probable que Robot esté mostrando un diálogo (p. ej. recuperación de archivos tras un cierre inesperado "
            "o un aviso modal); respóndelo en Robot y reintenta."
        )
    return ToolError(
        f"Robot rechazó la operación{code}: {message}. "
        "Comprueba que no haya un diálogo abierto en Robot ni un cálculo en curso."
    )
