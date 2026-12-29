# Capturas de Ayuda

`capturar.py` toma las imágenes y animaciones de `static/ayuda/` y anota sus medidas en `ayuda/medidas.json`.
Úsalo cuando cambie una pantalla que sale en las guías.

```bash
python3 -m venv ~/.venvs/ayuda
~/.venvs/ayuda/bin/pip install -r herramientas/ayuda/requirements.txt
~/.venvs/ayuda/bin/playwright install chromium

docker compose up -d
~/.venvs/ayuda/bin/python herramientas/ayuda/capturar.py             # todas, cerca de minuto y medio
~/.venvs/ayuda/bin/python herramientas/ayuda/capturar.py despachos   # solo una guía
```

- **No toca tu base de desarrollo.** Crea bases aparte (`elbuensabor_ayuda…`) con datos inventados
  (`seed_demo` + `datos.py`), usa los puertos 8010 a 8012 y al final borra todo eso.
- Playwright y Pillow se instalan solo en tu computador: la app no los necesita.
- Mira las imágenes antes de subirlas.
- Para una imagen nueva: agrégala en la función de su guía en `capturar.py` y úsala en `ayuda/guias.py`.
