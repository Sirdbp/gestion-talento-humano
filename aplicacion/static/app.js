document.querySelectorAll('[data-enviar]').forEach(s => s.addEventListener('change', () => s.form.submit()));
document.querySelectorAll('[data-imprimir]').forEach(b => b.addEventListener('click', () => window.print()));
document.querySelectorAll('form[data-espera]').forEach(f => f.addEventListener('submit', () => {
  const b = f.querySelector('button');
  b.disabled = true;
  b.textContent = 'Procesando, puede tardar unos segundos…';
}));

// El logo gira otra vez al tocarlo
document.querySelectorAll('.giro').forEach(b => b.addEventListener('click', () => {
  b.classList.remove('gira');
  void b.offsetWidth;
  b.classList.add('gira');
}));

// Guardado inmediato desde las tablas
const aviso = document.getElementById('mensaje');
let reloj;
function avisar(texto, error) {
  aviso.textContent = texto;
  aviso.className = error ? 'error' : '';
  aviso.hidden = false;
  clearTimeout(reloj);
  reloj = setTimeout(() => { aviso.hidden = true; }, error ? 8000 : 2000);
}
function mostrarMotivos(fila) {
  for (const [motivo, campo, valor] of [['rechazo', 'perfilamiento', 'Rechaza'], ['desfavorable', 'seleccion', 'Desfavorable']]) {
    const m = fila.querySelector(`[data-campo=${motivo}]`);
    if (m) m.hidden = fila.querySelector(`[data-campo=${campo}]`).value !== valor;
  }
  // Quien no asistió no continúa en la selección.
  const asistencia = fila.querySelector('[data-campo=asistencia]');
  if (asistencia) fila.querySelector('[data-campo=seleccion]').disabled = asistencia.value === 'No asiste';
}
document.querySelectorAll('[data-rapido]').forEach(mostrarMotivos);
document.addEventListener('change', async ev => {
  const el = ev.target, fila = el.closest('[data-rapido]');
  if (!fila || !el.dataset.campo) return;
  // Al escribir una fecha el navegador avisa también con el año a medias.
  if (el.type === 'date' && el.value && el.value < '1990') return;
  const datos = new FormData();
  datos.set('csrf', document.body.dataset.csrf);
  datos.set('campo', el.dataset.campo);
  datos.set('valor', el.value);
  datos.set('previo', el.dataset.previo);
  const controles = fila.querySelectorAll('[data-campo]');
  controles.forEach(c => { c.disabled = true; });
  try {
    const r = await fetch(fila.dataset.rapido, {method: 'POST', body: datos});
    const tipo = r.headers.get('Content-Type') || '';
    if (!tipo.includes('json')) throw new Error('No se guardó. Actualiza la página y vuelve a intentarlo.');
    const j = await r.json();
    if (j.error) throw new Error(j.error);
    el.dataset.previo = el.value;
    for (const [k, v] of Object.entries(j.valores)) {
      const c = fila.querySelector(`[data-campo=${k}]`);
      c.value = v;
      c.dataset.previo = v;
    }
    if (j.situacion) fila.querySelector('[data-situacion]').innerHTML = j.situacion;
    if (j.plazo) fila.querySelector('[data-plazo]').innerHTML = j.plazo;
    avisar('Guardado');
  } catch (e) {
    el.value = el.dataset.previo;
    avisar(e instanceof TypeError ? 'No hay conexión con el servidor. No se guardó.' : e.message, true);
  }
  controles.forEach(c => { c.disabled = false; });
  mostrarMotivos(fila);
  el.focus();
});

// Campos que solo aplican según otro: data-si="campo=valor"
document.querySelectorAll('[data-si]').forEach(l => {
  const [campo, valor] = l.dataset.si.split('='), origen = l.closest('form').elements[campo];
  const ver = () => { l.hidden = origen.value !== valor && !l.querySelector('input').value; };
  origen.addEventListener('change', ver);
  ver();
});

// En la ficha del candidato, «No asiste» cierra la selección
const asiste = document.querySelector('main form [name=asistencia]');
if (asiste) {
  const sel = asiste.form.elements.seleccion;
  const ver = () => {
    sel.disabled = asiste.value === 'No asiste';
    if (sel.disabled && sel.value) { sel.value = ''; sel.dispatchEvent(new Event('change')); }
  };
  asiste.addEventListener('change', ver);
  ver();
}

// Cuenta regresiva hasta el próximo plazo. Parte de los segundos que da el servidor, no del reloj del equipo.
document.querySelectorAll('[data-segundos]').forEach(p => {
  const fin = performance.now() + p.dataset.segundos * 1000, dos = n => String(n).padStart(2, '0');
  const ver = () => {
    const s = Math.max(0, Math.round((fin - performance.now()) / 1000)), d = Math.floor(s / 86400);
    p.querySelector('[data-tiempo]').textContent = `${d} ${d === 1 ? 'día' : 'días'} ${dos(Math.floor(s / 3600) % 24)}:${dos(Math.floor(s / 60) % 60)}:${dos(s % 60)}`;
  };
  ver();
  setInterval(ver, 1000);
});

// «Volver» regresa a la lista con los filtros que tenía
if (document.querySelector('.filtros')) sessionStorage.setItem('lista:' + location.pathname, location.href);
document.querySelectorAll('[data-volver]').forEach(a => {
  a.href = sessionStorage.getItem('lista:' + new URL(a.href).pathname) || a.href;
});

// La tecla «/» lleva al buscador
const buscador = document.querySelector('.buscador input');
document.addEventListener('keydown', e => {
  if (e.key === '/' && buscador && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) {
    e.preventDefault();
    buscador.focus();
  }
});

// Menú lateral en pantallas pequeñas
const abrir = document.querySelector('.abrir');
function menu(ver) {
  document.body.classList.toggle('con-menu', ver);
  abrir.setAttribute('aria-expanded', document.body.classList.contains('con-menu'));
}
document.querySelectorAll('[data-menu]').forEach(b => b.addEventListener('click', () => menu()));
document.addEventListener('keydown', e => { if (e.key === 'Escape' && abrir) menu(false); });

document.querySelectorAll('[data-ojo]').forEach(b => b.addEventListener('click', () => {
  const c = b.previousElementSibling, ver = c.type === 'password';
  c.type = ver ? 'text' : 'password';
  b.setAttribute('aria-pressed', ver);
}));

// En pantallas angostas cada fila se ve como una tarjeta con el nombre de cada dato
document.querySelectorAll('.desliza table:not(.mensual)').forEach(t => {
  const titulos = [...t.querySelectorAll('th')].map(h => h.textContent.trim());
  if ([...t.rows].slice(1).some(f => f.cells.length !== titulos.length && f.cells.length !== 1)) return;
  t.classList.add('tarjetas');
  [...t.rows].slice(1).forEach(f => [...f.cells].forEach((c, i) => { if (f.cells.length > 1 && i) c.dataset.titulo = titulos[i]; }));
});

// Instalación en el dispositivo
const instalada = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
const esIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const oferta = document.getElementById('oferta');
let invitacion;
if ('serviceWorker' in navigator && isSecureContext) navigator.serviceWorker.register('/sw.js').catch(() => {});
function recordado(valor) {
  try {
    if (valor) localStorage.setItem('oferta', valor);
    return localStorage.getItem('oferta');
  } catch { return null; }
}
async function instalar() {
  if (!invitacion) { location.href = '/instalar'; return; }
  invitacion.prompt();
  const r = await invitacion.userChoice;
  invitacion = null;
  if (r.outcome === 'accepted') recordado('instalada');
  if (oferta) oferta.hidden = true;
}
if (instalada) document.querySelectorAll('[data-instalar]').forEach(a => { a.hidden = true; });
if (oferta && !instalada && !recordado()) oferta.hidden = false;
addEventListener('beforeinstallprompt', e => {
  e.preventDefault();
  invitacion = e;
  const listo = document.getElementById('listo');
  if (listo) listo.hidden = false;
});
addEventListener('appinstalled', () => recordado('instalada'));
document.querySelectorAll('#oferta-si, #instalar-ya').forEach(b => b.addEventListener('click', instalar));
document.querySelectorAll('#oferta-no').forEach(b => b.addEventListener('click', () => { recordado('no'); oferta.hidden = true; }));
document.querySelectorAll('[data-instalar]').forEach(a => a.addEventListener('click', e => { if (invitacion) { e.preventDefault(); instalar(); } }));
const tipo = esIOS ? 'ios' : /Android/.test(navigator.userAgent) ? 'android' : /Mac/.test(navigator.platform) ? 'mac' : 'windows';
document.querySelectorAll(`[data-equipo=${tipo}]`).forEach(d => { d.open = true; });
