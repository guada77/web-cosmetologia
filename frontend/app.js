/* =============================================================
   Valeria Torres · Cosmetología y Masajes — app.js
   -------------------------------------------------------------
   Módulos:
     · Config       parámetros de la app
     · UI           helpers de DOM + render de Markdown seguro
     · API          comunicación con el backend FastAPI
     · Tratamientos carga y pintado de las tarjetas
     · Chat         conversación con la asistente virtual
     · App          arranque y utilidades generales
   ============================================================= */

/* ---------------------------- Config ---------------------------- */

const CONFIG = {
  API_BASE: '', // mismo dominio: las rutas son relativas (/api/...)
  TIMEOUT_MS: 45000,
  BIENVENIDA:
    '¡Hola! Soy la asistente virtual de Valeria Torres · Cosmetología y Masajes. ' +
    'Preguntame por tratamientos, precios, duración o cuidados post, ' +
    'y cuando quieras reservar te dejo el link de WhatsApp. ¿En qué te puedo ayudar?',
};

/* ------------------------------ UI ------------------------------ */

const UI = {
  $(selector, contexto = document) {
    return contexto.querySelector(selector);
  },

  $$(selector, contexto = document) {
    return Array.from(contexto.querySelectorAll(selector));
  },

  /** Ícono de WhatsApp (glifo) para el botón verde del chat. */
  iconoWhatsapp:
    '<svg class="whatsapp__icono" width="17" height="17" viewBox="0 0 24 24" fill="currentColor" ' +
    'aria-hidden="true"><path d="M17.47 14.38c-.3-.15-1.75-.86-2.02-.96-.27-.1-.47-.15-.67.15-.2.3-.77.96-.94 1.16-.17.2-.35.22-.65.07-.3-.15-1.25-.46-2.38-1.47-.88-.78-1.47-1.75-1.64-2.05-.17-.3-.02-.46.13-.61.13-.13.3-.35.45-.52.15-.17.2-.3.3-.5.1-.2.05-.37-.02-.52-.08-.15-.67-1.61-.92-2.2-.24-.58-.49-.5-.67-.51h-.57c-.2 0-.52.07-.79.37-.27.3-1.04 1.01-1.04 2.47s1.06 2.87 1.21 3.07c.15.2 2.1 3.2 5.08 4.49.71.3 1.26.49 1.69.63.71.22 1.36.19 1.87.12.57-.09 1.75-.72 2-1.41.25-.69.25-1.28.17-1.41-.07-.13-.27-.2-.57-.35Z"/><path d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2 22l5.28-1.38a9.9 9.9 0 0 0 4.75 1.21h.01c5.46 0 9.91-4.45 9.91-9.91 0-2.65-1.03-5.14-2.9-7.01A9.82 9.82 0 0 0 12.04 2Zm0 18.13c-1.48 0-2.93-.4-4.2-1.15l-.3-.18-3.12.82.83-3.05-.2-.31a8.2 8.2 0 0 1-1.26-4.38c0-4.54 3.7-8.23 8.25-8.23 2.2 0 4.27.86 5.83 2.42a8.19 8.19 0 0 1 2.41 5.82c0 4.54-3.7 8.24-8.24 8.24Z"/></svg>',

  /** Escapa HTML para que ningún texto externo inyecte marcado. */
  escapeHtml(texto) {
    return String(texto).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    })[c]);
  },

  /** Formateo dentro de una línea: enlaces, negritas, itálicas. */
  enlinea(texto) {
    return texto
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_m, etiqueta, url) => {
        const esWhats = /wa\.me|whatsapp/i.test(url);
        if (esWhats) {
          // Cualquier link de wa.me se renderiza como botón verde con ícono
          // de WhatsApp (nunca como URL cruda).
          return (
            `<a href="${url}" target="_blank" rel="noopener noreferrer" class="whatsapp">` +
            UI.iconoWhatsapp +
            `<span>${etiqueta}</span></a>`
          );
        }
        return `<a href="${url}" target="_blank" rel="noopener noreferrer">${etiqueta}</a>`;
      })
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[^*\w])\*([^*\n]+)\*/g, '$1<em>$2</em>');
  },

  /** Markdown mínimo y seguro (párrafos, listas, títulos, enlaces). */
  markdown(texto) {
    const lineas = UI.escapeHtml(texto).split(/\r?\n/);
    let html = '';
    let lista = null;

    const cerrar = () => {
      if (lista) {
        html += `</${lista}>`;
        lista = null;
      }
    };

    for (const linea of lineas) {
      const t = linea.trim();
      if (!t) {
        cerrar();
        continue;
      }

      const titulo = t.match(/^#{1,4}\s+(.*)$/);
      const itemOrdenado = t.match(/^\d+[.)]\s+(.*)$/);
      const item = t.match(/^[-*•]\s+(.*)$/);

      if (titulo) {
        cerrar();
        html += `<p class="mensaje__titulo">${UI.enlinea(titulo[1])}</p>`;
      } else if (itemOrdenado) {
        if (lista !== 'ol') {
          cerrar();
          html += '<ol>';
          lista = 'ol';
        }
        html += `<li>${UI.enlinea(itemOrdenado[1])}</li>`;
      } else if (item) {
        if (lista !== 'ul') {
          cerrar();
          html += '<ul>';
          lista = 'ul';
        }
        html += `<li>${UI.enlinea(item[1])}</li>`;
      } else {
        cerrar();
        html += `<p>${UI.enlinea(t)}</p>`;
      }
    }

    cerrar();
    return html || '<p></p>';
  },

  /** Scroll suave a una sección, respetando la navbar sticky. */
  irA(selector) {
    const destino = document.querySelector(selector);
    if (destino) destino.scrollIntoView({ behavior: 'smooth', block: 'start' });
  },
};

/* ------------------------------ API ----------------------------- */

const API = {
  async _pedir(url, opciones = {}) {
    const controlador = new AbortController();
    const reloj = setTimeout(() => controlador.abort(), CONFIG.TIMEOUT_MS);

    try {
      const respuesta = await fetch(url, { ...opciones, signal: controlador.signal });

      if (!respuesta.ok) {
        let detalle = '';
        try {
          const cuerpo = await respuesta.json();
          detalle = cuerpo.detail || '';
        } catch {
          /* respuesta sin JSON: ignoramos */
        }
        const error = new Error(detalle || `Error HTTP ${respuesta.status}`);
        error.status = respuesta.status;
        throw error;
      }

      return await respuesta.json();
    } catch (error) {
      if (error.name === 'AbortError') {
        const err = new Error('El servidor tardó demasiado en responder.');
        err.status = 408;
        throw err;
      }
      if (!error.status) {
        const err = new Error('No hay conexión con el servidor del gabinete.');
        err.status = 0;
        throw err;
      }
      throw error;
    } finally {
      clearTimeout(reloj);
    }
  },

  getTratamientos() {
    return this._pedir(`${CONFIG.API_BASE}/api/tratamientos`);
  },

  enviarChat(mensaje, historial) {
    return this._pedir(`${CONFIG.API_BASE}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mensaje, historial }),
    });
  },
};

/* ------------------------- Tratamientos ------------------------- */

const Tratamientos = {
  grilla: null,
  error: null,

  init() {
    this.grilla = UI.$('#tratamientos-grid');
    this.error = UI.$('#tratamientos-error');

    UI.$('#tratamientos-reintentar').addEventListener('click', () => this.cargar());

    // Delegación de eventos: la grilla se repinta completa.
    this.grilla.addEventListener('click', (evento) => {
      const boton = evento.target.closest('[data-consultar]');
      if (boton) Chat.consultarTratamiento(boton.dataset.consultar);
    });

    this.cargar();
  },

  esqueleto() {
    this.error.classList.add('hidden');
    this.grilla.classList.remove('hidden');
    this.grilla.setAttribute('aria-busy', 'true');
    this.grilla.innerHTML = Array.from({ length: 6 })
      .map(
        () => `
        <div class="overflow-hidden rounded-2xl bg-white ring-1 ring-black/5">
          <div class="skeleton aspect-[4/3] w-full"></div>
          <div class="space-y-3 p-5">
            <div class="skeleton h-6 w-3/4 rounded-lg"></div>
            <div class="skeleton h-4 w-full rounded-lg"></div>
            <div class="skeleton h-4 w-5/6 rounded-lg"></div>
            <div class="skeleton mt-4 h-9 w-full rounded-full"></div>
          </div>
        </div>`
      )
      .join('');
  },

  async cargar() {
    this.esqueleto();
    try {
      const tratamientos = await API.getTratamientos();
      this.render(tratamientos);
    } catch (error) {
      console.error('Error al cargar tratamientos:', error);
      this.grilla.classList.add('hidden');
      this.error.classList.remove('hidden');
    } finally {
      this.grilla.setAttribute('aria-busy', 'false');
    }
  },

  render(tratamientos) {
    if (!Array.isArray(tratamientos) || tratamientos.length === 0) {
      this.grilla.classList.add('hidden');
      this.error.classList.remove('hidden');
      return;
    }
    this.grilla.innerHTML = tratamientos.map((t) => this.tarjeta(t)).join('');
  },

  tarjeta(t) {
    const nombre = UI.escapeHtml(t.nombre || '');
    const imagen = UI.escapeHtml(t.imagen_placeholder || '');
    const beneficios = (Array.isArray(t.beneficios) ? t.beneficios : [])
      .map(
        (b) => `
        <li class="tarjeta-tratamiento__beneficio">
          <svg class="mt-0.5 h-3.5 w-3.5 shrink-0 text-oro-fuerte" viewBox="0 0 24 24" fill="none"
               stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"
               aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>
          <span>${UI.escapeHtml(b)}</span>
        </li>`
      )
      .join('');

    return `
      <article class="tarjeta-tratamiento animacion-entrada">
        <div class="tarjeta-tratamiento__imagen">
          <img src="${imagen}" alt="Tratamiento ${nombre}" loading="lazy"
               onerror="this.remove()">
        </div>

        <div class="flex flex-1 flex-col p-5">
          <div class="flex items-start justify-between gap-3">
            <h3 class="font-display text-xl leading-snug">${nombre}</h3>
            <span class="shrink-0 rounded-full bg-oro/15 px-3 py-1 text-sm font-bold text-oro-fuerte">
              ${UI.escapeHtml(t.precio_estimado || '')}
            </span>
          </div>

          <p class="mt-2 text-sm leading-relaxed text-carbon/65">
            ${UI.escapeHtml(t.descripcion_corta || '')}
          </p>

          <ul class="mt-4 space-y-2">${beneficios}</ul>

          <div class="mt-5 flex items-center gap-2 border-t border-black/5 pt-4 text-xs font-medium text-carbon/70">
            <svg class="h-3.5 w-3.5 text-oro-fuerte" viewBox="0 0 24 24" fill="none"
                 stroke="currentColor" stroke-width="1.8" stroke-linecap="round"
                 stroke-linejoin="round" aria-hidden="true">
              <circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>
            </svg>
            ${UI.escapeHtml(t.duracion || '')}
          </div>

          <button type="button" data-consultar="${nombre}"
                  class="mt-4 w-full rounded-full border border-oro/60 px-4 py-2.5 text-sm
                         font-semibold text-oro-fuerte transition hover:bg-oro-fuerte hover:text-white
                         focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2
                         focus-visible:outline-oro-fuerte">
            Consultar a la IA sobre este tratamiento
          </button>
        </div>
      </article>`;
  },
};

/* ----------------------------- Chat ----------------------------- */

const Chat = {
  historialChat: [],
  esperando: false,
  caja: null,
  input: null,
  boton: null,

  init() {
    this.caja = UI.$('#chat-messages');
    this.input = UI.$('#chat-input');
    this.boton = UI.$('#chat-enviar');

    UI.$('#chat-form').addEventListener('submit', (evento) => {
      evento.preventDefault();
      this.enviar(this.input.value);
    });

    this.input.addEventListener('input', () => this.ajutarAlto());
    this.input.addEventListener('keydown', (evento) => {
      if (evento.key === 'Enter' && !evento.shiftKey) {
        evento.preventDefault();
        this.enviar(this.input.value);
      }
    });

    // Chips de preguntas rápidas
    UI.$$('.chip').forEach((chip) => {
      chip.addEventListener('click', () => this.enviar(chip.dataset.pregunta));
    });

    // Mensaje de bienvenida (también viaja en el historial)
    this.agregar('ia', CONFIG.BIENVENIDA);
    this.historialChat.push({ role: 'assistant', texto: CONFIG.BIENVENIDA });

    // Botón flotante para llegar al chat desde cualquier sección
    this.botonFlotante();
  },

  agregar(rol, texto) {
    const esUsuario = rol === 'usuario';
    const burbuja = document.createElement('div');
    burbuja.className = `mensaje ${esUsuario ? 'mensaje--usuario' : 'mensaje--ia'}`;

    const interior = document.createElement('div');
    interior.className = 'mensaje__burbuja';
    interior.innerHTML = esUsuario
      ? UI.escapeHtml(texto).replace(/\n/g, '<br>')
      : UI.markdown(texto);

    burbuja.appendChild(interior);
    this.caja.appendChild(burbuja);
    this.scrollAlFinal();
    return burbuja;
  },

  indicador() {
    const puntos = document.createElement('div');
    puntos.className = 'escribiendo';
    puntos.setAttribute('role', 'status');
    puntos.setAttribute('aria-label', 'Asistente escribiendo...');
    puntos.innerHTML = '<span></span><span></span><span></span>';
    this.caja.appendChild(puntos);
    this.scrollAlFinal();
    return puntos;
  },

  scrollAlFinal() {
    this.caja.scrollTo({ top: this.caja.scrollHeight, behavior: 'smooth' });
  },

  ajutarAlto() {
    this.input.style.height = 'auto';
    this.input.style.height = `${Math.min(this.input.scrollHeight, 112)}px`;
  },

  async enviar(texto) {
    const mensaje = String(texto || '').trim();
    if (!mensaje || this.esperando) return;

    this.input.value = '';
    this.ajutarAlto();
    this.agregar('usuario', mensaje);

    this.esperando = true;
    this.boton.disabled = true;
    UI.$$('.chip').forEach((c) => (c.disabled = true));
    const puntos = this.indicador();

    try {
      // El backend espera el historial de mensajes ANTERIORES al actual.
      const datos = await API.enviarChat(mensaje, this.historialChat.slice());
      puntos.remove();
      this.agregar('ia', datos.respuesta);
      this.historialChat.push({ role: 'user', texto: mensaje });
      this.historialChat.push({ role: 'assistant', texto: datos.respuesta });
    } catch (error) {
      console.error('Error del chat:', error);
      puntos.remove();
      this.agregar('ia', this.mensajeDeError(error));
      // No sumamos la falla al historial para no contaminar la conversación.
    } finally {
      this.esperando = false;
      this.boton.disabled = false;
      UI.$$('.chip').forEach((c) => (c.disabled = false));
      this.input.focus({ preventScroll: true });
    }
  },

  mensajeDeError(error) {
    switch (error.status) {
      case 0:
        return 'No pude conectar con el servidor del gabinete. Intentá de nuevo en unos segundos.';
      case 503:
        return 'El asistente todavía no está configurado: falta cargar la clave de Gemini en el backend.';
      case 408:
        return 'La consulta tardó demasiado. Probá de nuevo en unos segundos.';
      default:
        return 'Ups, algo salió mal. Probá de nuevo en unos segundos.';
    }
  },

  /** Botón de tarjeta: scrollea al chat y envía la consulta sola. */
  consultarTratamiento(nombre) {
    if (this.esperando) return;
    UI.irA('#asistente');
    const mensaje =
      `Me interesa el tratamiento "${nombre}". ¿Podés contarme en qué consiste, ` +
      'cuáles son sus beneficios, duración y cuidados post?';
    window.setTimeout(() => this.enviar(mensaje), 550);
  },

  /**
   * Botón flotante (esquina inferior derecha) que lleva al chat desde
   * cualquier parte de la web. Se oculta mientras el chat esté a la vista.
   */
  botonFlotante() {
    if (document.querySelector('.boton-flotante')) return;

    const boton = document.createElement('button');
    boton.type = 'button';
    boton.className = 'boton-flotante';
    boton.setAttribute('aria-label', 'Ir al asistente virtual');
    boton.innerHTML =
      '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M21 11.5a8.38 8.38 0 0 1-8.5 8.5 9.06 9.06 0 0 1-3.9-.85L3 21l1.9-5.6A8.38 8.38 0 0 1 4 11.5 8.5 8.5 0 0 1 12.5 3 8.38 8.38 0 0 1 21 11.5Z"/>' +
      '<path d="M8.5 10.5h7M8.5 13.5h4.5"/></svg>';
    boton.addEventListener('click', () => UI.irA('#asistente'));
    document.body.appendChild(boton);

    const seccion = UI.$('#asistente');
    if (seccion && 'IntersectionObserver' in window) {
      const observador = new IntersectionObserver(
        ([entrada]) => boton.classList.toggle('boton-flotante--oculto', entrada.isIntersecting),
        { threshold: 0.2 }
      );
      observador.observe(seccion);
    }
  },
};

/* ------------------------------ App ----------------------------- */

const App = {
  init() {
    this.menuMovil();
    this.anio();
    Tratamientos.init();
    Chat.init();
  },

  menuMovil() {
    const toggle = UI.$('#menu-toggle');
    const panel = UI.$('#menu-mobile');
    const iconoMenu = UI.$('#icono-menu');
    const iconoCerrar = UI.$('#icono-cerrar');

    const cerrar = () => {
      panel.classList.add('hidden');
      iconoMenu.classList.remove('hidden');
      iconoCerrar.classList.add('hidden');
      toggle.setAttribute('aria-expanded', 'false');
      toggle.setAttribute('aria-label', 'Abrir menú');
    };

    toggle.addEventListener('click', () => {
      const abierto = !panel.classList.contains('hidden');
      if (abierto) {
        cerrar();
      } else {
        panel.classList.remove('hidden');
        iconoMenu.classList.add('hidden');
        iconoCerrar.classList.remove('hidden');
        toggle.setAttribute('aria-expanded', 'true');
        toggle.setAttribute('aria-label', 'Cerrar menú');
      }
    });

    UI.$$('a', panel).forEach((enlace) => enlace.addEventListener('click', cerrar));
  },

  anio() {
    const destino = UI.$('#anio');
    if (destino) destino.textContent = String(new Date().getFullYear());
  },
};

App.init();

// Handle de depuración: permite inspeccionar los módulos desde la consola
// del navegador (p. ej. VT.UI.markdown('...')). No afecta el funcionamiento.
window.VT = { CONFIG, UI, API, Tratamientos, Chat };
