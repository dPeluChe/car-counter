# Proyectos de estudio

Un proyecto es un sitio medido (glorieta o calle) con todo lo que se produce sobre él. Vive en `proyectos/<id>/`, ignorado por Git: contiene videos y datos del cliente. Para guardarlo en otro disco, define `CARCOUNTER_PROJECTS_DIR`.

```
proyectos/<id>/
  proyecto.json   nombre, tipo, ubicación, catálogo y elementos por defecto
  videos/         enlaces a los videos originales (no se copian)
  perfiles/       zonas y accesos; copias versionadas, nunca se reemplazan
  cache/          enlaces a cachés de detecciones (.sqlite) para replay
  corridas/       una carpeta por ejecución: <AAAAMMDD-HHMMSS>[-etiqueta]/
  revisiones/     anotaciones, reconciliación, evaluación y reportes de review
  informes/       entregables del estudio
```

Cada corrida guarda `corrida.json` con comando, perfil, video y caché usados, y sus salidas: `results.json`, `render.mp4` si se renderiza, y las que se pidan con ruta relativa.

## Comandos

```bash
env/bin/python scripts/project.py nuevo calle-reforma --nombre "Reforma y Juárez" --tipo calle
env/bin/python scripts/project.py agregar calle-reforma video assets/reforma.mp4
env/bin/python scripts/project.py agregar calle-reforma perfil config/config.json --nombre v1
env/bin/python scripts/project.py agregar calle-reforma cache output/detecciones.sqlite --nombre completo
env/bin/python scripts/project.py usar calle-reforma perfil v1
env/bin/python scripts/project.py info calle-reforma
```

Con `main.py --project <id>`:

- sin `--config` usa el perfil activo; `--config <nombre>` elige otro perfil del proyecto;
- sin `--video` usa el video principal; `--video <nombre>` elige otro;
- `--replay-detections <archivo>` busca primero en `cache/`;
- toda salida con ruta relativa (`--output-journeys-csv recorridos.csv`) va a la corrida nueva; las absolutas se respetan;
- `--run-label` nombra la corrida.

Ejemplo, el piloto de seis accesos sobre el tramo de calibración:

```bash
env/bin/python main.py --project glorieta-piloto --run-label piloto-6-accesos \
  --config exploratorio-6-accesos --replay-detections calibracion-5396.sqlite \
  --start-frame 5396 --max-frames 4500 --headless --no-save \
  --journey-admission-frames 1799 --journey-followup-frames 2701 \
  --output-journeys-csv recorridos.csv --output-journey-events-json recorridos.json \
  --output-od-group-csv od.csv
```

## Reglas

1. Un perfil agregado no se edita: una geometría nueva es otro perfil con otro nombre.
2. Las revisiones congeladas (`output/validacion-independiente`, `output/anotacion-172c6d8`) se enlazan, no se mueven: sus manifiestos y la documentación citan esas rutas.
3. Sin `--project`, `main.py` conserva su comportamiento anterior.
