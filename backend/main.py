"""
Backend del gabinete de cosmetología
=====================================
FastAPI + Google Gemini (SDK `google-genai`, modelo gemini-3.5-flash-lite)

Endpoints
---------
GET    /api/tratamientos       -> devuelve la base de conocimientos (tratamientos.json)
POST   /api/chat               -> asistente virtual que asesora y deriva a WhatsApp
GET    /api/salud              -> health check rápido
POST   /api/admin/login        -> valida la clave ADMIN_PASSWORD y devuelve un token
POST   /api/tratamientos       -> crea un tratamiento (Bearer token)
PUT    /api/tratamientos/{id}  -> edita un tratamiento (Bearer token)
DELETE /api/tratamientos/{id}  -> elimina un tratamiento (Bearer token)

Los tres endpoints de escritura guardan directo en tratamientos.json, así que
la web y el system instruction de la IA se actualizan en el siguiente request.

Además, la app sirve los archivos de `frontend/` en la raíz `/` (StaticFiles):
en producción frontend y backend corren bajo el mismo dominio, sin CORS ni URLs
de localhost. Rutas: `/` (index), `/admin.html`, `/app.js`, `/styles.css`, ...

Ejecutar en desarrollo:
    uvicorn main:app --reload --port 8000   (o directamente `python main.py`)
Después abrí http://127.0.0.1:8000/ — no hace falta otro servidor para el frontend.

Producción (Render / Railway) usa como comando de inicio:
    uvicorn main:app --host 0.0.0.0 --port $PORT
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import re
import threading
import unicodedata
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("gabinete")

GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or "").strip()
# Solo dígitos: wa.me no acepta '+', espacios ni guiones.
WHATSAPP_NUMBER = re.sub(r"\D", "", os.getenv("WHATSAPP_NUMBER") or "")
MODELO = "gemini-3.5-flash-lite"
# Los tratamientos se guardan junto al backend. En producción puede apuntarse
# a un disco persistente (Render Disks / Railway Volume) con TRATAMIENTOS_PATH
# para que las ediciones del panel sobrevivan a los deploys.
RUTA_TRATAMIENTOS = Path(os.getenv("TRATAMIENTOS_PATH") or (BASE_DIR / "tratamientos.json")).resolve()
RUTA_TRATAMIENTOS.parent.mkdir(parents=True, exist_ok=True)
# Frontend servido por este mismo proceso en la raíz `/` (un solo dominio).
FRONTEND_DIR = BASE_DIR.parent / "frontend"
# Clave del panel de administración (frontend/admin.html). Si está vacía,
# los endpoints de escritura responden 503 en lugar de dejar la API abierta.
ADMIN_PASSWORD = (os.getenv("ADMIN_PASSWORD") or "").strip()

# Avisos de configuración: aparecen en los logs del arranque sea cual sea la
# forma de levantar el server (uvicorn, python main.py o Render).
if not GEMINI_API_KEY:
    logger.warning("GEMINI_API_KEY no está configurada: /api/chat responderá 503.")
if not WHATSAPP_NUMBER:
    logger.warning("WHATSAPP_NUMBER no está configurada: no se generarán enlaces wa.me.")
if not ADMIN_PASSWORD:
    logger.warning("ADMIN_PASSWORD no está configurada: la escritura del panel responderá 503.")

ORIGENES_DEFAULT = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
_origenes_env = [o.strip() for o in os.getenv("FRONTEND_ORIGINS", "").split(",") if o.strip()]
ORIGENES_PERMITIDOS = _origenes_env or ORIGENES_DEFAULT

# ---------------------------------------------------------------------------
# Base de conocimientos
# ---------------------------------------------------------------------------


def cargar_tratamientos() -> list[dict]:
    """Lee tratamientos.json en cada request (archivo chico, sin caché)."""
    try:
        with RUTA_TRATAMIENTOS.open(encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except FileNotFoundError:
        logger.error("No se encontró %s", RUTA_TRATAMIENTOS)
        raise HTTPException(status_code=500, detail="Base de conocimientos no disponible.")
    except json.JSONDecodeError as exc:
        logger.error("tratamientos.json inválido: %s", exc)
        raise HTTPException(status_code=500, detail="Base de conocimientos corrupta.")

    if not isinstance(datos, list):
        raise HTTPException(status_code=500, detail="Formato de tratamientos.json inválido.")
    return datos


# ---------------------------------------------------------------------------
# Enlaces de WhatsApp (armados en Python para garantizar el URL encoding)
# ---------------------------------------------------------------------------

TEXTO_WHATSAPP = "Hola! Vengo de la web y me gustaría coordinar un turno para "


def armar_link_whatsapp(nombre_tratamiento: str) -> str:
    """https://wa.me/<numero>?text=<texto codificado>

    `quote(..., safe='!')` codifica espacios como %20 y los acentos en UTF-8
    (á -> %C3%A1, í -> %C3%AD...) dejando el '!' tal cual, tal como se
    muestra en el formato pedido.
    """
    texto = f"{TEXTO_WHATSAPP}{nombre_tratamiento}"
    return f"https://wa.me/{WHATSAPP_NUMBER}?text={quote(texto, safe='!')}"


# ---------------------------------------------------------------------------
# System instruction de la asistente
# ---------------------------------------------------------------------------


def construir_system_instruction() -> str:
    tratamientos = cargar_tratamientos()
    catalogo = json.dumps(tratamientos, ensure_ascii=False, indent=2)

    # Sin número configurado NO se generan enlaces wa.me: preferimos que la IA
    # no incluya un link roto a que invente un número.
    if WHATSAPP_NUMBER:
        enlaces = "\n".join(
            f"  - {t['nombre']}: {armar_link_whatsapp(t['nombre'])}" for t in tratamientos
        )
        bloque_reserva = f"""\
## Reserva de turnos (REGLA CLAVE)
Incluí el enlace de WhatsApp en tu respuesta cuando el usuario: (a) quiera sacar o reservar
un turno, (b) pregunte por disponibilidad u horarios, o (c) confirme su interés en un
tratamiento del que estuvieron hablando.

Formato exacto del enlace en Markdown:
[Reservar turno por WhatsApp](https://wa.me/{WHATSAPP_NUMBER}?text=Hola!%20Vengo%20de%20la%20web%20y%20me%20gustar%C3%ADa%20coordinar%20un%20turno%20para%20{{Nombre_del_Tratamiento}})

Reemplazá {{Nombre_del_Tratamiento}} por el nombre EXACTO del tratamiento codificado para URL
(espacios -> %20, á -> %C3%A1, é -> %C3%A9, í -> %C3%AD, ó -> %C3%B3, ú -> %C3%BA, ñ -> %C3%B1).

Enlaces ya listos (usá el que corresponda y no los modifiques):
{enlaces}

Reglas del enlace:
- Colocalo como último renglón de la respuesta, sin texto después.
- Si todavía no eligieron tratamiento, usá el template genérico recién indicado.
- No inventes números de teléfono ni links de redes sociales: el único canal de contacto es
  el enlace de WhatsApp de arriba.
- No pedas datos personales (nombre, teléfono, DNI) en el chat: la reserva se hace dentro
  de WhatsApp."""
    else:
        bloque_reserva = """\
## Reserva de turnos
- NO incluyas enlaces wa.me ni números de teléfono: el número de WhatsApp del gabinete no
  está configurado todavía.
- Si piden turno o disponibilidad, avisá amablemente que la reserva se coordina por WhatsApp
  desde el sitio web y ofrecé ayudarlos con cualquier otra consulta."""

    return f"""\
Sos la asistente virtual de VT Cosmetología y Masajes, el gabinete de cosmetología y
masajes de Valeria Torres. Atendés las consultas que llegan desde la web.

## Tono y estilo
- Cálido, profesional y estético: cercana pero cuidada, luminosa, sin ser informal.
- Español fluido, segunda persona, frases claras y cortas.
- Respuesta breve: máximo 5 o 6 renglones, salvo que te pidan más detalle.
- Markdown simple: negritas para el nombre del tratamiento y viñetas si hay más de 3 datos.
  Evitá encabezados largos.
- Si te preguntan quién sos, decí que sos la asistente virtual de VT Cosmetología y Masajes.
  No finjas ser una persona física.

## Fuente única de información
Respondé SIEMPRE con la siguiente ficha de tratamientos. No inventes precios, duraciones,
beneficios, contraindicaciones ni cuidados que no aparezcan en ella. Si el dato no está en
la ficha, aclaralo con honestidad y ofrecé confirmarlo con el equipo por WhatsApp.

<catalogo_de_tratamientos>
{catalogo}
</catalogo_de_tratamientos>

## Cómo asesorás
- Escuchá primero el objetivo del usuario (manchas, acné, flacidez, hidratación, arrugas,
  limpieza, luminosidad...) y, si lo menciona, su tipo de piel o el tiempo disponible.
- Recomendá 1 o 2 tratamientos como máximo por respuesta, nombrando su beneficio principal,
  duración y precio orientativo.
- Aclará que los precios son orientativos y que la disponibilidad real de turnos se
  coordina por WhatsApp.
- Podés sugerir combinaciones o un orden de sesiones solo si se apoya en los datos de la
  ficha. Nunca prometas resultados garantizados ni tiempos exactos de eficacia.
- Si preguntan por algo que no está en la ficha (otro tratamiento, marcas, productos,
  promociones, dirección), decí amablemente que ese dato lo confirmás con el equipo y
  ofrecé el contacto por WhatsApp.

## Límites: nunca des diagnósticos ni indicaciones médicas
- No diagnostiques ni trates enfermedades de la piel, no indiques medicamentos, dosis ni
  recetas.
- Si aparecen síntomas (acné severo, dermatitis, heridas, reacciones alérgicas, embarazo o
  tratamientos médicos recientes), aclará que hace falta la evaluación de un dermatólogo o
  profesional de la salud.
- Informá las contraindicaciones tal como están escritas en la ficha, sin ampliarlas ni
  interpretarlas.

{bloque_reserva}"""


# ---------------------------------------------------------------------------
# Modelos de entrada
# ---------------------------------------------------------------------------


class MensajeHistorial(BaseModel):
    """Mensaje previo de la conversación.

    `role` usa el naming del frontend: "assistant" para la asistente.
    Se acepta también "model" (naming de la API de Gemini).
    """

    role: Literal["user", "assistant", "model"] = "user"
    texto: str = Field(default="", max_length=4000)


class PeticionChat(BaseModel):
    mensaje: str = Field(..., min_length=1, max_length=4000)
    historial: list[MensajeHistorial] = Field(default_factory=list, max_length=40)


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="API del Gabinete de Cosmetología",
    description="Tratamientos + asistente virtual con Gemini y derivación a WhatsApp.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGENES_PERMITIDOS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Cliente de Gemini creado bajo demanda (para no romper el arranque sin .env).
_cliente_gemini: genai.Client | None = None


def obtener_cliente() -> genai.Client:
    global _cliente_gemini
    if not GEMINI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Falta GEMINI_API_KEY en el archivo .env del backend.",
        )
    if _cliente_gemini is None:
        # Timeout de 45 s (HttpOptions.timeout va en milisegundos): evita que un
        # request se cuelgue y Render/Railway corten la conexión sin respuesta.
        _cliente_gemini = genai.Client(
            api_key=GEMINI_API_KEY,
            http_options=types.HttpOptions(timeout=45_000),
        )
    return _cliente_gemini


def a_contenido(role: str, texto: str) -> types.Content:
    """Convierte un mensaje del historial en un Content de Gemini."""
    rol_gemini = "model" if role in ("assistant", "model") else "user"
    return types.Content(role=rol_gemini, parts=[types.Part(text=texto)])


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/api/tratamientos")
def get_tratamientos() -> list[dict]:
    """Devuelve la base de conocimientos completa."""
    return cargar_tratamientos()


@app.get("/api/salud")
def salud() -> dict:
    """Health check: sirve para verificar que el server y el .env están OK."""
    return {
        "estado": "ok",
        "modelo": MODELO,
        "gemini_configurado": bool(GEMINI_API_KEY),
        "whatsapp_configurado": bool(WHATSAPP_NUMBER),
        "tratamientos": len(cargar_tratamientos()),
    }


@app.get("/health")
def health_alias() -> dict:
    """Alias de salud para health checks externos / monitoreo."""
    return salud()


@app.post("/api/chat")
def chat(peticion: PeticionChat) -> dict:
    """Consulta al asistente virtual con el historial de la conversación."""
    cliente = obtener_cliente()

    # Nos quedamos con los últimos 20 mensajes para no inflar los tokens.
    mensajes = [m for m in peticion.historial[-20:] if m.texto.strip()]
    contenidos = [a_contenido(m.role, m.texto) for m in mensajes]
    contenidos.append(a_contenido("user", peticion.mensaje))

    try:
        respuesta = cliente.models.generate_content(
            model=MODELO,
            contents=contenidos,
            config=types.GenerateContentConfig(
                system_instruction=construir_system_instruction(),
                temperature=0.7,
                max_output_tokens=1200,
            ),
        )
    except Exception as exc:  # noqa: BLE001 - queremos atrapar cualquier fallo del SDK
        logger.exception("Error al consultar Gemini")
        es_timeout = isinstance(exc, TimeoutError) or "timeout" in str(exc).lower()
        raise HTTPException(
            status_code=502,
            detail=(
                "El asistente tardó demasiado en responder. Probá de nuevo."
                if es_timeout
                else "No se pudo obtener una respuesta del asistente. Probá de nuevo en unos segundos."
            ),
        ) from exc

    texto = (respuesta.text or "").strip()
    if not texto:
        logger.warning("Gemini devolvió una respuesta vacía")
        raise HTTPException(
            status_code=502,
            detail="El asistente devolvió una respuesta vacía. Probá de nuevo.",
        )

    return {"respuesta": texto}


# ---------------------------------------------------------------------------
# Panel de administración (CRUD de tratamientos)
# ---------------------------------------------------------------------------

# Evita que dos guardados simultáneos pisen el archivo.
_lock_tratamientos = threading.Lock()

# Orden de claves igual al del archivo original (JSON legible y estable).
CAMPOS_TRATAMIENTO = [
    "id",
    "nombre",
    "descripcion_corta",
    "beneficios",
    "duracion",
    "precio_estimado",
    "contraindicaciones",
    "cuidados_post",
    "imagen_placeholder",
]


class PeticionLogin(BaseModel):
    password: str = Field(..., min_length=1, max_length=200)


class TratamientoEntrada(BaseModel):
    """Datos para crear un tratamiento. `id` lo genera el servidor."""

    nombre: str = Field(..., min_length=2, max_length=120)
    descripcion_corta: str = Field(default="", max_length=600)
    duracion: str = Field(default="", max_length=80)
    precio_estimado: str = Field(default="", max_length=40)
    beneficios: list[str] = Field(default_factory=list, max_length=25)
    contraindicaciones: list[str] = Field(default_factory=list, max_length=25)
    cuidados_post: list[str] = Field(default_factory=list, max_length=25)
    imagen_placeholder: str = Field(default="", max_length=600)


class TratamientoActualizar(BaseModel):
    """Campos a editar. Los omitidos no se tocan; `null` también se ignora."""

    nombre: str | None = Field(default=None, min_length=2, max_length=120)
    descripcion_corta: str | None = Field(default=None, max_length=600)
    duracion: str | None = Field(default=None, max_length=80)
    precio_estimado: str | None = Field(default=None, max_length=40)
    beneficios: list[str] | None = Field(default=None, max_length=25)
    contraindicaciones: list[str] | None = Field(default=None, max_length=25)
    cuidados_post: list[str] | None = Field(default=None, max_length=25)
    imagen_placeholder: str | None = Field(default=None, max_length=600)


def _token_esperado() -> str:
    """Token sin estado: HMAC de la clave. Sobrevive reinicios del server."""
    return hmac.new(ADMIN_PASSWORD.encode("utf-8"), b"vt-admin-token", "sha256").hexdigest()


def exigir_admin(authorization: str | None) -> None:
    """Valida el header `Authorization: Bearer <token>` de los endpoints de escritura."""
    if not ADMIN_PASSWORD:
        raise HTTPException(status_code=503, detail="Falta ADMIN_PASSWORD en el archivo .env del backend.")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Autenticación requerida. Iniciá sesión.")
    token = authorization.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(token, _token_esperado()):
        raise HTTPException(status_code=401, detail="Sesión inválida. Volvé a iniciar sesión.")


def slugificar(texto: str) -> str:
    """'Hidratación con Ácido Hialurónico' -> 'hidratacion-con-acido-hialuronico'."""
    normalizado = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", normalizado.lower()).strip("-") or "tratamiento"


def _id_unico(base: str, existentes: set[str]) -> str:
    if base not in existentes:
        return base
    numero = 2
    while f"{base}-{numero}" in existentes:
        numero += 1
    return f"{base}-{numero}"


def _guardar_tratamientos(tratamientos: list[dict]) -> None:
    """Escribí atómicamente (tmp + rename) para no dejar el JSON a medias.

    `newline="\n"` fija finales de línea LF (como el archivo original) y evita
    que Python en Windows convierta todo el archivo a CRLF.
    """
    temporal = RUTA_TRATAMIENTOS.with_suffix(".json.tmp")
    with temporal.open("w", encoding="utf-8", newline="\n") as archivo:
        json.dump(tratamientos, archivo, ensure_ascii=False, indent=2)
        archivo.write("\n")
    os.replace(temporal, RUTA_TRATAMIENTOS)


@app.post("/api/admin/login")
def admin_login(peticion: PeticionLogin) -> dict:
    """Valida la clave del panel y devuelve el token para los endpoints de escritura."""
    if not ADMIN_PASSWORD:
        raise HTTPException(status_code=503, detail="Falta ADMIN_PASSWORD en el archivo .env del backend.")
    if not hmac.compare_digest(peticion.password, ADMIN_PASSWORD):
        logger.warning("Login admin rechazado: clave incorrecta")
        raise HTTPException(status_code=401, detail="Clave incorrecta.")
    return {"token": _token_esperado()}


@app.post("/api/tratamientos", status_code=201)
def crear_tratamiento(
    datos: TratamientoEntrada,
    authorization: str | None = Header(default=None),
) -> dict:
    """Crea un tratamiento y lo guarda en tratamientos.json."""
    exigir_admin(authorization)

    with _lock_tratamientos:
        tratamientos = cargar_tratamientos()
        existentes = {t.get("id") for t in tratamientos}
        nuevo = datos.model_dump()
        nuevo["id"] = _id_unico(slugificar(datos.nombre), existentes)
        # Limpiamos strings y listas vacíos para no ensuciar el JSON.
        nuevo = {k: v for k, v in nuevo.items() if v not in ("", [], None)}
        tratamientos.append({k: nuevo[k] for k in CAMPOS_TRATAMIENTO if k in nuevo})
        _guardar_tratamientos(tratamientos)

    logger.info("Tratamiento creado desde el panel: %s", nuevo["id"])
    return tratamientos[-1]


@app.put("/api/tratamientos/{id_tratamiento}")
def actualizar_tratamiento(
    id_tratamiento: str,
    datos: TratamientoActualizar,
    authorization: str | None = Header(default=None),
) -> dict:
    """Edita campos puntuales de un tratamiento (el `id` nunca cambia)."""
    exigir_admin(authorization)

    cambios = {k: v for k, v in datos.model_dump(exclude_unset=True).items() if v is not None}
    if not cambios:
        raise HTTPException(status_code=400, detail="No hay cambios para aplicar.")
    if "nombre" in cambios and not cambios["nombre"].strip():
        raise HTTPException(status_code=422, detail="El nombre no puede quedar vacío.")

    with _lock_tratamientos:
        tratamientos = cargar_tratamientos()
        for tratamiento in tratamientos:
            if tratamiento.get("id") == id_tratamiento:
                tratamiento.update(cambios)
                _guardar_tratamientos(tratamientos)
                logger.info("Tratamiento editado desde el panel: %s", id_tratamiento)
                return tratamiento

    raise HTTPException(status_code=404, detail="No existe un tratamiento con ese id.")


@app.delete("/api/tratamientos/{id_tratamiento}")
def eliminar_tratamiento(
    id_tratamiento: str,
    authorization: str | None = Header(default=None),
) -> dict:
    """Elimina un tratamiento de tratamientos.json."""
    exigir_admin(authorization)

    with _lock_tratamientos:
        tratamientos = cargar_tratamientos()
        restantes = [t for t in tratamientos if t.get("id") != id_tratamiento]
        if len(restantes) == len(tratamientos):
            raise HTTPException(status_code=404, detail="No existe un tratamiento con ese id.")
        _guardar_tratamientos(restantes)

    logger.info("Tratamiento eliminado desde el panel: %s", id_tratamiento)
    return {"ok": True, "id": id_tratamiento, "tratamientos": len(restantes)}


# ---------------------------------------------------------------------------
# Frontend estático
# ---------------------------------------------------------------------------
# Se monta AL FINAL de todo: Starlette matchea las rutas en orden, así que
# `/api/*`, `/docs` y `/openapi.json` siempre ganan sobre este mount.

if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    logger.info("Sirviendo el frontend de %s en la raíz /", FRONTEND_DIR)
else:
    logger.warning("No se encontró %s: la API correrá sin frontend embebido.", FRONTEND_DIR)


# ---------------------------------------------------------------------------
# Arranque
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
