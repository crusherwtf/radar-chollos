"""Estado del bien, coste real y reventa estimada.

La tabla datos/precios_reventa.json la crea un agente desde fuentes públicas (Back Market, CeX, Chrono24, coches.net…)
y la comprueba otro agente distinto; lo que no se pudo verificar no entra. Es ORIENTATIVA: Wallapop no se consulta
(bloquea las consultas automáticas), así que cada aviso lleva además el enlace para comprobarlo a mano."""
import json
import os
import re

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLA = os.path.join(RAIZ, "datos", "precios_reventa.json")

ESTADOS = [  # (regex, texto) — gana el primero que encaje
    (r"no funciona|averiad|sin funcionar|para piezas|roto\b|rota\b", "❌ No funciona / averiado"),
    (r"precintad|sin estrenar|a estrenar|embalaje original", "✨ Nuevo (precintado / sin estrenar)"),
    (r"\bnuevo\b|\bnueva\b", "✨ Nuevo"),
    (r"estado parado|\bparado\b", "⚠️ Parado (quizá solo pila/batería)"),
    (r"en marcha|funciona correctamente|funcionando", "✅ Usado, funciona"),
    (r"\busad[oa]\b|segunda mano", "♻️ Usado"),
]
_EST = [(re.compile(r, re.I), t) for r, t in ESTADOS]


def estado_texto(texto):
    """Estado que se deduce del texto de la descripción, o None si no lo dice."""
    for rx, t in _EST:
        if rx.search(texto or ""):
            return t
    return None


def es_nuevo(estado):
    return bool(estado) and estado.startswith("✨")


_cache = None


def tabla():
    global _cache
    if _cache is None:
        try:
            with open(TABLA, encoding="utf-8") as f:
                _cache = [dict(e, _rx=re.compile(e["patron"], re.I)) for e in json.load(f)
                          if e.get("verificado") and e.get("patron")]
        except (FileNotFoundError, json.JSONDecodeError, re.error, KeyError):
            _cache = []
    return _cache


def referencia(texto, categoria=None):
    """Fila de la tabla de reventa que encaja con el texto (la más específica: patrón más largo), o None.
    Con categoria, solo filas de esa categoría (un «carrera» en un portátil no es un TAG Heuer)."""
    filas = [e for e in tabla() if e.get("unidad", "€") == "€" and e["_rx"].search(texto or "")
             and (categoria is None or e.get("categoria") == categoria)]
    return max(filas, key=lambda e: len(e["patron"])) if filas else None


def reventa(texto, uds=1, estado=None, categoria=None):
    """(min, max, fila) de reventa estimada para todas las unidades, o None si el modelo no está en la tabla."""
    e = referencia(texto, categoria)
    if not e:
        return None
    lo, hi = e["usado_min"], e["usado_max"]
    if es_nuevo(estado) and e.get("nuevo_precintado"):
        lo = hi = e["nuevo_precintado"]
    return lo * uds, hi * uds, e


def coste(puja, prima_pct=0.0, iva_pct=0.0):
    """Lo que pagas de verdad: puja + comisión de compra, con IVA sobre ambas."""
    return puja * (1 + (prima_pct or 0) / 100) * (1 + (iva_pct or 0) / 100)


def eur(n):
    return f"{n:,.0f} €".replace(",", ".")


MARGEN_OBJETIVO = 0.25   # ganar al menos un 25 % sobre lo pagado


def puja_maxima(reventa_min, factor=1.0):
    """Puja más alta con la que, pagando comisión e IVA (factor = coste por € pujado), aún ganas un 25 %."""
    return reventa_min / (1 + MARGEN_OBJETIVO) / (factor or 1.0)


def linea_reventa(texto, uds, estado, coste_total, categoria=None, factor=1.0):
    """Línea «💰 Reventa…» para el aviso, o '' si el modelo no está en la tabla."""
    r = reventa(texto, uds, estado, categoria)
    if not r:
        return ""
    lo, hi, e = r
    rango = eur(lo) if lo == hi else f"{eur(lo)}–{eur(hi)}"
    margen = lo - coste_total
    signo = "🟢" if margen > 0.25 * max(coste_total, 1) else "🟡" if margen > 0 else "🔴"
    return (f"💰 Reventa estimada {rango} ({e['modelo']}{', ' + str(uds) + ' uds' if uds > 1 else ''}) → "
            f"{signo} margen mín. aprox. <b>{eur(margen)}</b> pagando la puja de salida. "
            f"Para ganar ≥25 %, no pujes más de <b>{eur(puja_maxima(lo, factor))}</b>")
