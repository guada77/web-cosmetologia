# Valeria Torres · Cosmetología y Masajes — Web + Asistente Virtual

Aplicación web para el gabinete de cosmetología y masajes de Valeria Torres, con un
asistente virtual integrado que asesora sobre tratamientos y deriva a WhatsApp para
reservar turnos. Incluye un panel privado de administración para editar los
tratamientos sin tocar código.

## 1. Cómo funciona

**Un solo servidor para todo**: FastAPI sirve la API (`/api/*`) **y** los archivos
del frontend (`/`, `/admin.html`, …) desde el mismo dominio. No hay CORS que
configurar ni URLs de `localhost` en el código: el frontend usa rutas relativas.

```
Navegador ──► FastAPI (un dominio, un puerto)
               ├──  /                → frontend/index.html
               ├──  /admin.html      → panel de administración
               ├──  /api/tratamientos│ /api/chat  → API + Gemini
               └──  tratamientos.json            → base de conocimientos
```

- La web y la IA leen `tratamientos.json` **en cada request**: un cambio hecho
  desde el panel se refleja al instante en ambos.
- El asistente usa Google Gemini (`gemini-3.5-flash-lite`) y deriva a WhatsApp.

## 2. Requisitos

- Python 3.10 o superior
- Una clave de Google AI Studio → <https://aistudio.google.com/apikey>
- Un número de WhatsApp del gabinete (formato internacional sin `+` ni espacios)

## 3. Instalación y ejecución local

```bash
cd backend
python -m venv .venv
```

Activá el entorno:

- **Windows (PowerShell):** `.\.venv\Scripts\Activate.ps1`
- **Windows (CMD):** `.\.venv\Scripts\activate.bat`
- **macOS / Linux:** `source .venv/bin/activate`

Instalá las dependencias y creá el archivo de entorno:

```bash
pip install -r requirements.txt
cp .env.example .env      # Windows: copiá .env.example a mano y renombralo
```

Completá `.env` con tus datos (ver tabla de la sección 4) y levantá el servidor:

```bash
uvicorn main:app --reload --port 8000
# o directamente: python main.py
```

Abrí **<http://127.0.0.1:8000/>** — la web, el chat y el panel se sirven desde ahí.
No hace falta ningún servidor aparte para el frontend.

- Swagger UI (para probar endpoints): <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/api/salud>
- Panel de administración: <http://127.0.0.1:8000/admin.html>

## 4. Variables de entorno

Se cargan desde `backend/.env` en desarrollo, y desde el **dashboard de la
plataforma** en producción (Render / Railway). El `.env` está en `.gitignore`:
nunca se sube a git.

| Variable            | Obligatoria | Descripción                                                                 |
| ------------------- | ----------- | --------------------------------------------------------------------------- |
| `GEMINI_API_KEY`    | Sí¹         | Clave de Google AI Studio. Sin ella, `/api/chat` responde `503` con un mensaje claro en la UI. |
| `WHATSAPP_NUMBER`   | Sí          | Número en formato internacional. Ej.: `5492995818757` (Argentina). Sin él, los enlaces de WhatsApp salen incompletos. |
| `ADMIN_PASSWORD`    | Sí²         | Clave del panel `/admin.html`. Sin ella, los endpoints de escritura responden `503`. |
| `TRATAMIENTOS_PATH` | No          | Ruta alternativa a `tratamientos.json`, para apuntarla a un disco persistente en producción. |
| `FRONTEND_ORIGINS`  | No          | Orígenes CORS permitidos, separados por coma. Solo hace falta si en desarrollo servís el frontend desde otro puerto (ej. `http://localhost:5173`). En producción no aplica: todo es mismo dominio. |

> ¹ La web funciona sin clave (las tarjetas se ven igual); solo el chat queda
> deshabilitado con el mensaje controlado.
> ² Si cambiás `ADMIN_PASSWORD`, reiniciá el backend para que recargue el `.env`.

Ejemplo de `backend/.env`:

```bash
GEMINI_API_KEY=AIza...
WHATSAPP_NUMBER=5492995818757
ADMIN_PASSWORD=valeria2026
```

## 5. Panel de administración

Página privada en **`/admin.html`** para gestionar los tratamientos **sin tocar
código**:

- **Login** con `ADMIN_PASSWORD`; la sesión se guarda en el navegador y se borra
  con *Salir*.
- **Lista** de tratamientos con todos los campos editables: nombre, precio,
  duración, descripción, beneficios, contraindicaciones, cuidados post e imagen
  (las listas se editan uno por línea).
- **Guardar** → `PUT`, **Agregar** → `POST` (el `id` se genera solo a partir del
  nombre) y **Eliminar** → `DELETE` con confirmación.
- Todo se escribe en `tratamientos.json` y **la web y la IA se actualizan en el
  siguiente request**.

## 6. Desplegar en producción

El proyecto está pensado para correr en **un solo servicio** (Render o Railway):
el mismo proceso atiende la web y la API, así que no hay CORS ni orígenes que
coordinar.

### Antes de desplegar

1. Subí el proyecto a un repositorio de GitHub (`.env` va ignorado por
   `.gitignore`: las claves **no** viajan en el código).
2. Tengas a mano: `GEMINI_API_KEY`, `WHATSAPP_NUMBER` y `ADMIN_PASSWORD`.

### Opción A — Render

1. En <https://render.com> → **New** → **Web Service** → conectá el repo de GitHub.
2. Configurá el servicio:

   | Campo            | Valor                                     |
   | ---------------- | ----------------------------------------- |
   | **Root Directory**   | `backend`                             |
   | **Runtime**          | Python                                |
   | **Build Command**    | `pip install -r requirements.txt`     |
   | **Start Command**    | `uvicorn main:app --host 0.0.0.0 --port $PORT` |
   | **Health Check Path**| `/api/salud`                          |

3. En **Environment** cargá las variables (tab *Environment* → *Add Environment
   Variable*):

   | Key                  | Valor de ejemplo           |
   | -------------------- | -------------------------- |
   | `GEMINI_API_KEY`     | `AIza...`                  |
   | `WHATSAPP_NUMBER`    | `5492995818757`            |
   | `ADMIN_PASSWORD`     | una clave segura           |

4. **Create Web Service** y esperá el deploy. La URL pública queda algo como
   `https://tu-proyecto.onrender.com`.

### Opción B — Railway

1. En <https://railway.app> → **New Project** → **Deploy from GitHub Repo**.
2. Railway detecta Python por `requirements.txt`. En el servicio → **Settings**:

   | Campo               | Valor                                     |
   | ------------------- | ----------------------------------------- |
   | **Root Directory**      | `backend`                             |
   | **Start Command**       | `uvicorn main:app --host 0.0.0.0 --port $PORT` |
   | **Healthcheck Path**    | `/api/salud`                          |

3. Pestaña **Variables**: agregá `GEMINI_API_KEY`, `WHATSAPP_NUMBER` y
   `ADMIN_PASSWORD`.
4. En **Settings → Networking**, activá **Public Networking** (*Generate Domain*)
   para obtener la URL pública.
5. Cada push a la rama principal vuelve a desplegar.

### Después del deploy

- Abrí la URL pública: debe verse la web con las 6 tarjetas.
- Probá el chat (requiere `GEMINI_API_KEY`).
- Entrá a `/admin.html` con tu `ADMIN_PASSWORD`.

### ⚠️ Persistencia de los cambios del panel

El filesystem de Render/Railway es **efímero**: los cambios hechos desde
`/admin.html` se pierden en cada redeploy o reinicio. Para conservarlos:

1. Creá un **Disco persistente** (Render: *Disks* → *Mount Path* `/var/data`;
   Railway: *Volumes* → montado en `/data`).
2. Definí la variable `TRATAMIENTOS_PATH` apuntando al archivo dentro del disco:
   - Render: `/var/data/tratamientos.json`
   - Railway: `/data/tratamientos.json`
3. Copiá una vez el `tratamientos.json` actual a esa ruta (o cargá los
   tratamientos desde el panel después del primer deploy).

> En el plan gratuito sin disco, el panel sirve igual para ajustes puntuales,
> pero recordá que esas ediciones viven hasta el próximo deploy.

## 7. Endpoints de la API

**Públicos**

| Método | Ruta                  | Detalle                                    |
| ------ | --------------------- | ------------------------------------------ |
| `GET`  | `/api/tratamientos`   | Base de conocimientos completa              |
| `POST` | `/api/chat`           | Asistente: `{ "mensaje": "...", "historial": [...] }` → `{ "respuesta": "..." }` |
| `GET`  | `/api/salud`          | Health check rápido                        |

**Protegidos (panel)**

| Método   | Ruta                      | Requiere                     |
| -------- | ------------------------- | ---------------------------- |
| `POST`   | `/api/admin/login`        | `{ "password": "..." }`      |
| `POST`   | `/api/tratamientos`       | `Authorization: Bearer …`    |
| `PUT`    | `/api/tratamientos/{id}`  | `Authorization: Bearer …`    |
| `DELETE` | `/api/tratamientos/{id}`  | `Authorization: Bearer …`    |

El token del panel se deriva con HMAC de la clave (sin estado: sobrevive
reinicios) y las escrituras usan un lock + archivo temporal, así que el JSON
nunca queda a medias.

Ejemplo con curl (desarrollo):

```bash
curl http://127.0.0.1:8000/api/tratamientos

curl -X POST http://127.0.0.1:8000/api/chat \
  -H "Content-Type: application/json" \
  -d "{\"mensaje\":\"Tengo manchas en la cara, qué me recomiendan?\",\"historial\":[]}"
```

## 8. Reglas del asistente

- Usa **únicamente** la información de `tratamientos.json` (se inyecta en el prompt).
- Tono cálido, profesional y estético; respuestas cortas en español.
- **No da diagnósticos ni indicaciones médicas**: deriva al dermatólogo ante síntomas.
- Cuando el usuario pide turno, pregunta disponibilidad o confirma interés, responde con:

```markdown
[Reservar turno por WhatsApp](https://wa.me/5492995818757?text=Hola!%20Vengo%20de%20la%20web%20y%20me%20gustar%C3%ADa%20coordinar%20un%20turno%20para%20Dermaplaning)
```

Los enlaces por tratamiento se arman en Python (`armar_link_whatsapp`) para
garantizar el URL encoding correcto, y se listan en el prompt para que la IA use
exactamente esos.

## 9. Frontend

HTML5 + Tailwind CSS (CDN) + JavaScript vanilla modular. Usa **rutas relativas**
(`/api/tratamientos`, `/api/chat`): funciona igual servido por FastAPI en local
que en cualquier dominio de producción.

| Sección      | Detalle                                                                                       |
| ------------ | --------------------------------------------------------------------------------------------- |
| Navbar       | Marca "Valeria Torres" con el logo VT, anclas a Tratamientos / Asistente IA / Contacto y botón a WhatsApp |
| Hero         | Titular, subtítulo, imagen del gabinete y CTAs a las secciones                                 |
| `#tratamientos` | Tarjetas desde la API (foto, duración, precio, beneficios) con botón *"Consultar a la IA sobre este tratamiento*" que hace scroll al chat y envía la consulta sola |
| `#asistente` | Columna explicativa + 4 chips de preguntas rápidas y ventana de chat con indicador de escritura, Markdown seguro y botón de WhatsApp |
| Footer       | Marca, contacto (`#contacto`: Instagram y WhatsApp, sin dirección ni email) y horarios         |

### Datos a personalizar

- **Logo**: `frontend/assets/logo.png` (extraído del logo de Valeria Torres; si
  llega el archivo original en mejor calidad, reemplazarlo). Favicon en
  `assets/favicon.png`.
- **Instagram**: `https://www.instagram.com/vtcosmetologiay/` en el footer.
- **Número de WhatsApp**: `5492995818757` en los enlaces `wa.me` del navbar,
  footer y asistente (y en `WHATSAPP_NUMBER` para el chat).
- **Paleta** (tomada del logo): `#FAF8F5` hueso · `#EDE6DC` arena · `#C0977B` oro
  (marca, decoración y sobre fondo oscuro) · `#875A42` oro-fuerte (texto y
  botones, cumple contraste AA) · `#2D2D2D` carbón.
- **Horarios**: hoy son de ejemplo (L-V 9-19, S 9-14); confirmar los reales con
  Valeria.

### Calidad

Lighthouse: **Accesibilidad 100 · SEO 100 · Buenas prácticas 100** (el único aviso
de consola es el del propio CDN de Tailwind, esperado al usar CDN en desarrollo).

## 10. Estructura del proyecto

```
Proyecto predeterminado/
├── backend/
│   ├── main.py             # API FastAPI + chat con Gemini + frontend embebido
│   ├── tratamientos.json   # Base de conocimientos (6 tratamientos)
│   ├── requirements.txt
│   ├── .env                # Tus claves (no se sube a git)
│   └── .env.example
├── frontend/
│   ├── index.html          # Navbar, hero, tratamientos, asistente, footer
│   ├── admin.html          # Panel de administración (login + CRUD)
│   ├── styles.css          # Componentes propios, chat, animaciones
│   ├── app.js              # JS modular: Config · UI · API · Tratamientos · Chat
│   └── assets/             # logo.png, favicon.png, apple-touch-icon.png
├── .gitignore
└── README.md
```
