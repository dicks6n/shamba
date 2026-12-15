/* Connects the land page to this server. The page was written for the claude.ai runtime
   (window.claude.use('db' | 'assets' | 'user')); this gives it the same small API, backed by /api/. */
(function () {
  if (window.claude) return;
  const csrf = () => (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1] || '';
  async function api(url, opt) {
    opt = opt || {};
    const headers = { Accept: 'application/json', 'X-CSRFToken': csrf() };
    if (opt.body && !(opt.body instanceof FormData)) headers['Content-Type'] = 'application/json';
    const r = await fetch(url, { credentials: 'same-origin', ...opt, headers });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) {
      const e = new Error(d.error || 'Could not reach the server.');
      e.code = r.status === 403 ? 'invalid_argument' : r.status === 413 ? 'resource_exhausted' : 'unavailable';
      throw e;
    }
    return d;
  }

  // Listeners re-read their data after every change, and every 30 seconds while the tab is open.
  const listeners = new Set();
  function listen(run) {
    const l = { run };
    listeners.add(l);
    run();
    return () => listeners.delete(l);
  }
  const refresh = () => listeners.forEach(l => l.run());
  setInterval(() => { if (!document.hidden) refresh(); }, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });

  const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(20)),
    b => 'abcdefghijklmnopqrstuvwxyz0123456789'[b % 36]).join('');
  const url = (c, id) => '/api/db/' + encodeURIComponent(c) + (id ? '/' + encodeURIComponent(id) : '');

  function doc(path) {
    const [c, id] = String(path).split('/');
    const write = async (method, data) => {
      await api(url(c, id), { method, body: data === undefined ? undefined : JSON.stringify(data) });
      refresh();
    };
    return {
      id, path: c + '/' + id,
      set: d => write('PUT', d),
      update: d => write('PATCH', d),
      delete: () => write('DELETE'),
      async get() { const d = await api(url(c, id)); return { id, exists: d.exists, data: () => d.data }; },
      onSnapshot(ok, err) {
        return listen(() => api(url(c, id))
          .then(d => ok({ id, exists: d.exists, metadata: { fromCache: false }, data: () => d.data }))
          .catch(e => err && err(e)));
      },
    };
  }
  function collection(c) {
    return {
      doc: id => doc(c + '/' + (id || newId())),
      onSnapshot(ok, err) {
        return listen(() => api(url(c))
          .then(d => ok({
            metadata: { fromCache: false }, size: d.docs.length, empty: !d.docs.length,
            docs: d.docs.map(x => ({ id: x.id, exists: true, data: () => x.data })),
          }))
          .catch(e => err && err(e)));
      },
    };
  }

  let who = null;
  const me = () => (who = who || api('/api/me').catch(() => ({ staff: false })));
  const services = {
    db: { collection, doc },
    assets: {
      async upload(blob) {
        const f = new FormData();
        f.append('file', blob, blob.name || 'photo');
        return api('/api/assets', { method: 'POST', body: f });
      },
    },
    user: {
      async can() { return (await me()).staff; },
      async canEdit() { return (await me()).staff; },
    },
  };
  window.claude = { use: async name => services[name] || null };

  // Accounts for sellers and buyers: a Log in / My account button, and the sell and booking
  // buttons open the account pages. The team keeps the page's own tools.
  const go = url => { location.href = url; };
  const ACCOUNT_LINKS = {
    '#postBtn': '/account/sell/', '#sellBtn': '/account/sell/land/', '#bPost': '/account/sell/',
    '#farmerBtn': '/account/sell/produce/', '#kBook': '/account/visit/verify/',
  };
  let WHO = null;                       // known before anyone can click: fetched as the page loads
  me().then(w => { WHO = w; });
  document.addEventListener('click', e => {
    if (WHO && WHO.staff) return;
    for (const sel in ACCOUNT_LINKS) {
      if (e.target.closest(sel)) { e.preventDefault(); e.stopImmediatePropagation(); go(ACCOUNT_LINKS[sel]); return; }
    }
    const book = e.target.closest('[data-book]');
    if (book) { e.preventDefault(); e.stopImmediatePropagation(); go('/account/visit/' + encodeURIComponent(book.dataset.book) + '/'); }
  }, true);
  function accountButton() {
    const post = document.getElementById('postBtn');
    if (!post || document.getElementById('accountBtn')) return;
    me().then(who => {
      if (who.staff) return;
      const a = document.createElement('a');
      a.id = 'accountBtn';
      a.className = 'btn ghost';
      a.style.cssText = 'color:#fff;min-height:40px;padding:6px 14px';
      a.href = who.member ? '/account/' : '/account/login/';
      a.textContent = who.member ? 'My account' : 'Log in';
      post.before(a);
      post.textContent = 'Sell with us';
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', accountButton);
  else accountButton();
})();
