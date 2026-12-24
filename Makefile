# Car Counter — atajos de ejecucion y pruebas.
# Uso: `make help`. Variables sobreescribibles: make run VIDEO=assets/otro.mp4 FRAMES=3000

PYTHON  ?= env/bin/python
VIDEO   ?=
DEMO_VIDEO ?= assets/glorieta_test1min.mp4
VIDEO_ARG = $(if $(strip $(VIDEO)),--video "$(VIDEO)")
CONFIG  ?= config/config.json
MODEL   ?= models/yolo/yolov8l-visdrone.pt
FRAMES  ?= 1500
OUTDIR  ?= output
TRUTH   ?= data/validation/route_truth.json
RESULTS ?= $(OUTDIR)/results.json
TRACKS  ?= $(OUTDIR)/tracks.csv
ARGS    ?=

# Estudio: make sweep FLIGHT=<cliente>/<proyecto>/<vuelo>
FLIGHT  ?=
REVIEW  ?=
ACCESS  ?=
CACHE   ?=
NAME    ?=
RUN     ?=
START   ?=
PASS    ?= 1
need = $(foreach v,$(1),$(if $(strip $($(v))),,$(error falta $(v)=...; ejemplo en docs/GUIDES/PROJECTS.md)))

.DEFAULT_GOAL := help

.PHONY: flights check-take sweep mark analyze package count compare viewer queues simulate benchmark-follower test-fast check-pages check \
        help install setup run run-full run-aerial replay-aerial segment-video review-tracks test benchmark \
        validate-routes val-extract val-prelabel val-evaluate clean

help: ## Muestra esta ayuda
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

# --- Estudio de un vuelo, en orden ---
flights: ## Lista clientes, proyectos y vuelos
	$(PYTHON) scripts/project.py list

check-take: ## 0. Revisa una toma antes de procesarla: camara, inclinacion y tamano de los autos (FLIGHT)
	$(call need,FLIGHT)$(PYTHON) scripts/check_take.py --project "$(FLIGHT)" $(ARGS)

sweep: ## 1. Detecta los vehiculos de todo el video una sola vez (FLIGHT); se puede pausar y continuar
	$(call need,FLIGHT)$(PYTHON) scripts/sweep_video.py --project "$(FLIGHT)" $(if $(START),--start-frame $(START)) $(if $(NAME),--name "$(NAME)") $(ARGS)

mark: ## 2. Marca entradas y salidas en el navegador (FLIGHT)
	$(call need,FLIGHT)$(PYTHON) scripts/mark_streets.py --project "$(FLIGHT)" $(ARGS)

analyze: ## 3. Recorridos y matriz origen-destino desde el barrido (FLIGHT, CACHE si hay varios)
	$(call need,FLIGHT)$(PYTHON) scripts/analyze_flight.py --project "$(FLIGHT)" $(if $(CACHE),--cache "$(CACHE)") $(if $(NAME),--label "$(NAME)") $(ARGS)

package: ## 4. Prepara el conteo humano de una entrada (FLIGHT ACCESS CACHE NAME)
	$(call need,FLIGHT ACCESS CACHE NAME)$(PYTHON) scripts/build_validation_package.py --project "$(FLIGHT)" --access "$(ACCESS)" --cache "$(CACHE)" --name "$(NAME)" $(ARGS)

count: ## 5. Cuenta autos en el navegador (FLIGHT REVIEW, PASS=1)
	$(call need,FLIGHT REVIEW)$(PYTHON) scripts/count_cars.py --project "$(FLIGHT)" --review "$(REVIEW)" --pass $(PASS) $(ARGS)

compare: ## 6. Compara tu conteo con el del sistema (FLIGHT REVIEW, PASS=1)
	$(call need,FLIGHT REVIEW)$(PYTHON) scripts/compare_counts.py --project "$(FLIGHT)" --review "$(REVIEW)" --pass $(PASS) $(ARGS)

viewer: ## 7. Muestra los resultados sobre el mapa: ubicacion, calles y recorridos
	$(PYTHON) scripts/viewer.py $(ARGS)

queues: ## Mide las filas de cada calle para simular semaforos (FLIGHT, START)
	$(call need,FLIGHT)$(PYTHON) scripts/measure_queues.py --project "$(FLIGHT)" $(if $(START),--start-frame $(START)) $(ARGS)

simulate: ## Comprueba el modelo de semaforos contra el video y prueba otros verdes (FLIGHT RUN)
	$(call need,FLIGHT RUN)$(PYTHON) scripts/simulate_signals.py --project "$(FLIGHT)" --run "$(RUN)" $(ARGS)

# --- Mantenimiento ---
test-fast: ## Toda la suite en paralelo
	$(PYTHON) scripts/run_tests.py $(ARGS)

check-pages: ## Abre las paginas de conteo, comparacion y visor en Chrome y busca errores
	$(PYTHON) scripts/check_pages.py $(ARGS)

check: test-fast check-pages ## Pruebas y paginas, antes de un PR

benchmark-follower: ## Mide el marcador del conteo contra el sistema (FLIGHT, REVIEW de calibracion)
	$(call need,FLIGHT REVIEW)$(PYTHON) scripts/benchmark_follower.py --project "$(FLIGHT)" --review "$(REVIEW)" $(ARGS)

install: ## Instala dependencias en el entorno env/
	$(PYTHON) -m pip install -r requirements.txt

setup: ## Abre el configurador GUI para dibujar zonas (genera CONFIG)
	$(PYTHON) setup.py --video "$(or $(VIDEO),$(DEMO_VIDEO))" --config $(CONFIG)

run: ## Corre el pipeline en un clip corto (FRAMES frames) -> results.json + od_matrix.csv + od_by_group.csv + tracks.csv
	$(PYTHON) main.py --config $(CONFIG) $(VIDEO_ARG) --max-frames $(FRAMES) \
		--output-json $(OUTDIR)/results.json --output-od-csv $(OUTDIR)/od_matrix.csv \
		--output-od-group-csv $(OUTDIR)/od_by_group.csv --output-tracks-csv $(TRACKS) --overwrite-outputs

run-full: ## Corre el pipeline sobre el video completo
	$(PYTHON) main.py --config $(CONFIG) $(VIDEO_ARG) \
		--output-json $(OUTDIR)/results.json --output-od-csv $(OUTDIR)/od_matrix.csv \
		--output-od-group-csv $(OUTDIR)/od_by_group.csv --output-tracks-csv $(TRACKS) --overwrite-outputs

review-tracks: ## Tracks sin destino y posibles cambios de ID con recortes (REVIEW_DIR nuevo)
	@test -n "$(REVIEW_DIR)" || (echo "REVIEW_DIR requerido: directorio nuevo para el reporte"; exit 1)
	$(PYTHON) scripts/review_incomplete_tracks.py --results $(RESULTS) --tracks-csv $(TRACKS) \
		--output-dir $(REVIEW_DIR) $(ARGS)

run-aerial: ## Demo de aforo en video normal con VisDrone y recorte (300 frames)
	$(PYTHON) main.py --config docs/GUIDES/aerial_counting.example.json --no-sahi \
		--headless --max-frames 300 --output $(OUTDIR)/aerial_demo.mp4 \
		--output-json $(OUTDIR)/aerial_demo.json --output-tracks-csv $(OUTDIR)/aerial_demo_tracks.csv --overwrite-outputs

replay-aerial: ## Misma demo desde la cache aerial_low_conf.sqlite, sin inferencia
	$(PYTHON) main.py --config docs/GUIDES/aerial_counting.example.json --no-sahi \
		--headless --no-save --max-frames 300 --replay-detections $(OUTDIR)/aerial_low_conf.sqlite \
		--output-json $(OUTDIR)/aerial_replay.json --output-tracks-csv $(OUTDIR)/aerial_replay_tracks.csv --overwrite-outputs

segment-video: ## Divide VIDEO en tramos de camara estable -> segments.json + frame de referencia por tramo
	$(PYTHON) scripts/segment_video.py --video "$(or $(VIDEO),$(DEMO_VIDEO))" --output-json $(OUTDIR)/segments.json \
		--frames-dir $(OUTDIR)/segments $(ARGS)

test: ## Corre la suite de tests
	$(PYTHON) -m pytest tests/ -v

benchmark: ## Mide ms/frame por etapa del pipeline
	$(PYTHON) scripts/benchmark_pipeline.py --video "$(or $(VIDEO),$(DEMO_VIDEO))" --model $(MODEL)

# --- Validacion end-to-end del conteo de rutas (origen -> destino) ---
validate-routes: ## Compara RESULTS vs conteo humano (TRUTH) por ruta; ARGS extra
	$(PYTHON) scripts/validate_routes.py --results $(RESULTS) --truth $(TRUTH) $(ARGS)

# --- Validacion de deteccion por frame (flujo LabelMe) ---
val-extract: ## Paso 1: extrae muestras temporales y manifiesto del video
	$(PYTHON) scripts/extract_validation_frames.py --video "$(or $(VIDEO),$(DEMO_VIDEO))"

val-prelabel: ## Paso 2: pre-etiqueta frames con YOLO teacher
	$(PYTHON) scripts/pre_label_frames.py --model $(MODEL)

val-evaluate: ## Paso 4: evalua deteccion vs ground truth LabelMe
	$(PYTHON) scripts/evaluate_pipeline.py --config $(CONFIG)

clean: ## Borra salidas generadas (output/ y results)
	rm -rf $(OUTDIR)/*.mp4 $(OUTDIR)/*.json $(OUTDIR)/*.csv $(OUTDIR)/benchmarks
