import utils, { closeModals, esc, openModal, runAction } from './utils.js';
import { setupLayout } from './layout.js';

const byId = (id) => document.getElementById(id);
let selected = null; // the class a dialog is about

const emptyState = (icon, title, text) => `
  <div class="empty-state">
    <div class="empty-icon"><i class="fas fa-${icon}"></i></div>
    <h4>${title}</h4>
    <p>${text}</p>
  </div>`;

const detail = (label, value) => `
  <div class="detail-row">
    <span class="detail-label">${label}:</span>
    <span class="detail-value">${esc(value)}</span>
  </div>`;

function enrolledCard(cls) {
  const rate = cls.total_sessions ? `${Math.round((100 * cls.attendance_count) / cls.total_sessions)}%` : 'No sessions yet';
  return `
    <div class="class-card" data-id="${cls.class_id}" data-name="${esc(cls.class_name)}">
      <div class="class-header">
        <h3 class="class-name">${esc(cls.class_name)}</h3>
        <button class="leave-class-icon" data-action="leave" title="Leave class"><i class="fas fa-sign-out-alt"></i></button>
      </div>
      <div class="class-details">
        ${detail('Group', cls.group_name || 'None')}
        ${detail('Sessions attended', `${cls.attendance_count} / ${cls.total_sessions}`)}
        ${detail('Attendance', rate)}
      </div>
    </div>`;
}

function tutoredCard(cls) {
  return `
    <div class="class-card" data-id="${cls.class_id}" data-name="${esc(cls.class_name)}">
      <div class="class-header">
        <h3 class="class-name">${esc(cls.class_name)}</h3>
        <button class="delete-class-icon" data-action="delete" title="Delete class"><i class="fas fa-trash"></i></button>
      </div>
      <div class="class-details">
        ${detail('Groups', cls.group_count)}
        ${detail('Students', cls.student_count)}
      </div>
      <div class="class-actions">
        <a href="students.html?class=${cls.class_id}" class="btn btn-primary"><i class="fas fa-users"></i> Open class</a>
        <button class="btn btn-secondary" data-action="add-group"><i class="fas fa-plus"></i> Add group</button>
      </div>
    </div>`;
}

async function loadEnrolled() {
  const classes = await utils.api('/classes/enrolled');
  byId('enrolledClassesList').innerHTML = classes.map(enrolledCard).join('')
    || emptyState('book-reader', 'No Enrolled Classes', "You haven't enrolled in any classes yet.");
}

async function loadTutored() {
  const classes = await utils.api('/classes/tutored');
  byId('tutoredClassesList').innerHTML = classes.map(tutoredCard).join('')
    || emptyState('chalkboard', 'No Tutored Classes', "You haven't created any classes yet.");
}

/** Submit a dialog's form: run the action, then close it. */
function onSubmit(formId, action) {
  byId(formId).addEventListener('submit', (e) => {
    e.preventDefault();
    runAction(e.submitter, async () => {
      await action();
      e.target.reset();
      closeModals();
    });
  });
}

function openClassDialog(action, card) {
  selected = { id: card.dataset.id, name: card.dataset.name };
  const dialog = { leave: 'quitClassModal', delete: 'deleteClassModal', 'add-group': 'addGroupModal' }[action];
  document.querySelector(`#${dialog} [data-class-name]`).textContent = selected.name;
  openModal(dialog);
}

if (utils.requireLogin()) {
  setupLayout();

  document.querySelectorAll('.tab-button').forEach((button) => button.addEventListener('click', () => {
    document.querySelectorAll('.tab-button').forEach((b) => b.classList.toggle('active', b === button));
    document.querySelectorAll('.tab-pane').forEach((pane) => {
      pane.classList.toggle('active', pane.id === `${button.dataset.tab}ClassesTab`);
    });
  }));
  if (window.location.hash === '#tutored') document.querySelector('[data-tab="tutored"]').click();

  byId('enrollBtn').addEventListener('click', () => openModal('enrollModal'));
  byId('createClassBtn').addEventListener('click', () => openModal('createClassModal'));
  document.querySelector('.tab-content').addEventListener('click', (e) => {
    const button = e.target.closest('[data-action]');
    if (button) openClassDialog(button.dataset.action, button.closest('.class-card'));
  });

  onSubmit('enrollForm', async () => {
    const code = byId('groupCode').value.trim();
    const cls = await utils.api(`/classes/join/${encodeURIComponent(code)}`, { method: 'POST' });
    utils.showNotification(`You joined ${cls.class_name}`);
    await loadEnrolled();
  });
  onSubmit('createClassForm', async () => {
    const cls = await utils.api('/classes', { method: 'POST', body: { class_name: byId('className').value } });
    utils.showNotification(`${cls.class_name} created. Add a group to get a code for your students.`);
    await loadTutored();
  });
  onSubmit('addGroupForm', async () => {
    const group = await utils.api(`/classes/${selected.id}/groups`, {
      method: 'POST',
      body: { group_name: byId('groupName').value },
    });
    utils.showNotification(`Group added. Its code is ${group.group_code}`, 'success', 10000);
    await loadTutored();
  });
  onSubmit('quitClassForm', async () => {
    await utils.api(`/classes/${selected.id}/leave`, { method: 'DELETE' });
    utils.showNotification(`You left ${selected.name}`);
    await loadEnrolled();
  });
  onSubmit('deleteClassForm', async () => {
    await utils.api(`/classes/${selected.id}`, { method: 'DELETE' });
    utils.showNotification(`${selected.name} deleted`);
    await loadTutored();
  });

  loadEnrolled().catch((e) => utils.showError(e));
  loadTutored().catch((e) => utils.showError(e));
}
