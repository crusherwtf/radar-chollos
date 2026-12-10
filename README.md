# Radar Chollos

Bot de Telegram que vigila el **Portal de Subastas del BOE** (juzgados, concursos de acreedores, Hacienda, Seguridad Social) y las liquidaciones de empresas de **Escrapalia**, en toda España, y avisa de:

- **Tesla**, a cualquier precio (de coches, solo Tesla).
- Cosas que se revenden bien con **puja mínima ≤ 1.000 €**: Apple, relojes de marca, oro, electrónica, herramientas profesionales, bicis de gama e instrumentos.

Lo que se considera «bueno» o «basura» está en `radar/filtros.py`. Se ejecuta gratis con GitHub Actions cada 3 h y guarda lo ya avisado en `estado/estado.json`.

## Puesta en marcha
1. En Telegram, habla con **@BotFather** → `/newbot` y copia el token.
2. En tu terminal: `gh secret set TELEGRAM_TOKEN -R <usuario>/radar-chollos` y pega el token.
3. Escribe `/start` a tu bot y lanza el workflow (pestaña Actions → «Run workflow»), o espera a la siguiente pasada.

## Comprobar
- `scripts/comprobar.sh` → pruebas + ejecución real contra el BOE sin enviar nada.
- Hook de commit: `git config core.hooksPath .githooks` (bloquea si fallan las pruebas).
- Mapa de funciones: `docs/mapa-funciones.json`.

Pujar siempre lo hace la persona en subastas.boe.es con su Cl@ve/certificado; el bot solo lee anuncios públicos.
