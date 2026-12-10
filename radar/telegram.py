"""Avisos por Telegram (secreto TELEGRAM_TOKEN). Avisa a todos los que hayan escrito /start al bot.
/stop deja de avisar; /estado responde con lo que vigila."""
import json
import os
import time
import urllib.error
import urllib.request

BIENVENIDA = ("✅ Conectado al <b>Radar Chollos</b>. Te aviso de subastas públicas del BOE (juzgados, concursos de "
              "acreedores, Hacienda, Seguridad Social) y de liquidaciones de empresas en Escrapalia, de toda España, con cosas que se revenden bien: Apple, relojes de "
              "marca, oro, electrónica, herramientas, bicis… con puja de salida ≤ 1.000 €, y de cualquier <b>Tesla</b>. "
              "/stop para dejar de recibir avisos, /estado para comprobar que funciono.")


class Bot:
    def __init__(self, token=None):
        self.token = token if token is not None else os.environ.get("TELEGRAM_TOKEN", "")
        self.api = f"https://api.telegram.org/bot{self.token}"

    def _post(self, metodo, datos):
        if not self.token:
            print("[telegram] sin token; no se envía", metodo)
            return None
        req = urllib.request.Request(f"{self.api}/{metodo}", data=json.dumps(datos).encode(),
                                     headers={"Content-Type": "application/json"})
        for intento in range(3):   # cortes de red puntuales (visto 10-dic-2026: «connection reset by peer»)
            try:
                return json.load(urllib.request.urlopen(req, timeout=30))
            except urllib.error.HTTPError as e:
                print("[telegram] error", metodo, e.code, e.read()[:200])
                return None
            except Exception as e:  # noqa: BLE001
                print("[telegram] error", metodo, e, f"(intento {intento + 1}/3)")
                time.sleep(3 * (intento + 1))
        return None

    def procesar_mensajes(self, estado, resumen_estado=""):
        """Lee /start, /stop y /estado pendientes y actualiza estado['subs']."""
        subs = estado.setdefault("subs", [])
        r = self._post("getUpdates", {"offset": estado.get("offset", 0), "timeout": 0})
        for u in (r or {}).get("result", []):
            estado["offset"] = u["update_id"] + 1
            msg = u.get("message") or {}
            chat, t = (msg.get("chat") or {}).get("id"), (msg.get("text") or "").strip().lower()
            if not chat:
                continue
            if t.startswith("/start"):
                nuevo = chat not in subs
                if nuevo:
                    subs.append(chat)
                self.enviar(chat, BIENVENIDA)
                if nuevo:  # lo que sigue abierto y ya se avisó antes de que se apuntara
                    for a in estado.get("activos", {}).values():
                        self.enviar(chat, a["texto"])
            elif t.startswith("/stop"):
                if chat in subs:
                    subs.remove(chat)
                self.enviar(chat, "🛑 Vale, dejo de avisarte. /start para volver.")
            elif t.startswith("/estado"):
                self.enviar(chat, "🟢 Funcionando. " + resumen_estado)
        return subs

    def poner_foto(self, ruta):
        """Pone la foto de perfil del bot (setMyProfilePhoto, multipart). True si Telegram la acepta."""
        if not self.token or not os.path.exists(ruta):
            return False
        limite = "----radarchollos"
        with open(ruta, "rb") as f:
            img = f.read()
        partes = [
            f"--{limite}\r\nContent-Disposition: form-data; name=\"photo\"\r\n\r\n"
            f'{{"type":"static","photo":"attach://foto"}}\r\n'.encode(),
            f"--{limite}\r\nContent-Disposition: form-data; name=\"foto\"; filename=\"foto.png\"\r\n"
            f"Content-Type: image/png\r\n\r\n".encode() + img + b"\r\n",
            f"--{limite}--\r\n".encode(),
        ]
        req = urllib.request.Request(f"{self.api}/setMyProfilePhoto", data=b"".join(partes),
                                     headers={"Content-Type": f"multipart/form-data; boundary={limite}"})
        try:
            r = json.load(urllib.request.urlopen(req, timeout=60))
            print("[telegram] foto de perfil:", r.get("ok"))
            return bool(r.get("ok"))
        except urllib.error.HTTPError as e:
            print("[telegram] foto de perfil: error", e.code, e.read()[:200])
        except Exception as e:  # noqa: BLE001
            print("[telegram] foto de perfil: error", e)
        return False

    def enviar(self, chat, texto):
        return self._post("sendMessage", {"chat_id": chat, "text": texto, "parse_mode": "HTML",
                                          "disable_web_page_preview": True})

    def a_todos(self, estado, texto):
        for chat in estado.get("subs", []):
            self.enviar(chat, texto)
