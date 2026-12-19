// Solar Living — small progressive-enhancement layer (no dependencies)
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = document.documentElement;
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // header state + mobile nav
  const onScroll = () => root.classList.toggle('scrolled', scrollY > 24);
  addEventListener('scroll', onScroll, { passive: true }); onScroll();
  const burger = $('.burger');
  burger?.addEventListener('click', () => burger.setAttribute('aria-expanded', root.classList.toggle('nav-open')));
  addEventListener('keydown', e => { if (e.key === 'Escape') { root.classList.remove('nav-open'); burger?.setAttribute('aria-expanded', false); } });

  // reveal on scroll, staggered among siblings that appear together
  const sel = '[data-reveal],.prose>:not(.gallery,.terms,.plist,.cats,.tools,.pdp,.contact),.gallery>*,.cards>*,.terms>*,.plist>*,.cats>*,.tiles>*,.points>*,.stats>*,.awards>*';
  const io = new IntersectionObserver(entries => {
    entries.filter(e => e.isIntersecting).forEach((e, i) => {
      e.target.style.setProperty('--i', Math.min(i, 8));
      e.target.classList.add('in');
      e.target.addEventListener('transitionend', () => e.target.classList.add('done'), { once: true });
      io.unobserve(e.target);
      if (e.target.matches('.stats>*')) count($('[data-count]', e.target));
    });
  }, { rootMargin: '0px 0px -8% 0px' });
  const watch = (r = document) => $$(sel, r).forEach(el => io.observe(el));
  watch();

  // animated counters
  function count(el) {
    if (!el) return;
    const end = +el.dataset.count, suffix = el.dataset.suffix || '', t0 = performance.now(), dur = 1600;
    if (calm) return;
    const tick = now => {
      const p = Math.min((now - t0) / dur, 1), v = Math.round(end * (1 - Math.pow(1 - p, 4)));
      el.textContent = v.toLocaleString('en-US') + suffix;
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  // hero collage parallax
  const collage = $('.collage');
  if (collage && !calm && matchMedia('(pointer: fine)').matches) {
    addEventListener('pointermove', e => {
      const x = e.clientX / innerWidth - .5, y = e.clientY / innerHeight - .5;
      $$('figure', collage).forEach((f, i) => { const d = (i + 1) * 9; f.style.setProperty('--px', `${-x * d}px`); f.style.setProperty('--py', `${-y * d}px`); });
    }, { passive: true });
  }

  // lightbox for galleries
  const shots = $$('a[data-lightbox]');
  if (shots.length) {
    const dlg = document.createElement('dialog');
    dlg.className = 'lightbox';
    dlg.innerHTML = '<img alt=""><p><strong></strong><span></span></p><button class="lb-x" aria-label="Close">×</button><button class="lb-p" aria-label="Previous photo">‹</button><button class="lb-n" aria-label="Next photo">›</button>';
    document.body.append(dlg);
    let cur = 0;
    const show = i => {
      cur = (i + shots.length) % shots.length;
      const a = shots[cur], img = $('img', dlg);
      img.style.animation = 'none'; img.offsetWidth; img.style.animation = '';
      img.src = a.href; img.alt = a.dataset.title || '';
      $('strong', dlg).textContent = a.dataset.title || ''; $('span', dlg).textContent = a.dataset.desc || '';
      $('.lb-p', dlg).hidden = $('.lb-n', dlg).hidden = shots.length < 2;
      if (!dlg.open) dlg.showModal();
    };
    shots.forEach((a, i) => a.addEventListener('click', e => { e.preventDefault(); show(i); }));
    $('.lb-x', dlg).onclick = () => dlg.close();
    $('.lb-p', dlg).onclick = () => show(cur - 1);
    $('.lb-n', dlg).onclick = () => show(cur + 1);
    dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener('keydown', e => { if (e.key === 'ArrowLeft') show(cur - 1); if (e.key === 'ArrowRight') show(cur + 1); });
    // old /showphoto.asp?photo=N links land on #photo-N
    const hit = /^#photo-\d+$/.test(location.hash) && $(location.hash + ' a[data-lightbox]');
    if (hit) show(shots.indexOf(hit));
  }

  // solar dictionary: search + category filter (old ?dict= links arrive as #dhw/#pool/#pv)
  const terms = $$('.term');
  if (terms.length) {
    const q = $('#dict-q'), btns = $$('.filter'), note = $('.results-note');
    let cat = ['dhw', 'pool', 'pv'].includes(location.hash.slice(1)) ? location.hash.slice(1) : '';
    const apply = () => {
      const s = q.value.trim().toLowerCase(); let n = 0;
      terms.forEach(t => { const ok = (!cat || t.dataset.cats.includes(cat)) && (!s || t.textContent.toLowerCase().includes(s)); t.hidden = !ok; n += ok; });
      btns.forEach(b => b.setAttribute('aria-pressed', b.dataset.cat === cat));
      note.textContent = `${n} term${n === 1 ? '' : 's'}`;
    };
    q.addEventListener('input', apply);
    btns.forEach(b => b.addEventListener('click', () => { cat = b.dataset.cat; apply(); }));
    apply();
  }

  // component catalog search (index loaded on first use)
  const cq = $('#cat-q');
  if (cq) {
    const out = $('#cat-results'), cats = $('#cat-browse'), note = $('.results-note');
    let data;
    const esc = s => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    const run = async () => {
      const words = cq.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
      if (!words.length) { out.innerHTML = ''; cats.hidden = false; note.textContent = ''; return; }
      data ??= await (await fetch('/components/search.json')).json();
      const hits = data.filter(p => words.every(w => p.t.includes(w)));
      cats.hidden = true;
      note.textContent = `${hits.length} part${hits.length === 1 ? '' : 's'} found` + (hits.length > 60 ? ' — showing the first 60' : '');
      out.innerHTML = hits.slice(0, 60).map(p => `<a class="prod in done" href="${p.u}"><img src="${esc(p.i)}" alt="" loading="lazy" width="70" height="70"><div><span class="sku">${esc(p.s)}</span><h3>${esc(p.n)}</h3><p>${esc(p.c)}</p></div><div class="price">${p.p || 'Call for price'}</div></a>`).join('');
    };
    cq.addEventListener('input', run);
    const pre = new URLSearchParams(location.search).get('q');
    if (pre) { cq.value = pre; run(); }
  }

  // contact form: /contact/?interest=finance pre-selects an interest
  const interest = new URLSearchParams(location.search).get('interest');
  if (interest) $(`.form [data-interest~="${CSS.escape(interest)}"]`)?.setAttribute('checked', '');
})();
