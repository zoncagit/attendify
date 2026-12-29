import utils from './utils.js';

// Opened by scanning a teacher's QR code. The token is after the #.
if (utils.requireLogin()) {
  const title = document.getElementById('title');
  const text = document.getElementById('text');
  try {
    const result = await utils.api('/sessions/check-in', {
      method: 'POST',
      body: { token: window.location.hash.slice(1) },
    });
    title.textContent = result.already_marked ? 'Already checked in' : "You're checked in";
    text.textContent = result.class_name;
  } catch (error) {
    title.textContent = 'Not checked in';
    text.textContent = error.message;
  }
}
