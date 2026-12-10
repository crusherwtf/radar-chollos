"""Crea datos/precios_reventa.json a partir del borrador (agente investigador) y los veredictos (agente verificador).
Solo entra lo que el verificador marcó como verificado. Las filas de Tesla del mismo modelo (varios años) se juntan en
una, porque el patrón no distingue el año.
Uso: python3 scripts/aplicar_verificacion.py datos/veredictos.json"""
import json
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
borrador = json.load(open(os.path.join(RAIZ, "datos", "precios_reventa_borrador.json"), encoding="utf-8"))
veredictos = {v["modelo"]: v for v in json.load(open(sys.argv[1], encoding="utf-8"))}

final, por_patron = [], {}
for e in borrador:
    v = veredictos.get(e["modelo"])
    if not v or not v.get("verificado") or e.get("unidad", "€") != "€" or not e.get("fuentes"):
        continue
    e = dict(e, verificado=True, verificacion=v.get("motivo", ""))
    if e["categoria"] == "tesla" and e["patron"] in por_patron:   # juntar años
        f = por_patron[e["patron"]]
        f["usado_min"], f["usado_max"] = min(f["usado_min"], e["usado_min"]), max(f["usado_max"], e["usado_max"])
        f["modelo"] = f["modelo"].split(" (")[0] + " (varios años)"
        f["fuentes"] += e["fuentes"]
        continue
    por_patron[e["patron"]] = e
    final.append(e)
json.dump(final, open(os.path.join(RAIZ, "datos", "precios_reventa.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print(f"{len(final)} filas verificadas de {len(borrador)} del borrador")
