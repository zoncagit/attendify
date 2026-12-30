import CONFIG from './config.js';

const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

/** Make text safe to put in HTML. Use it for everything that isn't a constant. */
export const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ESCAPES[c]);

const MEMORY = 'attendify:';
const changes = {}; // how often each path was remembered on this page

const pageName = () => window.location.pathname.split('/').pop() || 'dashboard.html';

const utils = {
  setAuthToken(token) {
    this.forget();
    localStorage.setItem(CONFIG.TOKEN_KEY, token);
  },
  getAuthToken: () => localStorage.getItem(CONFIG.TOKEN_KEY),
  removeAuthToken() {
    this.forget();
    localStorage.removeItem(CONFIG.TOKEN_KEY);
  },

  /** Go to the login page, and come back here afterwards. */
  goToLogin() {
    this.removeAuthToken();
    const here = pageName() + window.location.search + window.location.hash;
    window.location.replace(`login.html?next=${encodeURIComponent(here)}`);
  },

  /** Where to go after logging in. Only pages of this site are accepted. */
  nextPage() {
    const next = new URLSearchParams(window.location.search).get('next') || '';
    return /^[\w-]+\.html([?#].*)?$/.test(next) ? next : 'dashboard.html';
  },

  /** For pages that need an account. Returns false if the visitor was sent to log in. */
  requireLogin() {
    if (this.getAuthToken()) return true;
    this.goToLogin();
    return false;
  },

  logout() {
    this.removeAuthToken();
    window.location.href = 'login.html';
  },

  /**
   * Call the API. Returns the reply, or throws an Error with a message to show.
   * `body` is sent as JSON, or as it is if it is a URLSearchParams.
   */
  async api(path, { method = 'GET', body, auth = true, raw = false } = {}) {
    const headers = {};
    if (auth) headers.Authorization = `Bearer ${this.getAuthToken()}`;
    if (body && !(body instanceof URLSearchParams)) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(body);
    }

    let response;
    try {
      response = await fetch(`${CONFIG.API_URL}/api/v1${path}`, { method, headers, body });
    } catch {
      throw new Error(`Could not reach the server at ${CONFIG.API_URL || window.location.origin}. Is it running?`);
    }
    if (response.ok) {
      if (raw) return response;
      return response.status === 204 ? null : response.json();
    }

    if (response.status === 401 && auth) this.goToLogin();
    const detail = (await response.json().catch(() => null))?.detail;
    // Validation errors come as a list.
    const message = Array.isArray(detail) ? detail[0]?.msg?.replace(/^Value error, /, '') : detail;
    const error = new Error(message || 'Something went wrong. Please try again.');
    error.status = response.status;
    throw error;
  },

  // Replies are remembered until the tab is closed or someone logs out, so that
  // pages can show something at once while they ask for the latest.
  recall(path) {
    try {
      return JSON.parse(sessionStorage.getItem(MEMORY + path));
    } catch {
      return null;
    }
  },
  remember(path, data) {
    changes[path] = (changes[path] || 0) + 1;
    try {
      sessionStorage.setItem(MEMORY + path, JSON.stringify(data));
    } catch { /* full or blocked: pages just wait for the server */ }
  },
  /** Forget everything that starts with this path. */
  forget(prefix = '') {
    try {
      Object.keys(sessionStorage).filter((k) => k.startsWith(MEMORY + prefix)).forEach((k) => sessionStorage.removeItem(k));
    } catch { /* blocked: there is nothing to forget */ }
  },

  /** Get data and show it with render(data): first what is remembered, then what changed. */
  async load(path, render, { fresh = false } = {}) {
    const known = fresh ? null : this.recall(path);
    if (known) render(known);
    const before = changes[path];
    const data = await this.api(path);
    // Something newer was shown while this was on its way.
    if (changes[path] !== before) return;
    this.remember(path, data);
    if (JSON.stringify(data) !== JSON.stringify(known)) render(data);
  },

  /** Get data for a page that will probably be opened next. */
  async prefetch(path) {
    if (this.recall(path)) return;
    await this.api(path).then((data) => this.remember(path, data)).catch(() => {});
  },

  /** Show a short message in the corner of the page. */
  notify(message, failed = false) {
    let list = document.getElementById('messages');
    if (!list) {
      list = document.createElement('div');
      list.id = 'messages';
      list.setAttribute('role', 'status');
      document.body.appendChild(list);
    }
    const item = document.createElement('p');
    item.textContent = message;
    item.classList.toggle('failed', failed);
    list.appendChild(item);
    setTimeout(() => item.remove(), 5000);
  },

  showError(error) {
    // After a 401 the page is already on its way to the login screen.
    if (error.status !== 401) this.notify(error.message, true);
  },

  async copy(text) {
    try {
      await navigator.clipboard.writeText(text);
      this.notify(`Copied ${text}`);
    } catch {
      this.notify(`Your browser blocked copying. The code is ${text}`, true);
    }
  },
};

export default utils;

export const byId = (id) => document.getElementById(id);

/** Run an action from a button: block double clicks and show errors. */
export async function runAction(button, action) {
  button.disabled = true;
  try {
    await action();
  } catch (error) {
    utils.showError(error);
  } finally {
    button.disabled = false;
  }
}

/** Handle a form with an async action. Errors are shown in its [data-error] element. */
export function onSubmit(form, action) {
  const errorBox = form.querySelector('[data-error]');
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const button = e.submitter ?? form.querySelector('button:not([type="button"])');
    errorBox.hidden = true;
    button.disabled = true;
    try {
      await action(form.elements);
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
    } finally {
      button.disabled = false;
    }
  });
}

/** The same for a form in a dialog, which closes when the action succeeds. */
export function onDialogSubmit(dialog, action) {
  const form = dialog.querySelector('form');
  onSubmit(form, async (fields) => {
    await action(fields);
    dialog.close();
  });
  dialog.addEventListener('close', () => {
    form.reset();
    form.querySelector('[data-error]').hidden = true;
  });
  dialog.addEventListener('click', (e) => {
    if (e.target === dialog || e.target.closest('[data-close]')) dialog.close();
  });
}

/** Ask before doing something that can't be undone. */
export function confirmAction({ title, text, label }, action) {
  const dialog = document.createElement('dialog');
  dialog.innerHTML = `
    <form class="stack">
      <h2></h2><p></p><p class="error" data-error hidden></p>
      <div class="dialog-actions">
        <button type="button" class="button" data-close>Cancel</button>
        <button class="button danger"></button>
      </div>
    </form>`;
  dialog.querySelector('h2').textContent = title;
  dialog.querySelector('p').textContent = text;
  dialog.querySelector('.danger').textContent = label;
  document.body.appendChild(dialog);
  onDialogSubmit(dialog, action);
  dialog.addEventListener('close', () => dialog.remove());
  dialog.showModal();
}

// See app/sw.js. Only when this app itself serves the pages.
if (!CONFIG.API_URL) navigator.serviceWorker?.register('/sw.js').catch(() => {});
