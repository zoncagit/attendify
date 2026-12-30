// Log in, sign up, and forgotten passwords. Each page has one of these forms.
import utils, { byId, onSubmit, runAction } from './utils.js';

const post = (path, body) => utils.api(`/auth/${path}`, { method: 'POST', auth: false, body });

function when(id, setup) {
  const form = byId(id);
  if (form) setup(form);
}

when('loginForm', (form) => onSubmit(form, async ({ email, password }) => {
  // The login endpoint expects OAuth2 form fields.
  const reply = await post('login', new URLSearchParams({ username: email.value, password: password.value }));
  utils.setAuthToken(reply.access_token);
  window.location.href = utils.nextPage();
}));

when('signupForm', (form) => {
  let email;
  onSubmit(form, async (f) => {
    email = f.email.value.trim();
    const reply = await post('signup', { name: f.name.value, prenom: f.prenom.value, email, password: f.password.value });
    if (reply.access_token) { // no email code needed on this site
      utils.setAuthToken(reply.access_token);
      window.location.href = 'face-setup.html';
      return;
    }
    form.hidden = true;
    byId('signupIntro').textContent = `We sent a 6-digit code to ${email}.`;
    byId('verifyForm').hidden = false;
    byId('code').focus();
  });
  onSubmit(byId('verifyForm'), async ({ code }) => {
    const reply = await post('verify', { email, verification_code: code.value.trim() });
    utils.setAuthToken(reply.access_token);
    window.location.href = 'face-setup.html';
  });
  byId('resend').addEventListener('click', (e) => runAction(e.currentTarget, async () => {
    await post('resend-verification', { email });
    utils.notify('We sent a new code. The old one no longer works.');
  }));
});

when('forgotForm', (form) => onSubmit(form, async ({ email }) => {
  const reply = await post('request-password-reset', { email: email.value.trim() });
  form.hidden = true;
  byId('sent').textContent = reply.message;
  byId('sent').hidden = false;
}));

when('resetForm', (form) => {
  const token = new URLSearchParams(window.location.search).get('token');
  form.hidden = !token;
  byId('noToken').hidden = Boolean(token);
  onSubmit(form, async ({ password }) => {
    await post('reset-password', { token, new_password: password.value });
    form.hidden = true;
    byId('done').hidden = false;
  });
});
