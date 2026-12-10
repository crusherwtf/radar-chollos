"""Radar Chollos: subastas del BOE con cosas que se revenden bien, avisadas por Telegram.

Uso:
  python3 -m radar.main            # ejecución normal (la que hace GitHub Actions)
  python3 -m radar.main --prueba   # no envía nada a Telegram ni guarda estado; imprime los avisos
"""
import datetime as dt
import html as H
import json
import os
import sys
import time
import urllib.parse

from . import boe
from . import escrapalia
from . import filtros as F
from . import valor as V
from .telegram import Bot

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ESTADO = os.path.join(RAIZ, "estado", "estado.json")


def cargar():
    try:
        with open(ESTADO, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def guardar(e):
    os.makedirs(os.path.dirname(ESTADO), exist_ok=True)
    with open(ESTADO, "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False, indent=1, sort_keys=True)


def euros(n):
    return "no consta" if n is None else f"{n:,.0f} €".replace(",", ".")


def fecha_fin(gen):
    """Fecha ISO de conclusión de la ficha, o None."""
    s = gen.get("Fecha de conclusión") or ""
    i = s.find("ISO: ")
    if i < 0:
        return None
    try:
        return dt.datetime.fromisoformat(s[i + 5:].rstrip(")").strip())
    except ValueError:
        return None


def texto_aviso(id_sub, gen, b, ev, item):
    desc = b.get("Descripción", "")
    corto = H.escape(desc[:350] + ("…" if len(desc) > 350 else ""))
    fin = fecha_fin(gen)
    lugar = ", ".join(x for x in (b.get("Localidad", "").title(), b.get("Provincia", "")) if x)
    lote = f" · lote {b['_lote_n']}" if b.get("_lote") else ""
    lin = [
        ("💎 <b>MEGACHOLLO</b> (pasa de 1.000 €, pero el beneficio estimado es altísimo)\n" if ev.get("mega") else "")
        + ("🔥 <b>CHOLLO FUERTE</b>\n" if ev["fuerte"] else "") + f"{ev['etiqueta']} · subasta {boe.origen(id_sub)}{lote}",
        f"📝 {corto}",
        (f"💶 <b>Sin puja mínima</b> · valor de subasta {euros(ev['valor'])} (el juzgado puede no aprobar pujas "
         f"muy bajas)" if ev["puja"] == 0 else
         f"💶 Puja mínima <b>{euros(ev['puja'])}</b> · valor de subasta {euros(ev['valor'])}"
         + (f" ({ev['ratio']:.0%})" if ev["ratio"] is not None else "")),
        f"🔐 Depósito para pujar: {euros(boe.eur(b.get('Importe del depósito') or gen.get('Importe del depósito')))}",
    ]
    est = V.estado_texto(desc)
    if est:
        lin.append(f"🏷️ {est}")
    rv = V.linea_reventa(desc, 1, est, ev["puja"] or 0, ev["categoria"]) if ev["puja"] is not None else ""
    if rv:
        lin.append(rv)
    if lugar:
        lin.append(f"📍 {H.escape(lugar)} · 🚚 Sin envío: se recoge donde esté depositado")
    if fin:
        lin.append(f"⏳ {'Abre pronto · ' if item['estado'] == 'PU' else ''}Cierra el {fin:%d/%m/%Y a las %H:%M}")
    if ev["categoria"] == "apple":
        lin.append("⚠️ Pregunta si está libre de bloqueo de activación / MDM antes de pujar")
    busq = urllib.parse.quote(ev.get("termino") or " ".join(desc.split()[:4]))
    lin.append(f'🔗 <a href="{boe.url_subasta(id_sub, b.get("_lote"))}">Ver en el BOE</a> · '
               f'<a href="https://es.wallapop.com/app/search?keywords={busq}">Comparar en Wallapop</a>')
    lin.append("ℹ️ Puja con tu Cl@ve en subastas.boe.es. Sin comisión de plataforma (puede haber ITP/IVA); "
               "la puja actual solo se ve dentro.")
    return "\n".join(lin)


def revisar(estado, enviar, pausa=boe.PAUSA):
    """Recorre el BOE y llama a enviar(texto) por cada chollo nuevo. Devuelve el nº de avisos."""
    vistas = estado.setdefault("vistas", {})
    avisos = 0
    for tipo in ("V", "M"):
        for est in ("EJ", "PU"):
            items = boe.listado(tipo, est)
            time.sleep(pausa)
            if items is None:
                print(f"[boe] listado {tipo}/{est} no disponible")
                continue
            for item in items:
                sid = item["id"]
                v = vistas.get(sid)
                # ya mirada y sin cambios de estado (de 'abre pronto' a 'abierta' se vuelve a mirar)
                if v and v.get("estado") == est:
                    continue
                if not F.merece_ficha(item):
                    vistas[sid] = {"estado": est, "fin": item["fin"], "avisados": []}
                    continue
                gen, bienes = boe.detalle(sid, pausa)
                time.sleep(pausa)
                avisados = (v or {}).get("avisados", [])
                fin = fecha_fin(gen)
                for b in bienes:
                    ev = F.evaluar(gen, b, tipo)
                    clave = str(b.get("_lote") or 0)
                    if ev and clave not in avisados:
                        t = texto_aviso(sid, gen, b, ev, item)
                        enviar(t)
                        # se guarda para mandárselo a quien se apunte más tarde con /start
                        estado.setdefault("activos", {})[f"{sid}#{clave}"] = {
                            "texto": t, "fin": fin.isoformat() if fin else ""}
                        avisados.append(clave)
                        avisos += 1
                vistas[sid] = {"estado": est, "fin": fin.isoformat() if fin else item["fin"], "avisados": avisados}
    return avisos


def recordatorios(estado, enviar, ahora=None):
    """Aviso «cierra en menos de 24 h» para las subastas avisadas. Borra del estado las ya cerradas."""
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    activos = estado.get("activos", {})
    for k in list(activos):
        try:
            if dt.datetime.fromisoformat(activos[k]["fin"]) < ahora:
                del activos[k]
        except (ValueError, KeyError, TypeError):
            pass
    vistas = estado.get("vistas", {})
    for sid in list(vistas):
        v = vistas[sid]
        try:
            fin = dt.datetime.fromisoformat(v["fin"])
        except (ValueError, KeyError, TypeError):
            try:
                fin = dt.datetime.strptime(v.get("fin", ""), "%d/%m/%Y").replace(tzinfo=dt.timezone.utc)
            except ValueError:
                continue
        if fin < ahora - dt.timedelta(days=2):
            del vistas[sid]
        elif v.get("avisados") and not v.get("recordado") and ahora < fin <= ahora + dt.timedelta(hours=24):
            enviar(f"⏰ <b>Cierra en menos de 24 h</b> ({fin:%d/%m %H:%M}): "
                   f'<a href="{boe.url_subasta(sid)}">{sid}</a>')
            v["recordado"] = True


def main():
    prueba = "--prueba" in sys.argv
    estado = {} if prueba else cargar()
    bot = Bot("" if prueba else None)
    if not prueba:
        yo = (bot._post("getMe", {}) or {}).get("result") or {}
        print(f"[telegram] bot: @{yo.get('username', '¿token no válido?')}")
        foto = os.path.join(RAIZ, "assets", "avatar.png")
        if yo and estado.get("foto") != os.path.getsize(foto) and bot.poner_foto(foto):
            estado["foto"] = os.path.getsize(foto)   # solo se vuelve a subir si cambia la imagen
        bot.procesar_mensajes(estado, f"Subastas vigiladas ahora: {len(estado.get('vistas', {}))}.")

    def enviar(t):
        if prueba:
            print("\n" + t)
        else:
            bot.a_todos(estado, t)

    n = revisar(estado, enviar)
    ne = escrapalia.revisar(estado, enviar)
    recordatorios(estado, enviar)
    print(f"[radar] avisos nuevos BOE: {n} · lotes Escrapalia: {ne} · suscriptores: {len(estado.get('subs', []))}")
    if not prueba:
        guardar(estado)


if __name__ == "__main__":
    main()
