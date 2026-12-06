"""Lectura única de números escritos por el usuario (formato colombiano o el que envía el navegador).

Misma regla que PrecioCubetaField (forms.py):
    "85.000"     -> 85000        punto = separador de miles (grupos de 3 cifras)
    "85.000,50"  -> 85000.50     coma = decimales
    "40,5"       -> 40.5
    "40.5"       -> 40.5         un punto que no separa miles es decimal (lo envía el navegador)
Cualquier otra cosa (letras, "nan", "inf", "1e5", "1.2.3") es inválida.
"""
import re
from decimal import Decimal

_MILES = re.compile(r'-?\d{1,3}(?:\.\d{3})+(?:,\d+)?')
_SIMPLE = re.compile(r'-?\d+(?:[.,]\d+)?')
_ENTERO_MILES = re.compile(r'\d{1,3}(?:\.\d{3})+')


def convertir_numero(texto):
    """Devuelve un Decimal o lanza ValueError si el texto no es un número válido."""
    texto = str(texto or '').strip().replace(' ', '')
    if _MILES.fullmatch(texto):
        return Decimal(texto.replace('.', '').replace(',', '.'))
    if _SIMPLE.fullmatch(texto):
        return Decimal(texto.replace(',', '.'))
    raise ValueError(f'"{texto}" no es un número válido')


def convertir_entero(texto):
    """Entero sin signo: "1500" o "1.500". Lanza ValueError con decimales, signos o letras."""
    texto = str(texto or '').strip().replace(' ', '')
    if _ENTERO_MILES.fullmatch(texto):
        texto = texto.replace('.', '')
    if not (texto.isascii() and texto.isdigit()):
        raise ValueError(f'"{texto}" no es un número entero')
    return int(texto)
