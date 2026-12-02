(() => {
  const hero = document.querySelector('.hero');
  const bulb = document.getElementById('bulb');
  const setOn = on => { hero.classList.toggle('on', on); bulb.setAttribute('aria-pressed', on); };
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  // Una sola animación al cargar: el foco se enciende solo.
  setTimeout(() => setOn(true), reduce ? 0 : 700);
  bulb.addEventListener('click', () => setOn(!hero.classList.contains('on')));

  document.getElementById('anio').textContent = new Date().getFullYear();

  // Los botones "Consultar por..." preseleccionan el servicio relacionado.
  const sel = document.getElementById('servicio');
  document.querySelectorAll('[data-servicio]').forEach(a => a.addEventListener('click', () => {
    const msg = document.querySelector('textarea[name=mensaje]');
    if (!msg.value) msg.value = 'Hola, quiero información de marketing para ' + a.dataset.servicio + '.';
  }));

  const form = document.getElementById('form');
  const estado = document.getElementById('estado');
  const show = (t, cls) => { estado.textContent = t; estado.className = cls; };
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const btn = form.querySelector('button');
    btn.disabled = true; show('Enviando...', '');
    try {
      const r = await fetch('/api/contacto', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(Object.fromEntries(new FormData(form)))
      });
      const d = await r.json();
      if (d.ok) { form.reset(); show('Mensaje enviado. Te contactaremos pronto.', 'ok'); }
      else show(d.error || 'No se pudo enviar. Inténtalo de nuevo.', 'err');
    } catch { show('Sin conexión. Revisa tu internet e inténtalo de nuevo.', 'err'); }
    btn.disabled = false;
  });
})();
