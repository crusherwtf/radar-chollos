"""Lectura del Portal de Subastas del BOE (subastas.boe.es): vehículos y «otros bienes muebles» de toda España.

Mismo método que radar-vivienda/radar/subastas.py: buscador avanzado + ficha de cada subasta, con pausas entre
peticiones y solo las fichas de subastas nuevas (las ya vistas se guardan en el estado)."""
import html as H
import re
import time
import urllib.parse
import urllib.request

BASE = "https://subastas.boe.es/"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
TIPOS = {"V": "vehículo", "M": "bien mueble"}
ESTADOS = {"EJ": "abierta", "PU": "abre pronto"}
ORIGEN = {"J": "judicial", "N": "notarial", "A": "Hacienda (AEAT)", "R": "recaudación local", "S": "Seguridad Social",
          "G": "administrativa"}
ID_SUB = re.compile(r"SUB-[A-Z]{2}-\d{4}-\w+")
PAUSA = 1.0


def _get(url):
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "es-ES"})
            return urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            time.sleep(3 * (i + 1))
    return None


def txt(s):
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def tabla(h):
    return {txt(th): txt(td) for th, td in re.findall(r"<th[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>", h or "", re.S)}


def eur(s):
    """'1.234,56 €' -> 1234.56; None si no hay importe."""
    m = re.search(r"([\d.]+),(\d{2})\s*€", s or "")
    return float(m.group(1).replace(".", "") + "." + m.group(2)) if m else None


def parse_listado(h, tipo, estado):
    """Resultados del buscador -> lista de dicts {id, tipo, estado, texto, lotes, fin}."""
    out = []
    for li in re.findall(r'<li class="resultado-busqueda">(.*?)</li>', h or "", re.S):
        m = ID_SUB.search(li)
        if not m:
            continue
        t = txt(li)
        lotes = re.search(r"\((\d+) lotes\)", t)
        fin = re.search(r"Conclusión prevista: (\d{2}/\d{2}/\d{4})", t)
        out.append({"id": m.group(0), "tipo": tipo, "estado": estado, "texto": t,
                    "lotes": int(lotes.group(1)) if lotes else 1, "fin": fin.group(1) if fin else ""})
    return out


def listado(tipo, estado):
    q = urllib.parse.urlencode({"campo[2]": "SUBASTA.ESTADO.CODIGO", "dato[2]": estado,
                                "campo[3]": "BIEN.TIPO", "dato[3]": tipo,
                                "page_hits": "1000", "accion": "Buscar"})
    h = _get(BASE + "subastas_ava.php?" + q)
    return None if h is None else parse_listado(h, tipo, estado)


def parse_bien(h):
    """Ficha de un bien/lote (pestaña ver=3) -> dict con los campos y '_clase' (p. ej. 'Vehículo (Turismo)')."""
    d = tabla(h)
    m = re.search(r"Bien \d+ - ([^<]+)", h or "")
    d["_clase"] = txt(m.group(1)) if m else ""
    return d


def claves_lotes(h):
    return list(dict.fromkeys(re.findall(r"idLote=(\d+)", h or "")))


def detalle(id_sub, pausa=PAUSA):
    """(datos generales, [bienes]); cada bien lleva '_lote' (clave o None) y '_lote_n'."""
    gen = tabla(_get(f"{BASE}detalleSubasta.php?idSub={id_sub}&ver=1"))
    time.sleep(pausa)
    h3 = _get(f"{BASE}detalleSubasta.php?idSub={id_sub}&ver=3") or ""
    claves = claves_lotes(h3)
    bienes = []
    for n, k in enumerate(claves or [None], 1):
        if k is None:
            h = h3
        else:
            time.sleep(pausa / 2)
            h = _get(f"{BASE}detalleSubasta.php?idSub={id_sub}&ver=3&idLote={k}") or ""
        b = parse_bien(h)
        b["_lote"], b["_lote_n"] = k, n
        bienes.append(b)
    return gen, bienes


def url_subasta(id_sub, lote=None):
    return f"{BASE}detalleSubasta.php?idSub={id_sub}" + (f"&ver=3&idLote={lote}" if lote else "")


def origen(id_sub):
    return ORIGEN.get(id_sub.split("-")[1][0], "")
