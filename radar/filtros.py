"""Qué es «bueno» y qué es basura. Editar aquí para cambiar lo que avisa el bot.

Regla del usuario (10-dic-2026): cosas que se revendan bien en Wallapop con puja de salida ≤ 1.000 €;
de coches, SOLO Tesla (sin límite de precio)."""
import re

PUJA_MAX = 1000          # € de puja mínima para todo lo que no sea Tesla
# Excepción «megachollo»: por encima de PUJA_MAX solo entra si el beneficio estimado es altísimo
MEGA_MULT = 2.0          # la reventa mínima (tabla verificada) es al menos el doble de lo que pagas
MEGA_MARGEN = 1000       # y ganas al menos 1.000 €
MEGA_RATIO_BOE = 0.10    # o, sin modelo en la tabla: el BOE sale al 10 % o menos de su tasación…
MEGA_DIF_BOE = 5000      # …y la diferencia con la tasación es de 5.000 € o más
CHOLLO_FUERTE = 0.25     # puja mínima ≤ 25 % del valor de subasta → 🔥

# (clave, etiqueta, regex). El orden importa: gana la primera que encaje.
CATEGORIAS = [
    ("tesla", "🚗 Tesla", r"\btesla\b"),
    ("apple", "🍏 Apple", r"\bmac ?book|\bimac\b|\bmac ?(mini|studio|pro)\b|\biphone|\bipad\b|apple ?watch|airpods|"
                         r"\bapple\b"),
    # «cierre omega» es un tipo de cierre de pendientes, no la marca
    ("relojes", "⌚ Reloj de marca", r"\brolex\b|(?<!cierre )\bomega\b|\bcartier\b|tag ?heuer|breitling|\biwc\b|\btudor\b|patek|"
                                    r"audemars|b(?:v|u|vu)lgari|chopard|baume|panerai|\blongines\b|hublot|jaeger|zenith|\btissot\b"),
    ("oro", "🥇 Oro", r"lingotes? de oro|monedas? de oro|\boro (de )?(18|24) ?k|\boro de ley\b|krugerrand|\bonzas? de oro"),
    ("electronica", "🎮 Electrónica", r"playstation|\bps5\b|nintendo switch|xbox series|steam deck|meta quest|"
                                      r"\bdji\b|\bdrones?\b|gopro|sony a7|alpha ?7|canon eos|nikon z|fujifilm x|\bleica\b|"
                                      r"\bdyson\b|galaxy s2\d|galaxy z|galaxy a[3-5][5-9]\b|thermomix|bang ?& ?olufsen|sonos"),
    ("herramientas", "🛠️ Herramienta profesional", r"\bhilti\b|festool|\bmakita\b|dewalt|milwaukee|bosch professional"),
    ("bicis", "🚲 Bici de gama", r"brompton|specialized|\btrek\b|cannondale|\bcube\b|\borbea\b|\bpinarello\b|"
                                r"bicicletas? el[eé]ctricas?|\be-?bike"),
    ("instrumentos", "🎸 Instrumento", r"\bfender\b|\bgibson\b|steinway|\broland\b|\bpiano\b"),
]
_CAT = [(k, e, re.compile(r, re.I)) for k, e, r in CATEGORIAS]

# Basura: aunque encaje una palabra, no interesa
BASURA = re.compile(r"participaci|\bacciones\b|derechos? de cr[eé]dito|\bcr[eé]ditos?\b|fondo de comercio|"
                    r"marcas? comercial|nombre comercial|\bcuota\b|chatarra|desguace|averiad|siniestrad|"
                    r"\bpiezas?\b|despiece|sin documentaci|para recambios|\bfundas?\b|carcasas?|protector(es)? de pantalla", re.I)


def categoria(texto, tipo):
    """Clave y etiqueta de la categoría del bien, o None si no interesa. tipo: 'V' (vehículo) o 'M' (mueble)."""
    texto = texto or ""
    if BASURA.search(texto):
        return None
    for k, etiqueta, rx in _CAT:
        if rx.search(texto):
            if tipo == "V" and k != "tesla":
                return None          # de vehículos solo Tesla
            return k, etiqueta
    return None


def merece_ficha(item):
    """¿Vale la pena descargar la ficha de esta subasta del listado? (para no pedir de más al BOE)"""
    if item["tipo"] == "M":
        return True                                  # son pocas: se miran todas
    return item["lotes"] > 1 or categoria(item["texto"], "V") is not None


def puja_minima(gen, b):
    """Euros de la puja mínima: 0 si no hay, None si el portal no lo dice."""
    s = b.get("Puja mínima") or gen.get("Puja mínima") or ""
    if re.search(r"sin puja m[ií]nima", s, re.I):
        return 0.0
    from .boe import eur
    return eur(s)


def valor(gen, b):
    from .boe import eur
    return eur(b.get("Valor Subasta") or b.get("Valor subasta") or gen.get("Valor subasta"))


def evaluar(gen, b, tipo):
    """Devuelve un dict con la valoración si el bien interesa, o None."""
    desc = f"{b.get('_clase', '')} {b.get('Descripción', '')}"
    cat = categoria(desc, tipo)
    if not cat:
        return None
    puja, val = puja_minima(gen, b), valor(gen, b)
    ratio = (puja / val) if (puja and val) else None
    mega = False
    if cat[0] != "tesla" and puja is not None and puja > PUJA_MAX:
        mega = megachollo(desc, cat[0], puja, val=val)
        if not mega:
            return None
    # sin puja mínima no es 🔥 automático: en subastas judiciales el juzgado puede no aprobar una puja muy baja
    return {"categoria": cat[0], "etiqueta": cat[1], "puja": puja, "valor": val, "ratio": ratio,
            "fuerte": ratio is not None and ratio <= CHOLLO_FUERTE, "termino": termino(desc, cat[0]), "mega": mega}


def megachollo(texto, categoria, puja, uds=1, factor=1.0, val=None):
    """¿Merece la pena avisar aunque pase de PUJA_MAX? Solo si el beneficio estimado es altísimo."""
    from . import valor as V
    coste = puja * factor
    r = V.reventa(texto, uds, None, categoria)
    if r:
        return r[0] >= MEGA_MULT * coste and r[0] - coste >= MEGA_MARGEN
    return bool(val) and puja <= MEGA_RATIO_BOE * val and val - puja >= MEGA_DIF_BOE


_VACIAS = {"de", "del", "la", "el", "con", "en", "y", "modelo", "marca", "ref", "rf", "color", "tipo", "un", "una",
           "número", "numero", "n", "parte", "superior", "inferior", "acero", "oro", "estado", "usado", "nuevo"}


def termino(desc, clave):
    """Búsqueda corta para Wallapop: la palabra que encajó y 2 más con sentido (el modelo si lo dice; sin códigos)."""
    rx = dict((k, r) for k, _, r in _CAT)[clave]
    m = rx.search(desc)
    if not m:
        return ""
    if clave == "oro":   # «sortija oro 18k», «cadena oro 18k»…: lo que se busca es la pieza, no la frase
        pieza = re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]{3,}", desc)
        return f"{pieza.group(0).lower() if pieza else ''} oro 18k".strip()
    palabras = [m.group(0)]
    modelo = re.search(r"\bmodelo\s+([^.,;:(]+)", desc[m.end():], re.I)
    resto = modelo.group(1) if modelo else re.split(r"[.,;:(]", desc[m.end():], maxsplit=1)[0]
    for p in re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9]+", resto):
        if len(palabras) >= 3:
            break
        if p.lower() in _VACIAS or (any(c.isdigit() for c in p) and not re.fullmatch(r"[A-Za-z]+\d{1,2}", p)):
            continue
        palabras.append(p)
    return " ".join(palabras).lower()
