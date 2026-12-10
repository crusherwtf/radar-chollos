"""Pruebas con páginas reales del BOE guardadas en tests/datos (10-dic-2026). Sin red.
Ejecutar: python3 -m unittest discover -s tests"""
import datetime as dt
import json
import os
import unittest
from unittest import mock

from radar import boe, filtros as F, main as M
from radar.telegram import Bot

D = os.path.join(os.path.dirname(__file__), "datos")


def leer(n):
    with open(os.path.join(D, n), encoding="utf-8", errors="replace") as f:
        return f.read()


class Listado(unittest.TestCase):
    def test_vehiculos(self):
        items = boe.parse_listado(leer("listado_vehiculos.html"), "V", "EJ")
        self.assertEqual(len(items), 70)
        self.assertTrue(all(boe.ID_SUB.fullmatch(i["id"]) for i in items))
        lotes = [i for i in items if i["id"] == "SUB-JC-2026-262873"][0]
        self.assertEqual(lotes["lotes"], 3)
        self.assertEqual(lotes["fin"], "10/12/2026")

    def test_muebles(self):
        items = boe.parse_listado(leer("listado_muebles.html"), "M", "EJ")
        self.assertEqual(len(items), 17)
        self.assertTrue(any("CARTIER" in i["texto"] for i in items))


class Ficha(unittest.TestCase):
    def test_cartier(self):
        gen = boe.tabla(leer("detalle_cartier_ver1.html"))
        b = boe.parse_bien(leer("detalle_cartier_ver3.html"))
        self.assertEqual(F.puja_minima(gen, b), 400.0)
        self.assertEqual(F.valor(gen, b), 4000.0)
        self.assertIn("Bien mueble", b["_clase"])
        ev = F.evaluar(gen, b, "M")
        self.assertEqual(ev["categoria"], "relojes")
        self.assertTrue(ev["fuerte"])            # 400 / 4.000 = 10 %
        self.assertEqual(M.fecha_fin(gen).isoformat(), "2026-12-21T18:00:00+01:00")

    def test_lotes(self):
        h = leer("detalle_lotes_ver3.html")
        self.assertEqual(boe.claves_lotes(h), ["1", "2", "3"])
        b = boe.parse_bien(h)
        self.assertEqual(F.puja_minima({}, b), 100.0)
        self.assertIsNone(F.evaluar({}, b, "V"))   # plaza de garaje: no interesa

    def test_eur(self):
        self.assertEqual(boe.eur("1.234.567,89 €"), 1234567.89)
        self.assertIsNone(boe.eur("No consta"))


class Filtros(unittest.TestCase):
    def test_categorias(self):
        casos = [
            ("MacBook Pro 14 M1 Pro", "M", "apple"),
            ("TURISMO TESLA MODEL 3 1234ABC", "V", "tesla"),
            ("TURISMO SEAT IBIZA 1234ABC", "V", None),          # coches: solo Tesla
            ("MOTOCICLETA HONDA CB 600", "V", None),
            ("Reloj Rolex Submariner acero", "M", "relojes"),
            ("LINGOTE DE ORO 100 GR", "M", "oro"),
            ("bienes muebles fruteria", "M", None),
            ("19,80% DE LAS PARTICIPAC SOC DE LA ENTIDAD", "M", None),
            ("Lote de piezas de iPhone averiado", "M", None),    # basura
            ("Taladro Hilti TE 30", "M", "herramientas"),
            # visto en el BOE real (10-dic-2026): «cierre omega» de unos pendientes no es un reloj Omega
            ("Juego de Pendientes. Cierre omega con oro de 18 kilates y zafiros.", "M", "oro"),
            ("Reloj Omega Seamaster", "M", "relojes"),
            # visto en Escrapalia (10-dic-2026): maquinaria, no oro
            ("Lote de briquetadora hidráulica, elevador de lingotes y horno fusor", "M", None),
        ]
        for texto, tipo, esperado in casos:
            c = F.categoria(texto, tipo)
            self.assertEqual(c[0] if c else None, esperado, texto)

    def test_tope_precio(self):
        caro = {"Descripción": "iPhone 15 Pro", "Puja mínima": "1.500,00 €", "_clase": ""}
        self.assertIsNone(F.evaluar({}, caro, "M"))
        tesla = {"Descripción": "TESLA MODEL Y", "Puja mínima": "18.000,00 €", "Valor Subasta": "30.000,00 €",
                 "_clase": "Vehículo (Turismo)"}
        self.assertEqual(F.evaluar({}, tesla, "V")["categoria"], "tesla")   # Tesla: sin tope
        sin = {"Descripción": "iPad Air", "Puja mínima": "Sin puja mínima", "Valor Subasta": "900,00 €", "_clase": ""}
        ev = F.evaluar({}, sin, "M")
        self.assertEqual(ev["puja"], 0.0)
        self.assertFalse(ev["fuerte"])   # sin puja mínima no es 🔥 automático

    def test_termino_wallapop(self):
        self.assertEqual(F.termino("18-26 RELOJ MARCA CARTIER MODELO PANTHER. NUM 1234", "relojes"), "cartier panther")
        self.assertEqual(F.termino("Portátil Apple MacBook Pro M1 2021 S/N C02XX", "apple"), "apple macbook pro")
        # casos reales del BOE (10-dic-2026)
        self.assertEqual(F.termino("5-26 RELOJ MARCA CARTIER CON PARTE SUPERIOR EN ORO DE 18 KT. PARTE INFERIOR EN "
                                   "ACERO. MODELO TANK SOLO XL, NÚMERO DE SERIE 726456SX.", "relojes"), "cartier tank solo")
        self.assertEqual(F.termino("Sortija de oro de 18 kilates con perla. Rf 9/13001", "oro"), "sortija oro 18k")
        self.assertEqual(F.categoria("11-26 RELOJ MARCA BVULGARI EN ORO DE 18 KT", "M")[0], "relojes")

    def test_merece_ficha(self):
        self.assertTrue(F.merece_ficha({"tipo": "M", "lotes": 1, "texto": "fruteria"}))
        self.assertFalse(F.merece_ficha({"tipo": "V", "lotes": 1, "texto": "RENAULT KANGOO"}))
        self.assertTrue(F.merece_ficha({"tipo": "V", "lotes": 1, "texto": "TESLA MODEL S"}))
        self.assertTrue(F.merece_ficha({"tipo": "V", "lotes": 4, "texto": "RENAULT"}))


class Flujo(unittest.TestCase):
    """revisar() de punta a punta con el BOE simulado: avisa una vez por lote y no repite."""

    def _boe_falso(self):
        gen = boe.tabla(leer("detalle_cartier_ver1.html"))
        b = boe.parse_bien(leer("detalle_cartier_ver3.html"))
        b["_lote"], b["_lote_n"] = None, 1
        muebles = boe.parse_listado(leer("listado_muebles.html"), "M", "EJ")
        listado = lambda tipo, est: muebles if (tipo, est) == ("M", "EJ") else []  # noqa: E731
        detalle = lambda sid, pausa: (gen, [b]) if "2207" in sid else ({}, [{"_clase": "", "_lote": None}])  # noqa: E731
        return mock.patch.multiple(boe, listado=listado, detalle=detalle)

    def test_avisa_una_vez(self):
        estado, enviados = {}, []
        with self._boe_falso():
            M.revisar(estado, enviados.append, pausa=0)
            M.revisar(estado, enviados.append, pausa=0)
        self.assertEqual(len(enviados), 1)
        self.assertIn("CHOLLO FUERTE", enviados[0])
        self.assertIn("Cartier".upper(), enviados[0].upper())
        self.assertIn("SUB-AT-2026-26R0886002207#0", estado["activos"])
        json.dumps(estado)   # el estado se puede guardar

    def test_recordatorio_y_limpieza(self):
        estado = {"vistas": {"SUB-AT-2026-1": {"fin": "2026-12-21T18:00:00+01:00", "avisados": ["0"]},
                             "SUB-AT-2026-2": {"fin": "2026-12-01T18:00:00+01:00", "avisados": []}},
                  "activos": {"SUB-AT-2026-2#0": {"texto": "x", "fin": "2026-12-01T18:00:00+01:00"}}}
        enviados = []
        ahora = dt.datetime(2026, 12, 21, 9, tzinfo=dt.timezone.utc)
        M.recordatorios(estado, enviados.append, ahora)
        M.recordatorios(estado, enviados.append, ahora)
        self.assertEqual(len(enviados), 1)
        self.assertIn("24 h", enviados[0])
        self.assertNotIn("SUB-AT-2026-2", estado["vistas"])
        self.assertEqual(estado["activos"], {})


class Telegram(unittest.TestCase):
    def test_start_manda_lo_abierto(self):
        bot = Bot("x")
        enviados = []
        updates = {"result": [{"update_id": 5, "message": {"chat": {"id": 42}, "text": "/start"}}]}

        def post(metodo, datos):
            if metodo == "getUpdates":
                return updates
            enviados.append(datos["text"])
        bot._post = post
        estado = {"activos": {"a#0": {"texto": "aviso viejo", "fin": ""}}}
        bot.procesar_mensajes(estado)
        self.assertEqual(estado["subs"], [42])
        self.assertEqual(estado["offset"], 6)
        self.assertEqual(enviados[1], "aviso viejo")


if __name__ == "__main__":
    unittest.main()


class Escrapalia(unittest.TestCase):
    """Lotes reales de Escrapalia guardados el 10-dic-2026 (tests/datos/escrapalia_lotes.json)."""
    AHORA = dt.datetime(2026, 12, 10, 20, tzinfo=dt.timezone.utc)

    def lotes(self):
        from radar import escrapalia as E  # noqa: F401
        with open(os.path.join(D, "escrapalia_lotes.json"), encoding="utf-8") as f:
            return json.load(f)["data"]

    def test_evaluar(self):
        from radar import escrapalia as E
        por_nombre = {x["name"].strip(): E.evaluar(x, self.AHORA) for x in self.lotes()}
        self.assertIsNone(por_nombre["LOTE cantidad fundas par móvil IPhone"])      # fundas: basura
        self.assertIsNone(por_nombre["Lote Cantidad de agua mineral botellas 500ml"])
        self.assertIsNone(por_nombre["Citroen C3 1.5BlueHDi S&S Feel 100 / 22 / ETIQUETA C / 2213LYB"])  # no Tesla
        ev = por_nombre["391 Teléfonos Samsung Galaxy A36 5G."]
        self.assertEqual((ev["categoria"], ev["uds"]), ("electronica", 391))
        self.assertEqual(por_nombre["Reloj color dorado marca Omega. Exp. 0144. L1"]["categoria"], "relojes")

    def test_agrupa_por_evento_y_no_repite(self):
        from radar import escrapalia as E
        estado, enviados = {}, []
        n = E.revisar(estado, enviados.append, lotes=self.lotes(), ahora=self.AHORA, pausa=0, detalle_fn=lambda x: {})
        self.assertEqual(n, 14)                       # 13 Samsung + 1 Omega
        resumen = [t for t in enviados if "lotes buenos" in t]
        self.assertEqual(len(resumen), 2)             # 2 eventos (A36 y A56): un mensaje por evento, no 13
        self.assertTrue(any("391 Teléfonos Samsung" in t for t in resumen))
        self.assertTrue(any("Omega" in t for t in enviados))
        self.assertLessEqual(len(enviados), 3)
        enviados.clear()
        self.assertEqual(E.revisar(estado, enviados.append, lotes=self.lotes(), ahora=self.AHORA, pausa=0, detalle_fn=lambda x: {}), 0)
        self.assertEqual(enviados, [])

    def test_url_lote(self):
        from radar import escrapalia as E
        x = {"categoryHash": "moviles-y-tablet-1", "hash": "telefono-2"}
        self.assertEqual(E.url_lote(x), "https://www.escrapalia.com/es/lote/moviles-y-tablet-1/telefono-2")


class Valor(unittest.TestCase):
    def test_estado(self):
        from radar import valor as V
        self.assertTrue(V.estado_texto("RELOJ ... ESTADO NUEVO A ESTRENAR").startswith("✨"))
        self.assertTrue(V.estado_texto("MAQUINARIA DE CUARZO EN ESTADO PARADO. ESTADO USADO").startswith("⚠️"))
        self.assertTrue(V.estado_texto("Portátil que no funciona").startswith("❌"))
        self.assertIsNone(V.estado_texto("Collar de perlas"))

    def test_coste(self):
        from radar import valor as V
        self.assertAlmostEqual(V.coste(100, 12.39, 21), 135.99, places=2)

    def test_detalle_escrapalia(self):
        from radar import escrapalia as E
        with open(os.path.join(D, "escrapalia_detalle_a56.json"), encoding="utf-8") as f:
            d = E.parse_detalle(json.load(f))
        self.assertTrue(d["estado"].startswith("✨"))          # «embalaje original con precintos, sin estrenar»
        self.assertEqual((d["iva"], d["transporte"]), (21.0, "No incluido"))
        with open(os.path.join(D, "escrapalia_detalle_omega.json"), encoding="utf-8") as f:
            d = E.parse_detalle(json.load(f))
        self.assertEqual((d["estado"], d["apariencia"], d["prima"]), ("♻️ Usado", "3 estrellas", 12.39))
        self.assertIn("Sin envío", E.linea_entrega({}, d))

    def test_reventa_con_tabla(self):
        from radar import valor as V
        V._cache = [{"modelo": "Galaxy A56", "patron": "galaxy a56", "usado_min": 250, "usado_max": 300,
                     "nuevo_precintado": 320, "unidad": "€", "verificado": True}]
        V._cache[0]["_rx"] = __import__("re").compile("galaxy a56", 2)
        try:
            self.assertEqual(V.reventa("Teléfono Samsung Galaxy A56 5G", 3, "✨ Nuevo")[:2], (960, 960))
            self.assertIn("margen", V.linea_reventa("Galaxy A56", 1, None, 100))
            self.assertEqual(V.linea_reventa("iPhone 15", 1, None, 100), "")
        finally:
            V._cache = None


class ReglasDeDatos(unittest.TestCase):
    """Regla del proyecto: ningún precio de reventa sin fuente y sin verificación de un segundo agente."""

    def test_tabla_reventa(self):
        import re
        ruta = os.path.join(os.path.dirname(D), "..", "datos", "precios_reventa.json")
        with open(ruta, encoding="utf-8") as f:
            filas = json.load(f)
        for e in filas:
            self.assertTrue(e.get("verificado"), e["modelo"])
            self.assertTrue(e.get("fuentes") and all(x.get("url", "").startswith("http") for x in e["fuentes"]),
                            e["modelo"])
            self.assertLessEqual(e["usado_min"], e["usado_max"], e["modelo"])
            re.compile(e["patron"])


class PujaMaxima(unittest.TestCase):
    def test_puja_maxima_con_comision_e_iva(self):
        from radar import valor as V
        # reventa mínima 125 €, sin comisión: máx 100 €; con 12,39 % + 21 % IVA: ~73,5 €
        self.assertAlmostEqual(V.puja_maxima(125), 100)
        self.assertAlmostEqual(V.puja_maxima(125, V.coste(1, 12.39, 21)), 100 / 1.1239 / 1.21, places=4)


class Megachollo(unittest.TestCase):
    def test_boe_mas_de_1000_solo_si_beneficio_altisimo(self):
        from radar import filtros as F
        gen = {}
        rolex = {"_clase": "Bien 1 - Mueble", "Descripción": "Reloj Rolex Submariner acero",
                 "Puja mínima": "1.500,00 €", "Valor Subasta": "4.000,00 €"}
        ev = F.evaluar(gen, rolex, "M")      # tabla: reventa mín. 9.500 € ≥ 2 × 1.500 y gana > 1.000 €
        self.assertTrue(ev and ev["mega"])
        caro = dict(rolex, **{"Puja mínima": "6.000,00 €"})   # 9.500 < 2 × 6.000
        self.assertIsNone(F.evaluar(gen, caro, "M"))
        joya = {"_clase": "Bien 1 - Mueble", "Descripción": "Monedas de oro Krugerrand",
                "Puja mínima": "1.200,00 €", "Valor Subasta": "20.000,00 €"}   # 6 % de la tasación, +18.800 €
        self.assertTrue(F.evaluar(gen, joya, "M")["mega"])
        flojo = dict(joya, **{"Valor Subasta": "5.000,00 €"})
        self.assertIsNone(F.evaluar(gen, flojo, "M"))
        normal = dict(rolex, **{"Puja mínima": "500,00 €"})
        self.assertFalse(F.evaluar(gen, normal, "M")["mega"])
