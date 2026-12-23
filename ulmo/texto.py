"""Utilidades de texto: normalização sem acento para buscas."""

import unicodedata


def normaliza(texto):
    """Minúsculas e sem acentos: 'São Sebastião' -> 'sao sebastiao'."""
    sem = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in sem if not unicodedata.combining(c)).lower().strip()
