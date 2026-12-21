/* Study state: include this script on each page. Study.open() opens settings. */
(() => {
  'use strict';
  if (window.Study) return;
  const remoteAvailable = /^https?:$/.test(location.protocol);
  const memory = new Map();
  let dbPromise, current = null, syncing = null, timer = null, message = '';
  const authKey = 'study-stage2-session';
  try { current = JSON.parse(localStorage.getItem(authKey) || 'null'); } catch (_) {}
  if (!current || typeof current.username !== 'string' || typeof current.token !== 'string') current = null;
  function db() {
    if (!dbPromise) dbPromise = new Promise(resolve => {
      try {
        const req = indexedDB.open('study-stage2', 1);
        req.onupgradeneeded = () => req.result.createObjectStore('states');
        req.onsuccess = () => resolve(req.result);
        req.onerror = req.onblocked = () => resolve(null);
      } catch (_) { resolve(null); }
    });
    return dbPromise;
  }
  async function read(namespace) {
    const database = await db();
    if (!database) return structuredClone(memory.get(namespace) || {});
    return new Promise(resolve => {
      const tx = database.transaction('states', 'readonly');
      const req = tx.objectStore('states').get(namespace);
      req.onsuccess = () => resolve(req.result || {});
      req.onerror = () => resolve({});
    });
  }
  async function mutate(namespace, change) {
    const database = await db();
    if (!database) { const v = memory.get(namespace) || {}; change(v); memory.set(namespace, v); return; }
    return new Promise((resolve, reject) => {
      const tx = database.transaction('states', 'readwrite');
      const store = tx.objectStore('states');
      const req = store.get(namespace);
      req.onsuccess = () => { const value = req.result || {}; change(value); store.put(value, namespace); };
      tx.oncomplete = resolve;
      tx.onerror = tx.onabort = () => reject(tx.error || new Error('本地保存失败'));
    });
  }
  const namespace = user => user ? 'user:' + user.username : 'guest';
  function clean(items) {
    const result = Object.create(null);
    if (!items || typeof items !== 'object' || Array.isArray(items)) return result;
    for (const [key, item] of Object.entries(items)) {
      if (!item || typeof item !== 'object' || !Number.isFinite(item.updatedAt) || typeof item.deleted !== 'boolean') continue;
      result[key] = { value: item.deleted ? null : item.value, updatedAt: item.updatedAt, deleted: item.deleted };
    }
    return result;
  }
  function merge(a, b) {
    const result = clean(a);
    for (const [key, item] of Object.entries(clean(b))) {
      if (!Object.hasOwn(result, key) || item.updatedAt > result[key].updatedAt) result[key] = item;
    }
    return result;
  }
  async function api(path, options = {}, session = current) {
    if (!remoteAvailable || !navigator.onLine) throw new Error('当前离线，本机数据已保留');
    const headers = { 'Content-Type': 'application/json' };
    if (session) headers.Authorization = 'Bearer ' + session.token;
    const res = await fetch(path, { ...options, headers, cache: 'no-store' });
    let data = {}; try { data = await res.json(); } catch (_) {}
    if (!res.ok) { const err = new Error(res.status === 409 ? '同步冲突' : (data.error || `请求失败 (${res.status})`)); err.status = res.status; err.data = data; throw err; }
    return data;
  }
  function schedule() {
    if (!current || !remoteAvailable) return;
    clearTimeout(timer); timer = setTimeout(() => sync().catch(() => {}), 1000);
  }
  async function sync() {
    if (syncing) return syncing;
    const session = current;
    if (!session) throw new Error('请先登录');
    syncing = (async () => {
      let remote = await api('/api/state', {}, session);
      for (let attempt = 0; attempt < 5; attempt++) {
        const local = await read(namespace(session));
        const items = merge(remote.items, local);
        try {
          const saved = await api('/api/state', { method: 'PUT', body: JSON.stringify({ revision: remote.revision, items }) }, session);
          await mutate(namespace(session), state => { for (const [k, v] of Object.entries(merge(items, state))) Object.defineProperty(state, k, { value: v, enumerable: true, configurable: true, writable: true }); });
          message = '同步成功';
          // A write during the request is retained locally and sent on the next pass.
          if (JSON.stringify(clean(await read(namespace(session)))) !== JSON.stringify(clean(items))) schedule();
          return saved;
        } catch (err) {
          if (err.status !== 409) throw err;
          remote = err.data;
        }
      }
      throw new Error('同步冲突次数过多，请重试');
    })();
    try { return await syncing; } catch (err) { message = err.message; throw err; } finally { syncing = null; }
  }
  async function authenticate(path, username, password) {
    const data = await api(path, { method: 'POST', body: JSON.stringify({ username, password }) }, null);
    if (typeof data.token !== 'string' || typeof data.username !== 'string') throw new Error('服务器返回的登录信息无效');
    const session = { token: data.token, username: data.username };
    const guest = await read('guest');
    await mutate(namespace(session), state => { for (const [k, v] of Object.entries(merge(state, guest))) Object.defineProperty(state, k, { value: v, enumerable: true, configurable: true, writable: true }); });
    current = session;
    try { localStorage.setItem(authKey, JSON.stringify(session)); } catch (_) {}
    window.dispatchEvent(new Event('study-scope-change'));
    try { await sync(); window.dispatchEvent(new Event('study-scope-change')); } catch (_) { /* Account data remains local. */ }
  }
  function el(tag, attrs = {}, text = '') {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (text) node.textContent = text;
    return node;
  }
  function open() {
    const existing = document.getElementById('study-settings'); if (existing) { existing.focus(); return; }
    const shade = el('div', { id: 'study-settings', role: 'dialog', 'aria-modal': 'true', 'aria-label': '学习状态设置', tabindex: '-1' });
    shade.style.cssText = 'position:fixed;inset:0;background:#0008;z-index:2147483647;display:flex;align-items:center;justify-content:center;padding:16px;box-sizing:border-box';
    const box = el('div'); box.style.cssText = 'background:white;color:#172b2c;border-radius:12px;padding:22px;max-width:460px;width:100%;max-height:90vh;overflow:auto;font:15px/1.6 sans-serif;box-shadow:0 8px 40px #0004'; shade.append(box);
    function draw() {
      box.replaceChildren();
      const heading = el('h2', {}, '学习状态'); heading.style.cssText = 'margin:0;color:#166970'; box.append(heading);
      box.append(el('p', {}, current ? `当前账户：${current.username}` : '当前为本机游客'));
      box.append(el('p', {}, '学习记录自动保存在此浏览器。登录后会合并本机游客记录，并在联网时自动同步；也可手动同步。导出文件可用于备份或迁移。删除记录会同步到其他设备。'));
      if (!remoteAvailable) box.append(el('p', {}, '当前以本地文件打开，仅支持本机保存及导入导出。'));
      const status = el('p', { role: 'status' }, message); box.append(status);
      const buttons = el('div'); buttons.style.cssText = 'display:flex;flex-wrap:wrap;gap:8px'; box.append(buttons);
      function button(label, fn) { const b = el('button', { type: 'button' }, label); b.style.cssText = 'background:#166970;color:white;border:0;border-radius:5px;padding:8px 12px;cursor:pointer'; b.onclick = fn; buttons.append(b); return b; }
      function report(err) { message = err.message || String(err); status.textContent = message; }
      if (!current && remoteAvailable) {
        const user = el('input', { placeholder: '用户名', autocomplete: 'username', 'aria-label': '用户名' });
        const pass = el('input', { placeholder: '密码', type: 'password', autocomplete: 'current-password', 'aria-label': '密码' });
        for (const input of [user, pass]) { input.style.cssText = 'display:block;box-sizing:border-box;width:100%;padding:8px;margin:8px 0;border:1px solid #aaa;border-radius:4px'; box.insertBefore(input, buttons); }
        for (const [label, path] of [['登录','/api/login'],['注册','/api/register']]) button(label, async () => { if (!user.value || !pass.value) return report(new Error('请输入用户名和密码')); try { await authenticate(path, user.value, pass.value); draw(); } catch (err) { report(err); } });
      }
      if (current) {
        button('立即同步', async () => { try { await sync(); window.dispatchEvent(new Event('study-scope-change')); status.textContent = message; } catch (err) { report(err); } });
        button('退出登录', () => { clearTimeout(timer); current = null; try { localStorage.removeItem(authKey); } catch (_) {} message = '已切换到本机游客'; window.dispatchEvent(new Event('study-scope-change')); draw(); });
      }
      button('导出备份', async () => { try { const items = await read(namespace(current)); const blob = new Blob([JSON.stringify({ version: 1, items }, null, 2)], { type: 'application/json' }); const url = URL.createObjectURL(blob); const link = el('a', { href: url, download: 'study-backup.json' }); link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); } catch (err) { report(err); } });
      const upload = el('input', { type: 'file', accept: 'application/json,.json', 'aria-label': '选择备份文件' }); upload.hidden = true; box.append(upload);
      button('导入备份', () => upload.click());
      upload.onchange = async () => { try { const parsed = JSON.parse(await upload.files[0].text()); if (!parsed || !parsed.items || typeof parsed.items !== 'object' || Array.isArray(parsed.items)) throw new Error('备份格式无效'); const imported = clean(parsed.items); if (Object.keys(imported).length !== Object.keys(parsed.items).length) throw new Error('备份记录格式无效'); await mutate(namespace(current), state => { for (const [k, v] of Object.entries(merge(state, imported))) Object.defineProperty(state, k, { value: v, enumerable: true, configurable: true, writable: true }); }); schedule(); message = '已按时间合并导入'; window.dispatchEvent(new Event('study-scope-change')); status.textContent = message; } catch (err) { report(err); } finally { upload.value = ''; } };
      button('关闭', () => shade.remove());
    }
    shade.addEventListener('keydown', event => { if (event.key === 'Escape') shade.remove(); });
    shade.addEventListener('click', event => { if (event.target === shade) shade.remove(); });
    draw(); document.body.append(shade); shade.focus();
  }
  window.Study = {
    async get(key) { const state = await read(namespace(current)); const item = state[String(key)]; return item && !item.deleted ? item.value : undefined; },
    async set(key, value) {
      key = String(key); const session = current; const deleted = value === undefined;
      if (!deleted) { const encoded = JSON.stringify(value); if (encoded === undefined) throw new TypeError('值必须可 JSON 序列化'); value = JSON.parse(encoded); }
      await mutate(namespace(session), state => { const previous = state[key]; Object.defineProperty(state, key, { value: { value: deleted ? null : value, updatedAt: Math.max(Date.now(), (previous?.updatedAt || 0) + 1), deleted }, enumerable: true, configurable: true, writable: true }); });
      if (session && current === session) schedule();
    },
    async entries(prefix = "") { const state = await read(namespace(current)); const result = Object.create(null); for (const [key, item] of Object.entries(state)) if (key.startsWith(String(prefix)) && item && !item.deleted) result[key] = item.value; return result; },
    open, sync
  };
  window.addEventListener('online', () => { if (current) schedule(); });
  if (current && remoteAvailable) schedule();
})();


