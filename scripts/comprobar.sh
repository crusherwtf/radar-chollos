#!/bin/sh
# Pruebas + ejecución real contra el BOE sin enviar nada a Telegram ni guardar estado.
set -e
cd "$(dirname "$0")/.."
python3 -m unittest discover -s tests -q
python3 -m radar.main --prueba
