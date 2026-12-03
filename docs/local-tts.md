# Voice Engine de Artemis

Artemis usa Daniela (`es_AR-daniela-high`), una voz femenina de español argentino.
La API conserva una sola sesión ONNX de Piper en CPU y carga cada modelo local
cuando se utiliza por primera vez. La biblioteca oficial integra eSpeak NG para
la fonemización, así que el puente Rust conserva su papel de orquestador
conversacional y la API usa Piper 1.8.0 sin un servicio de voz independiente.
La inferencia, la preparación del texto y la codificación se ejecutan localmente.

## Uso

- En **Conversación** puedes escribir «Respóndeme con tu voz» o «Léeme la respuesta
  anterior». La respuesta de voz aparece en el reproductor con descarga y
  transcripción desplegable. Si pides voz y texto, aparecen ambos.
- En **Olympus → Voice Engine** puedes configurar la voz, velocidad, ruido, pausas,
  volumen, tono, reproducción automática y canales. **Guardar y probar voz**
  guarda las opciones actuales y sintetiza el texto de prueba. Las opciones
  se conservan en `$ARTEMIS_MEMORY_DIR/voice-engine.json` y se aplican al
  siguiente trabajo. El valor predeterminado es `on_request`.
- En **WhatsApp** la integración actual vuelve al chat de origen con audio
  OGG/Opus mono mediante su sesión existente. La API de agentes 3P permite
  mensajes de audio, pero la integración pública de referencia no ofrece la
  burbuja de nota de voz PTT. Artemis usa `type: audio`. La aceptación y
  reproducción en una cuenta real de Artemis están pendientes de verificación.
  Cuando el envío queda incierto se conserva el texto y se evita repostear audio.

La modalidad se determina en el turno conversacional, junto con la respuesta que
usa la PERSONA y el historial. El texto original se conserva en PostgreSQL.
El formato de respuesta y el estado de entrega se guardan por separado. El
audio de web se entrega como WAV para compatibilidad del reproductor y permanece
en memoria. La ruta de conversación web requiere el puente configurado y mantiene
un historial por cuenta y conversación. Las habilidades de un chat de terceros
no se transfieren a la conversación web.

## Instalación local y licencias

La imagen de la API instala FFmpeg y descarga los dos archivos de Daniela de
una revisión fija. `backend/install_daniela.py` valida SHA-256 del ONNX y del JSON
y falla si el contenido no coincide. Después de la instalación, Piper y FFmpeg
pueden trabajar offline. El proveedor conversacional conserva su conectividad
habitual.

```sh
cd backend
uv sync --locked --extra dev
python install_daniela.py /tmp/artemis-piper
ARTEMIS_TTS_MODEL_DIR=/tmp/artemis-piper uv run uvicorn app.api.main:app
```

El directorio `ARTEMIS_TTS_MODEL_DIR` permite instalar modelos locales
adicionales. Cada archivo `nombre.onnx` necesita su `nombre.onnx.json`. También
se puede definir `ARTEMIS_TTS_MODEL` con la ruta de un modelo inicial. La
configuración guardada tiene prioridad sobre ese valor inicial.

- Piper y su licencia GPL-3.0. [Open Home Foundation](https://github.com/OHF-Voice/piper1-gpl)
- Modelo Daniela, español argentino, 22.050 Hz. El repositorio de voces indica
  MIT y la ficha de Daniela identifica el corpus de entrenamiento como
  CC BY-SA 4.0. [Ficha de Daniela](https://huggingface.co/rhasspy/piper-voices/blob/670c4b326e8dfbdbbe6c14a9c5f56d4bb93dcd05/es/es_AR/daniela/high/MODEL_CARD)
- Contrato público de audio para la plataforma de agentes 3P consultado.
  [Implementación del adaptador](https://github.com/ahtishamdilawar/hermes-whatsapp-agent-platform/blob/main/media.py)

## Rendimiento y comprobaciones

Una síntesis simultánea por proceso. Una segunda solicitud recibe HTTP 429
mientras la primera ocupa el motor. El tiempo configurable limita cuánto
espera el solicitante. Si ONNX tarda más, conserva el turno de ejecución
hasta salir de la llamada nativa. El texto largo se fragmenta, y FFmpeg
tiene su propio timeout. Los logs y el endpoint de estado muestran tiempo
de síntesis, duración, RTF y pico de RSS del proceso.

Medición local en CPU con «Hola, soy Artemis. Te respondo con mi voz.» y salida
OGG/Opus. En frío, 2,36 s para 2,45 s de audio (RTF 0,96), con RSS pico de
231 MiB. En caliente, 1,09 s para 2,44 s de audio (RTF 0,44), con RSS pico de
234 MiB. La medición de síntesis excluye FFmpeg y el envío por red. El RSS
corresponde al proceso de prueba, sin los demás modelos de la API.

Para ejecutar la prueba de voz real, define `ARTEMIS_TEST_DANIELA` con la ruta
al ONNX y usa `uv run pytest tests/test_speech.py`. Con una base de datos
dedicada en `ARTEMIS_BRIDGE_TEST_DSN` se comprueban también el historial, el
reproductor desde la API y el aislamiento entre cuentas. La prueba de
WhatsApp verifica el contrato HTTP y la reanudación del outbox con un
transporte local. La reproducción web se prueba con eventos del navegador en
Vitest.
