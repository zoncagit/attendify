import CONFIG from './config.js';

const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

/** Make text safe to put in HTML. Use it for everything that isn't a constant. */
export const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ESCAPES[c]);

const pageName = () => window.location.pathname.split('/').pop() || 'dashboard.html';

const utils = {
  setAuthToken: (token) => localStorage.setItem(CONFIG.TOKEN_KEY, token),
  getAuthToken: () => localStorage.getItem(CONFIG.TOKEN_KEY),
  removeAuthToken: () => localStorage.removeItem(CONFIG.TOKEN_KEY),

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
      throw new Error('Could not reach the server. Please check your connection.');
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

  showNotification(message, type = 'success', duration = 5000) {
    let container = document.querySelector('.notification-container');
    if (!container) {
      container = document.createElement('div');
      container.className = 'notification-container';
      document.body.appendChild(container);
    }
    const icons = { success: 'check-circle', error: 'exclamation-circle', warning: 'exclamation-triangle' };
    const notification = document.createElement('div');
    notification.className = `notification ${type}`;
    notification.setAttribute('role', type === 'error' ? 'alert' : 'status');
    notification.innerHTML = `
      <i class="fas fa-${icons[type] || 'info-circle'}"></i>
      <span class="notification-text">${esc(message)}</span>
      <button class="notification-close" aria-label="Close notification"><i class="fas fa-times"></i></button>`;
    container.appendChild(notification);
    requestAnimationFrame(() => notification.classList.add('show'));

    const remove = () => {
      notification.classList.remove('show');
      setTimeout(() => notification.remove(), 300);
    };
    notification.querySelector('button').addEventListener('click', remove);
    setTimeout(remove, duration);
  },

  showError(error) {
    // After a 401 the page is already on its way to the login screen.
    if (error.status !== 401) this.showNotification(error.message, 'error');
  },

  async copy(text) {
    try {
      await navigator.clipboard.writeText(text);
      this.showNotification('Copied to clipboard', 'success', 2000);
    } catch {
      this.showNotification(`Could not copy. The code is ${text}`, 'warning');
    }
  },

  validateEmail: (email) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email),
};

export default utils;

export function openModal(id) {
  const modal = document.getElementById(id);
  modal.closest('.modal-overlay').classList.add('active');
  modal.classList.add('active');
  modal.querySelector('input')?.focus();
}

export function closeModals() {
  document.querySelectorAll('.modal-overlay, .modal').forEach((el) => el.classList.remove('active'));
}

/** Close modals with [data-close] buttons, a click outside, or Escape. */
export function setupModals() {
  document.addEventListener('click', (e) => {
    if (e.target.closest('[data-close]') || e.target.classList.contains('modal-overlay')) closeModals();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeModals();
  });
}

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
