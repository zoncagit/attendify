import utils, { byId, confirmAction, onSubmit } from './utils.js';
import { setupHeader } from './layout.js';

function show(user) {
  utils.remember('/users/me', user);
  byId('name').value = user.name;
  byId('prenom').value = user.prenom;
  byId('email').textContent = user.email;
  byId('userId').textContent = user.user_id;
  byId('faceStatus').textContent = user.has_face
    ? 'Your face is set up.'
    : 'Your face is not set up, or the recognition model has changed since you did it.';
  byId('setupFace').textContent = user.has_face ? 'Set up again' : 'Set up your face';
  byId('deleteFace').hidden = !user.has_face;
}

if (utils.requireLogin()) {
  setupHeader('Settings');
  utils.load('/users/me', show).then(() => utils.prefetch('/classes')).catch((e) => utils.showError(e));
  onSubmit(byId('profile'), async ({ name, prenom }) => {
    show(await utils.api('/users/me', { method: 'PATCH', body: { name: name.value, prenom: prenom.value } }));
    utils.notify('Name saved');
  });
  byId('deleteFace').addEventListener('click', () => confirmAction({
    title: 'Delete your face data?',
    text: 'You can still check in by QR code, and set up your face again later.',
    label: 'Delete face data',
  }, async () => {
    await utils.api('/users/me/face', { method: 'DELETE' });
    show(await utils.api('/users/me'));
  }));
}
