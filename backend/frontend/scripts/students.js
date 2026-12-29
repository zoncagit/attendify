import utils, { closeModals, esc, openModal, runAction } from './utils.js';
import { setupLayout } from './layout.js';
import { captureFrame, connect, startCamera, stopCamera } from './camera.js';

const byId = (id) => document.getElementById(id);
const classId = Number(new URLSearchParams(window.location.search).get('class'));
const base = `/classes/${classId}`;
const LABELS = { present: 'Present', absent: 'Absent', excused: 'Excused' };

let groups = [];
let students = [];
let groupFilter = null; // null shows everyone
let session = null; // the open session, if any
let stopSessionView = () => {};

// --- Groups ---
function renderGroups() {
  const cards = groups.map((g) => `
    <div class="group-card ${g.group_id === groupFilter ? 'active' : ''}" data-group="${g.group_id}">
      <div class="group-name">${esc(g.group_name)}</div>
      <div class="group-code-display">
        <span class="group-code-label">Code:</span>
        <span class="group-code-value">${esc(g.group_code)}</span>
        <button class="group-code-copy-btn" data-copy="${esc(g.group_code)}" title="Copy code"><i class="fas fa-copy"></i></button>
      </div>
      <div class="group-students-count"><i class="fas fa-user-graduate"></i> ${g.student_count} student${g.student_count === 1 ? '' : 's'}</div>
      <button class="delete-group-btn" data-delete-group="${g.group_id}" title="Delete group"><i class="fas fa-trash"></i></button>
    </div>`);
  byId('groupsList').innerHTML = `
    <div class="group-card ${groupFilter === null ? 'active' : ''}" data-group="">
      <div class="group-name">All Students</div>
      <div class="group-students-count"><i class="fas fa-users"></i> ${students.length} in this class</div>
    </div>${cards.join('')}`;
  byId('sessionGroup').innerHTML = '<option value="">Whole class</option>'
    + groups.map((g) => `<option value="${g.group_id}">${esc(g.group_name)}</option>`).join('');
}

function onGroupClick(e) {
  const copy = e.target.closest('[data-copy]');
  const remove = e.target.closest('[data-delete-group]');
  const card = e.target.closest('[data-group]');
  if (copy) {
    utils.copy(copy.dataset.copy);
  } else if (remove) {
    const group = groups.find((g) => g.group_id === Number(remove.dataset.deleteGroup));
    confirmDialog(`Delete the group "${group.group_name}"? Its students stay in the class, without a group.`, 'Delete group', async () => {
      await utils.api(`${base}/groups/${group.group_id}`, { method: 'DELETE' });
      if (groupFilter === group.group_id) groupFilter = null;
      await load();
    });
  } else if (card) {
    groupFilter = card.dataset.group ? Number(card.dataset.group) : null;
    render();
  }
}

// --- Students ---
function studentCard(s) {
  const initials = (s.name[0] + s.prenom[0]).toUpperCase();
  const absences = s.absences.map((a) => {
    const date = new Date(a.date).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
    const excused = a.status === 'excused';
    return `<button class="absence-chip ${excused ? 'excused' : ''}" data-absence="${a.session_id}" data-to="${excused ? 'absent' : 'excused'}"
      title="${excused ? 'Excused. Click to undo.' : 'Not excused. Click to excuse.'}">${excused ? '<i class="fas fa-check"></i> ' : ''}${esc(date)}</button>`;
  });
  const options = groups.map((g) => `<option value="${g.group_id}" ${g.group_id === s.group_id ? 'selected' : ''}>${esc(g.group_name)}</option>`);
  return `
    <div class="student-card" data-student="${s.user_id}">
      <div class="student-info">
        <div class="student-avatar">${esc(initials)}</div>
        <div class="student-details">
          <div class="student-name">${esc(s.name)} ${esc(s.prenom)}</div>
          <div class="student-id">ID ${s.user_id} · ${esc(s.email)}</div>
          <div class="student-id">${s.has_face ? '<i class="fas fa-check"></i> Face set up' : '<i class="fas fa-times"></i> Face not set up'}</div>
        </div>
      </div>
      <div class="middle-container">
        <div class="attendance-row">
          <div class="attendance-counter small">
            <div class="attendance-count"><span class="attended">${s.present}</span><span class="slash">/</span><span class="total">${s.total}</span></div>
            <div class="attendance-label">Sessions</div>
          </div>
          <div class="checkmarks-container small">
            <div class="absence-label">${absences.length ? 'Absences (click to excuse):' : 'No absences'}</div>
            <div class="absence-chips">${absences.join('')}</div>
          </div>
          <select class="group-selector" data-move aria-label="Group">
            <option value="">No group</option>${options.join('')}
          </select>
          <button class="btn btn-delete delete-student-btn small-btn" data-remove><i class="fas fa-user-minus"></i> Remove</button>
        </div>
      </div>
    </div>`;
}

function renderStudents() {
  const search = byId('studentSearch').value.trim().toLowerCase();
  const visible = students.filter((s) => (groupFilter === null || s.group_id === groupFilter)
    && `${s.name} ${s.prenom} ${s.email} ${s.user_id}`.toLowerCase().includes(search));
  byId('currentGroupTitle').textContent = groups.find((g) => g.group_id === groupFilter)?.group_name || 'All Students';
  byId('studentsContainer').innerHTML = visible.map(studentCard).join('') || `
    <div class="empty-state">
      <div class="empty-icon"><i class="fas fa-users"></i></div>
      <h4>No students</h4>
      <p>${students.length ? 'Nobody matches this group and search.' : 'Give your students a group code so that they can join.'}</p>
    </div>`;
}

function onStudentClick(e) {
  const id = e.target.closest('[data-student]')?.dataset.student;
  const absence = e.target.closest('[data-absence]');
  if (absence) {
    runAction(absence, async () => {
      await setStatus(absence.dataset.absence, id, absence.dataset.to);
      await load();
    });
  } else if (e.target.closest('[data-remove]')) {
    const s = students.find((x) => x.user_id === Number(id));
    confirmDialog(`Remove ${s.name} ${s.prenom} from this class?`, 'Remove student', async () => {
      await utils.api(`${base}/students/${id}`, { method: 'DELETE' });
      await load();
    });
  }
}

function onStudentMove(e) {
  if (!e.target.matches('[data-move]')) return;
  const id = e.target.closest('[data-student]').dataset.student;
  runAction(e.target, async () => {
    try {
      await utils.api(`${base}/students/${id}/group`, {
        method: 'PUT',
        body: { group_id: e.target.value ? Number(e.target.value) : null },
      });
    } finally {
      await load();
    }
  });
}

const setStatus = (sessionId, studentId, status) => utils.api(
  `/sessions/${sessionId}/attendance/${studentId}`,
  { method: 'PUT', body: { status } },
);

// --- Dialogs ---
let confirmed = null;

function confirmDialog(message, label, action) {
  byId('confirmText').textContent = message;
  byId('confirmBtn').textContent = label;
  confirmed = action;
  openModal('confirmModal');
}

// --- Attendance session ---
function renderRoster(current) {
  byId('sessionCount').textContent = `${current.present_count} / ${current.roster.length} present`;
  const search = byId('rosterSearch').value.trim().toLowerCase();
  byId('sessionRoster').innerHTML = current.roster
    .filter((r) => `${r.name} ${r.user_id}`.toLowerCase().includes(search))
    .map((r) => {
      const present = r.status === 'present';
      return `
        <div class="roster-row">
          <span>${esc(r.name)} <small>ID ${r.user_id}</small></span>
          <span class="roster-status ${present ? 'status-present' : ''}">${r.status ? LABELS[r.status] : 'Waiting'}${present ? ` (${esc(r.method)})` : ''}</span>
          <button class="btn btn-sm ${present ? 'btn-secondary' : 'btn-primary'}" data-mark="${r.user_id}" data-to="${present ? 'absent' : 'present'}">
            ${present ? 'Mark absent' : 'Mark present'}
          </button>
        </div>`;
    }).join('') || '<p class="empty-roster">No students found.</p>';
}

/** Repeat an async task until the returned function is called. */
function repeat(task, delay) {
  let running = true;
  (async () => {
    while (running) {
      let next = delay;
      try {
        next = (await task(() => running)) ?? delay;
      } catch (error) {
        if (running) utils.showError(error);
        next = Math.max(delay, 5000);
      }
      await new Promise((resolve) => setTimeout(resolve, next));
    }
  })();
  return () => { running = false; };
}

const BOX_COLORS = { marked: '#10b981', already_marked: '#10b981', confirming: '#f59e0b', unknown: '#94a3b8' };

function drawFaces(canvas, reply) {
  canvas.width = reply.width;
  canvas.height = reply.height;
  const ctx = canvas.getContext('2d');
  ctx.lineWidth = 3;
  ctx.font = '16px Inter, sans-serif';
  reply.faces.forEach(({ box: [x, y, w, h], status, name }) => {
    ctx.strokeStyle = BOX_COLORS[status];
    ctx.fillStyle = BOX_COLORS[status];
    ctx.strokeRect(x, y, w, h);
    ctx.fillText(status === 'confirming' ? 'Checking...' : name || 'Not recognised', x, Math.max(y - 6, 16));
  });
}

async function runFaceSession(id) {
  byId('sessionMedia').innerHTML = `
    <div class="camera-view live">
      <video id="cameraFeed" playsinline muted></video>
      <canvas id="cameraOverlay"></canvas>
    </div>
    <p class="status-message" id="cameraStatus">Starting the camera...</p>`;
  const video = byId('cameraFeed');
  const status = byId('cameraStatus');
  const socket = connect();
  const stops = [() => { stopCamera(video); socket.close(); }];
  const stop = () => stops.forEach((s) => s());

  startCamera(video).then(() => {
    // The session may have been ended while the browser asked for permission.
    if (session?.session_id !== id) return stop();
    status.textContent = 'Preparing face recognition...';
    stops.push(repeat(async (isRunning) => {
      const reply = await socket.request('scan_attendance', { session_id: id, image: captureFrame(video) });
      if (!isRunning()) return;
      drawFaces(byId('cameraOverlay'), reply);
      status.textContent = reply.faces.length ? '' : 'Looking for faces...';
      const marked = reply.faces.filter((f) => f.status === 'marked');
      marked.forEach((f) => utils.showNotification(`${f.name} is present`));
      if (marked.length) await refreshSession();
    }, 250));
    return undefined;
  }).catch((error) => { status.textContent = error.message; });
  return stop;
}

function runQrSession(id) {
  byId('sessionMedia').innerHTML = `
    <div class="qr-view"><img id="qrImage" alt="Check-in QR code"></div>
    <p class="status-message">Students scan this with their phone's camera. The code changes regularly.</p>`;
  const stopQr = repeat(async (isRunning) => {
    const qr = await utils.api(`/sessions/${id}/qr`);
    if (isRunning()) byId('qrImage').src = qr.image;
    // Replace the code while the old one is still valid for a while.
    return (qr.expires_in * 1000) / 3;
  }, 5000);
  const stopPolling = repeat(refreshSession, 3000);
  return () => { stopQr(); stopPolling(); };
}

async function refreshSession() {
  if (!session) return;
  const { session_id: id } = session;
  const current = await utils.api(`/sessions/${id}`);
  if (session?.session_id !== id) return;
  session = current;
  renderRoster(current);
}

async function openSession(open) {
  session = open;
  const group = groups.find((g) => g.group_id === open.group_id);
  byId('sessionTitle').textContent = [open.topic || 'Attendance session', group?.group_name || 'Whole class'].join(' · ');
  byId('sessionPanel').hidden = false;
  byId('sessionMedia').innerHTML = '';
  byId('startSessionBtn').hidden = true;
  byId('endSessionBtn').hidden = false;
  await refreshSession();
  if (open.method === 'face') stopSessionView = await runFaceSession(open.session_id);
  else if (open.method === 'qr') stopSessionView = runQrSession(open.session_id);
}

async function endSession() {
  await utils.api(`/sessions/${session.session_id}/end`, { method: 'POST' });
  session = null;
  stopSessionView();
  stopSessionView = () => {};
  byId('sessionPanel').hidden = true;
  byId('startSessionBtn').hidden = false;
  byId('endSessionBtn').hidden = true;
  utils.showNotification('Session ended. Students who did not check in are marked absent.');
  await load();
}

async function exportToExcel() {
  const response = await utils.api(`${base}/export`, { raw: true });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(await response.blob());
  link.download = `attendance_${classId}_${new Date().toISOString().slice(0, 10)}.xlsx`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

// --- Page ---
function render() {
  renderGroups();
  renderStudents();
}

async function load() {
  [groups, students] = await Promise.all([utils.api(`${base}/groups`), utils.api(`${base}/students`)]);
  render();
}

async function init() {
  const [cls, sessions] = await Promise.all([utils.api(base), utils.api(`${base}/sessions`), load()]);
  byId('classTitle').textContent = cls.class_name;
  document.title = `Attendify - ${cls.class_name}`;
  const open = sessions.find((s) => !s.ended_at);
  if (open) await openSession(open);
}

if (utils.requireLogin()) {
  setupLayout();
  byId('groupsList').addEventListener('click', onGroupClick);
  byId('studentsContainer').addEventListener('click', onStudentClick);
  byId('studentsContainer').addEventListener('change', onStudentMove);
  byId('studentSearch').addEventListener('input', renderStudents);
  byId('rosterSearch').addEventListener('input', () => session?.roster && renderRoster(session));
  byId('exportBtn').addEventListener('click', (e) => runAction(e.currentTarget, exportToExcel));
  byId('addGroupBtn').addEventListener('click', () => openModal('addGroupModal'));
  byId('startSessionBtn').addEventListener('click', () => openModal('startSessionModal'));
  byId('endSessionBtn').addEventListener('click', () => {
    confirmDialog('End this session? Students who have not checked in will be marked absent.', 'End session', endSession);
  });
  byId('confirmBtn').addEventListener('click', (e) => runAction(e.currentTarget, async () => {
    await confirmed();
    closeModals();
  }));
  byId('addGroupForm').addEventListener('submit', (e) => {
    e.preventDefault();
    runAction(e.submitter, async () => {
      await utils.api(`${base}/groups`, { method: 'POST', body: { group_name: byId('groupName').value } });
      e.target.reset();
      closeModals();
      await load();
    });
  });
  document.querySelectorAll('[data-method]').forEach((card) => card.addEventListener('click', () => runAction(card, async () => {
    const group = byId('sessionGroup').value;
    const started = await utils.api(`${base}/sessions`, {
      method: 'POST',
      body: {
        method: card.dataset.method,
        group_id: group ? Number(group) : null,
        topic: byId('sessionTopic').value.trim() || null,
      },
    });
    byId('sessionTopic').value = '';
    closeModals();
    await openSession(started);
  })));
  byId('sessionRoster').addEventListener('click', (e) => {
    const button = e.target.closest('[data-mark]');
    if (!button) return;
    runAction(button, async () => {
      await setStatus(session.session_id, button.dataset.mark, button.dataset.to);
      await refreshSession();
    });
  });
  init().catch((error) => {
    utils.showError(error);
    if (error.status === 404) byId('classTitle').textContent = 'Class not found';
  });
}
