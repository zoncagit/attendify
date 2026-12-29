// The header and settings window shared by the dashboard and class pages.
import utils, { esc, openModal, runAction, setupModals } from './utils.js';

const SETTINGS = `
  <div class="modal-overlay">
    <div id="settingsDialog" class="modal" role="dialog" aria-modal="true" aria-label="Settings">
      <div class="modal-content">
        <h2 class="modal-title">Settings</h2>
        <h3 class="section-title">Profile</h3>
        <form id="profileForm">
          <div class="form-group">
            <label for="profileName">First name</label>
            <input id="profileName" class="form-input" maxlength="50" required>
          </div>
          <div class="form-group">
            <label for="profilePrenom">Last name</label>
            <input id="profilePrenom" class="form-input" maxlength="50" required>
          </div>
          <button class="btn btn-secondary">Save name</button>
        </form>
        <h3 class="section-title settings-heading">Face Recognition</h3>
        <p class="settings-status" id="faceStatus"></p>
        <div class="settings-buttons">
          <a href="face-setup.html" class="btn btn-primary"><i class="fas fa-camera"></i> <span id="faceSetupLabel"></span></a>
          <button id="deleteFaceBtn" class="btn btn-danger">Delete my face data</button>
        </div>
        <div class="modal-footer"><button class="btn btn-secondary" data-close>Close</button></div>
      </div>
    </div>
  </div>`;

function showUser(user) {
  document.getElementById('userName').textContent = `${user.name} ${user.prenom}`;
  document.getElementById('userId').textContent = `ID ${user.user_id}`;
  document.getElementById('profileName').value = user.name;
  document.getElementById('profilePrenom').value = user.prenom;
  document.getElementById('faceStatus').textContent = user.has_face
    ? 'Your face is set up.'
    : "You haven't set up face recognition, or it needs to be set up again.";
  document.getElementById('faceSetupLabel').textContent = user.has_face ? 'Set up again' : 'Set up';
  document.getElementById('deleteFaceBtn').hidden = !user.has_face;
}

export async function setupLayout() {
  document.getElementById('header').innerHTML = `
    <div class="logo"><a href="dashboard.html">Attendify</a></div>
    <div class="header-nav">
      <div class="current-date-display">
        <i class="fas fa-calendar-day"></i>
        <span>${esc(new Date().toLocaleDateString('en-US', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' }))}</span>
      </div>
    </div>
    <div class="user-profile">
      <div class="user-avatar"><div class="avatar-circle"><i class="fas fa-user avatar-icon"></i></div></div>
      <div class="user-info">
        <span id="userName" class="user-name"></span>
        <div class="user-id-container"><span id="userId" class="user-id"></span></div>
      </div>
      <div class="profile-dropdown">
        <button id="profileMenuBtn" class="profile-dropdown-btn" aria-label="Account menu"><i class="fas fa-chevron-down"></i></button>
        <div id="profileMenu" class="profile-dropdown-menu">
          <a href="#" id="settingsBtn" class="dropdown-item"><i class="fas fa-cog"></i> Settings</a>
          <a href="#" id="logoutBtn" class="dropdown-item"><i class="fas fa-sign-out-alt"></i> Logout</a>
        </div>
      </div>
    </div>`;
  document.body.insertAdjacentHTML('beforeend', SETTINGS);
  setupModals();

  const menu = document.getElementById('profileMenu');
  document.addEventListener('click', (e) => {
    const open = e.target.closest('#profileMenuBtn') && !menu.classList.contains('show');
    menu.classList.toggle('show', Boolean(open));
    menu.classList.toggle('active', Boolean(open));
  });
  document.getElementById('settingsBtn').addEventListener('click', (e) => {
    e.preventDefault();
    openModal('settingsDialog');
  });
  document.getElementById('logoutBtn').addEventListener('click', (e) => {
    e.preventDefault();
    utils.logout();
  });
  document.getElementById('profileForm').addEventListener('submit', (e) => {
    e.preventDefault();
    runAction(e.submitter, async () => {
      showUser(await utils.api('/users/me', {
        method: 'PATCH',
        body: {
          name: document.getElementById('profileName').value,
          prenom: document.getElementById('profilePrenom').value,
        },
      }));
      utils.showNotification('Name saved');
    });
  });
  document.getElementById('deleteFaceBtn').addEventListener('click', (e) => runAction(e.currentTarget, async () => {
    if (!window.confirm('Delete your face data? You can set it up again later.')) return;
    await utils.api('/users/me/face', { method: 'DELETE' });
    showUser(await utils.api('/users/me'));
    utils.showNotification('Face data deleted');
  }));

  try {
    showUser(await utils.api('/users/me'));
  } catch (error) {
    utils.showError(error);
  }
}
