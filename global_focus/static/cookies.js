// Aviso de cookies: el mapa de Google (cookies de terceros) solo se carga si el visitante lo permite.
(() => {
  const aviso = document.getElementById('cookies');
  const mapa = document.querySelector('iframe[data-src]');
  const tapa = document.getElementById('mapa-tapa');
  let eleccion = null;
  try { eleccion = localStorage.getItem('gf_cookies'); } catch {}
  function aplicar() {
    if (!mapa) return;
    const si = eleccion === 'todas';
    if (si && !mapa.src) mapa.src = mapa.dataset.src;
    if (!si) mapa.removeAttribute('src');
    tapa.hidden = si;
  }
  function elegir(v) {
    eleccion = v;
    try { localStorage.setItem('gf_cookies', v); } catch {}
    aviso.hidden = true; aplicar();
  }
  aviso.hidden = !!eleccion;
  aplicar();
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-acepta]');
    if (b) elegir(b.dataset.acepta);
    if (e.target.closest('[data-cookies]')) aviso.hidden = false;
  });
})();
