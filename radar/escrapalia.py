"""Escrapalia (escrapalia.com): liquidaciones de empresas y concursos. Lee la misma API pública de lotes que usa su web
(api.escrapalia.com/api/web/batch), con pausas. Autorizado por el usuario el 10-dic-2026.

Los lotes de un mismo evento que encajan se mandan en UN mensaje (p. ej. 90 lotes de móviles Samsung de una
liquidación), para no inundar el chat."""
import datetime as dt
import html as H
import json
import time
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

from . import filtros as F
from . import valor as V

API = "https://api.escrapalia.com/api/web/batch"
WEB = "https://www.escrapalia.com/es/"
MADRID = ZoneInfo("Europe/Madrid")
AGRUPAR_DESDE = 4      # con 4 o más lotes buenos en un evento, un único mensaje resumen
MAX_LINEAS = 12


def _get_json(url):
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json"})
            return json.load(urllib.request.urlopen(req, timeout=40))
        except Exception:  # noqa: BLE001
            time.sleep(3 * (i + 1))
    return None


def listado(pausa=1.0):
    """Todos los lotes abiertos (sin repetir). None si la API no responde."""
    lotes, skip, total = {}, 0, None
    while total is None or skip < total:
        q = urllib.parse.urlencode({"language": "es", "isFinished": "false", "pageSize": 100, "skip": skip})
        d = _get_json(f"{API}?{q}")
        if d is None:
            return None if not lotes else list(lotes.values())
        total = d.get("count", 0)
        for x in d.get("data", []):
            lotes[x["id"]] = x
        if not d.get("data"):
            break
        skip += 100
        time.sleep(pausa)
    return list(lotes.values())


def _limpio(h):
    import re
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", h or ""))).strip()


def parse_detalle(d):
    """Ficha de un lote (api/web/batch/detail) -> {estado, apariencia, prima, iva, transporte, recogida, descripcion}."""
    if not d:
        return {}
    preguntas = {i["item1"]: i["item2"] for g in (d.get("batchQuestionSummary") or []) for i in g.get("item2", [])}
    desc = _limpio(d.get("description")).split("Condiciones de Entrega")[0]
    desc = desc.replace("Este lote se compone de:", "").strip()
    cond = (preguntas.get("Condición") or "").strip()
    estado = V.estado_texto(desc) if V.estado_texto(desc) and V.estado_texto(desc).startswith(("✨", "❌")) else None
    if not estado and cond:
        estado = V.estado_texto(cond) or cond
    recogida = None
    for r in d.get("deliveryDates") or []:
        try:
            recogida = dt.datetime.fromisoformat(r["startDate"])
            break
        except (KeyError, ValueError, TypeError):
            pass
    return {"estado": estado, "apariencia": preguntas.get("Apariencia general"),
            "prima": float(d.get("buyersPremium") or 0), "iva": float((d.get("taxes") or {}).get("value") or 0),
            "transporte": d.get("transport") or "", "recogida": recogida, "descripcion": desc}


def detalle(x):
    q = urllib.parse.urlencode({"hash": x.get("hash", ""), "language": "es"})
    return parse_detalle(_get_json(f"{API}/detail?{q}"))


def fin(x):
    try:
        return dt.datetime.fromisoformat(x["endDate"])
    except (KeyError, ValueError, TypeError):
        return None


def url_lote(x):
    return f"{WEB}lote/{x.get('categoryHash', '')}/{x.get('hash', '')}"


def evaluar(x, ahora=None):
    """Valoración del lote o None. Precio = próxima puja admitida."""
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    f = fin(x)
    if not x.get("isAuctionActive") or (f and f < ahora) or x.get("estate"):
        return None
    tipo = "V" if "turismo" in (x.get("categoryName") or "").lower() else "M"
    cat = F.categoria(x.get("name", ""), tipo)
    if not cat:
        return None
    puja = float(x.get("nextBid") or 0)
    uds = max(int(x.get("units") or 1), 1)
    mega = False
    if cat[0] != "tesla" and puja > F.PUJA_MAX:
        # aún sin ficha: se supone comisión ~12,4 % + IVA 21 % (lo peor habitual en Escrapalia)
        mega = F.megachollo(x.get("name", ""), cat[0], puja, uds, V.coste(1, 12.39, 21))
        if not mega:
            return None
    return {"categoria": cat[0], "etiqueta": cat[1], "puja": puja, "uds": uds, "por_ud": puja / uds,
            "termino": F.termino(x.get("name", ""), cat[0]), "mega": mega}


def _eur(n):
    return f"{n:,.0f} €".replace(",", ".") if n >= 10 or n == int(n) else f"{n:.2f} €".replace(".", ",")


def _coste(ev, det):
    return V.coste(ev["puja"], det.get("prima"), det.get("iva"))


def linea_entrega(x, det):
    t = (det.get("transporte") or "").lower()
    envio = "🚚 Con envío" if t and "no incluido" not in t and "no se incluye" not in t else "🚚 Sin envío: recogida en el almacén"
    if det.get("recogida"):
        envio += f" (recogida desde el {det['recogida'].astimezone(MADRID):%d/%m})"
    return envio


def texto_lote(x, ev, det=None):
    det = det or {}
    f = fin(x)
    loc = x.get("location") or {}
    lugar = ", ".join(v for v in (loc.get("city"), loc.get("province")) if v)
    lin = (["💎 <b>MEGACHOLLO</b> (pasa de 1.000 €, pero el beneficio estimado es altísimo)"] if ev.get("mega") else []) + [
           f"{ev['etiqueta']} · <b>Escrapalia</b>",
           f"📝 {H.escape(x.get('name', '').strip())}",
           f"💶 Próxima puja <b>{_eur(ev['puja'])}</b>"
           + (f" · {ev['uds']} uds ({_eur(ev['por_ud'])}/ud)" if ev["uds"] > 1 else "")
           + f" · {x.get('bidCount', 0)} pujas"]
    if det:
        lin.append(f"🧾 Te costaría <b>{V.eur(_coste(ev, det))}</b> con comisión ({det.get('prima', 0):g} %) e IVA "
                   f"({det.get('iva', 0):g} %)")
    if det.get("estado"):
        lin.append(f"🏷️ {det['estado']}" + (f" · apariencia {det['apariencia']}" if det.get("apariencia") else ""))
    rv = V.linea_reventa(f"{x.get('name', '')} {det.get('descripcion', '')[:300]}", ev["uds"], det.get("estado"),
                         _coste(ev, det), ev["categoria"], V.coste(1, det.get("prima"), det.get("iva")))
    if rv:
        lin.append(rv)
    if lugar:
        lin.append(f"📍 {H.escape(lugar)}" + (f" · {linea_entrega(x, det)}" if det else ""))
    if f:
        try:
            ini = dt.datetime.fromisoformat(x.get("startDate") or "")
        except ValueError:
            ini = None
        abre = (f"Abre el {ini.astimezone(MADRID):%d/%m %H:%M} · "
                if ini and ini > dt.datetime.now(dt.timezone.utc) else "")
        lin.append(f"⏳ {abre}Cierra el {f.astimezone(MADRID):%d/%m/%Y a las %H:%M}")
    if ev["categoria"] == "apple":
        lin.append("⚠️ Pregunta si está libre de bloqueo de activación / MDM antes de pujar")
    busq = urllib.parse.quote(ev["termino"] or x.get("name", "")[:40])
    lin.append(f'🔗 <a href="{url_lote(x)}">Ver lote</a> · '
               f'<a href="https://es.wallapop.com/app/search?keywords={busq}">Comparar en Wallapop</a>')
    lin.append("ℹ️ La puja final suele subir: el coste y el margen son con la puja de salida.")
    return "\n".join(lin)


def texto_evento(grupo, detalles=None):
    """Un mensaje para varios lotes buenos del mismo evento."""
    detalles = detalles or {}
    grupo = sorted(grupo, key=lambda xe: (-xe[1]["uds"], xe[1]["puja"]))
    etiquetas = " ".join(dict.fromkeys(ev["etiqueta"] for _, ev in grupo))
    x0 = grupo[0][0]
    loc = x0.get("location") or {}
    fins = [f for f in (fin(x) for x, _ in grupo) if f]
    lin = [f"📦 <b>{len(grupo)} lotes buenos</b> en una liquidación de <b>Escrapalia</b> · {etiquetas}"]
    if loc.get("province"):
        lin.append(f"📍 {H.escape(', '.join(v for v in (loc.get('city'), loc.get('province')) if v))}")
    d0 = detalles.get(x0["id"]) or {}
    if d0:
        lin.append(linea_entrega(x0, d0))
    estados = [detalles[x["id"]]["estado"] for x, _ in grupo if (detalles.get(x["id"]) or {}).get("estado")]
    if estados:
        lin.append("🏷️ " + max(set(estados), key=estados.count))
    if fins:
        lin.append(f"⏳ Cierran desde el {min(fins).astimezone(MADRID):%d/%m %H:%M}")
    for x, ev in grupo[:MAX_LINEAS]:
        det = detalles.get(x["id"]) or {}
        linea = (f"• <a href=\"{url_lote(x)}\">{H.escape(x.get('name', '').strip()[:60])}</a> — "
                 f"{_eur(ev['puja'])}" + (f" ({_eur(ev['por_ud'])}/ud)" if ev["uds"] > 1 else ""))
        if det:
            c = _coste(ev, det)
            linea += f" → te cuesta {V.eur(c)}"
            r = V.reventa(f"{x.get('name', '')} {det.get('descripcion', '')[:300]}", ev["uds"], det.get("estado"), ev["categoria"])
            if r:
                linea += f", puja máx. rentable {V.eur(V.puja_maxima(r[0], V.coste(1, det.get('prima'), det.get('iva'))))}"
            if r:
                linea += f", reventa ~{V.eur(r[0])}"
        lin.append(linea)
    if len(grupo) > MAX_LINEAS:
        lin.append(f"… y {len(grupo) - MAX_LINEAS} lotes más")
    if x0.get("eventUrl"):
        lin.append(f'🔗 <a href="{x0["eventUrl"]}">Ver el evento completo</a>')
    lin.append("ℹ️ Precio = puja de salida (suele subir); «te cuesta» ya incluye comisión e IVA.")
    return "\n".join(lin)


def revisar(estado, enviar, lotes=None, ahora=None, pausa=1.0, detalle_fn=None):
    """Manda los lotes buenos nuevos (agrupados por evento). Devuelve el nº de lotes avisados."""
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    vistos = estado.setdefault("escrapalia", {})
    lotes = listado(pausa) if lotes is None else lotes
    if lotes is None:
        print("[escrapalia] API no disponible")
        return 0
    nuevos = {}
    for x in lotes:
        if x["id"] in vistos:
            continue
        ev = evaluar(x, ahora)
        f = fin(x)
        vistos[x["id"]] = f.isoformat() if f else ""
        if ev:
            nuevos.setdefault(x.get("eventId") or x["id"], []).append((x, ev))
    activos = estado.setdefault("activos", {})
    detalle_fn = detalle_fn or detalle
    for clave, grupo in nuevos.items():
        detalles = {}
        for x, ev in grupo:
            detalles[x["id"]] = detalle_fn(x) or {}
            time.sleep(pausa / 2)
        # lo que la ficha dice que no funciona, fuera
        grupo = [(x, ev) for x, ev in grupo if not (detalles[x["id"]].get("estado") or "").startswith("❌")]
        if not grupo:
            continue
        if len(grupo) >= AGRUPAR_DESDE:
            t = texto_evento(grupo, detalles)
        else:
            t = None
        for x, ev in grupo:
            if t is None:
                tl = texto_lote(x, ev, detalles[x["id"]])
                enviar(tl)
                activos[f"esc:{x['id']}"] = {"texto": tl, "fin": vistos[x["id"]]}
        if t is not None:
            enviar(t)
            fins = [vistos[x["id"]] for x, _ in grupo if vistos[x["id"]]]
            activos[f"esc-ev:{clave}"] = {"texto": t, "fin": max(fins) if fins else ""}
    # limpieza: lotes ya cerrados
    for k in list(vistos):
        try:
            if vistos[k] and dt.datetime.fromisoformat(vistos[k]) < ahora - dt.timedelta(days=2):
                del vistos[k]
        except ValueError:
            pass
    return sum(len(g) for g in nuevos.values())
