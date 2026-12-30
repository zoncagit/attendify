import utils, { byId, confirmAction, esc, onDialogSubmit, onSubmit, runAction } from './utils.js';
import { setupHeader } from './layout.js';

const classId = Number(new URLSearchParams(window.location.search).get('id'));
const base = `/classes/${classId}`;
const MARKS = { present: ['P', 'Present'], absent: ['A', 'Absent'], excused: ['E', 'Excused'] };

let groups = [];
let students = [];
let sessions = [];
let filter = null; // a group id, or null for everyone
let editing = null; // the mark whose menu is open

const fullName = (s) => `${s.name} ${s.prenom}`;

// --- Register ---
function renderFilters() {
  const tab = (id, label, count) => `<button data-group="${id ?? ''}" aria-pressed="${id === filter}">${esc(label)} (${count})</button>`;
  byId('filters').innerHTML = tab(null, 'Everyone', students.length)
    + groups.map((g) => tab(g.group_id, g.group_name, g.student_count)).join('');
}

function dayHeader(s) {
  const date = new Date(s.started_at);
  const day = date.toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
  const time = date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  return `<th class="day ${s.ended_at ? '' : 'open'}" title="${esc([day, time, s.topic].filter(Boolean).join(', '))}">${esc(day)}<br>${s.ended_at ? esc(time) : 'Now'}</th>`;
}

function markCell(student, session) {
  const status = student.marks[session.session_id];
  if (!status) return '<td class="cell"></td>';
  const [letter, label] = MARKS[status];
  return `<td class="cell"><button class="mark ${status}" data-student="${student.user_id}" data-session="${session.session_id}" aria-label="${label}, change">${letter}</button></td>`;
}

function renderRegister() {
  const search = byId('search').value.trim().toLowerCase();
  const visible = students.filter((s) => (filter === null || s.group_id === filter)
    && `${fullName(s)} ${s.email} ${s.user_id}`.toLowerCase().includes(search));
  if (!visible.length) {
    byId('register').innerHTML = `<p class="empty">${students.length
      ? 'Nobody matches this group and search.'
      : 'No students yet. Add a group below and give its code to your students.'}</p>`;
    return;
  }
  const previous = byId('register').querySelector('.table-wrap');
  const position = previous?.scrollLeft;
  byId('register').innerHTML = `
    <div class="table-wrap">
      <table class="register">
        <thead><tr><th>Student</th>${sessions.map(dayHeader).join('')}<th class="fill"></th><th class="num">Attended</th></tr></thead>
        <tbody>${visible.map((s) => `
          <tr>
            <th><button class="link student" data-open="${s.user_id}">${esc(fullName(s))}</button></th>
            ${sessions.map((session) => markCell(s, session)).join('')}
            <td class="fill"></td>
            <td class="num">${s.total ? `${s.present} of ${s.total}` : ''}</td>
          </tr>`).join('')}
        </tbody>
      </table>
    </div>
    ${sessions.length ? '<p class="legend">P present, A absent, E excused. Select a mark to change it.</p>' : ''}`;
  // Start at the latest session.
  const wrap = byId('register').querySelector('.table-wrap');
  wrap.scrollLeft = position ?? wrap.scrollWidth;
}

function openMarkMenu(button) {
  editing = button.dataset;
  const menu = byId('markMenu');
  const box = button.getBoundingClientRect();
  menu.showPopover();
  menu.style.left = `${Math.min(box.left, window.innerWidth - menu.offsetWidth - 8)}px`;
  menu.style.top = `${Math.min(box.bottom + 2, window.innerHeight - menu.offsetHeight - 8)}px`;
  menu.querySelector('button').focus();
}

// --- Groups ---
function renderGroups() {
  byId('groups').innerHTML = groups.length ? `
    <div class="table-wrap"><table>
      <thead><tr><th>Group</th><th>Code for students</th><th class="num optional">Students</th><th></th></tr></thead>
      <tbody>${groups.map((g) => `
        <tr>
          <th>${esc(g.group_name)}</th>
          <td class="code">${esc(g.group_code)}</td>
          <td class="num optional">${g.student_count}</td>
          <td class="actions">
            <button class="link" data-copy="${esc(g.group_code)}">Copy</button>
            <button class="link danger" data-delete="${g.group_id}">Delete</button>
          </td>
        </tr>`).join('')}
      </tbody>
    </table></div>` : '<p class="empty">Students join through a group. Add one to get a code.</p>';
}

function onGroupClick({ target }) {
  if (target.dataset.copy) utils.copy(target.dataset.copy);
  const group = groups.find((g) => g.group_id === Number(target.dataset.delete));
  if (!group) return;
  confirmAction({
    title: `Delete ${group.group_name}?`,
    text: 'Its students stay in the class, without a group.',
    label: 'Delete group',
  }, async () => {
    await utils.api(`${base}/groups/${group.group_id}`, { method: 'DELETE' });
    if (filter === group.group_id) filter = null;
    await load();
  });
}

// --- One student ---
const groupOptions = (none, selected) => `<option value="">${none}</option>${groups.map((g) => `
  <option value="${g.group_id}" ${g.group_id === selected ? 'selected' : ''}>${esc(g.group_name)}</option>`).join('')}`;

function openStudent(id) {
  const student = students.find((s) => s.user_id === id);
  const dialog = byId('studentDialog');
  byId('studentName').textContent = fullName(student);
  byId('studentEmail').textContent = student.email;
  byId('studentId').textContent = student.user_id;
  byId('studentFace').textContent = student.has_face ? 'Set up' : 'Not set up';
  byId('studentGroup').innerHTML = groupOptions('No group', student.group_id);
  dialog.dataset.id = id;
  dialog.showModal();
}

// --- Page ---
let overview = null;

function render(data) {
  overview = data;
  ({ groups, students } = data);
  sessions = [...data.sessions].reverse(); // oldest first, like on paper
  byId('className').textContent = data.class_name;
  document.title = `${data.class_name} - Attendify`;
  renderFilters();
  renderRegister();
  renderGroups();
  const open = sessions.find((s) => !s.ended_at);
  byId('openSession').hidden = !open;
  byId('startSession').hidden = Boolean(open);
  if (open) byId('openSession').href = `session.html?id=${open.session_id}`;
}

const load = (options = { fresh: true }) => utils.load(`${base}/overview`, render, options);

/** Show a changed mark at once, and take it back if it can't be saved. */
async function changeMark({ student: id, session }, status) {
  const student = students.find((s) => s.user_id === Number(id));
  student.marks[session] = status;
  student.present = Object.values(student.marks).filter((m) => m === 'present').length;
  utils.remember(`${base}/overview`, overview);
  renderRegister();
  try {
    await utils.api(`/sessions/${session}/attendance/${id}`, { method: 'PUT', body: { status } });
  } catch (error) {
    utils.showError(error);
    await load();
  }
}

async function exportToExcel() {
  const response = await utils.api(`${base}/export`, { raw: true });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(await response.blob());
  link.download = `attendance_${classId}_${new Date().toISOString().slice(0, 10)}.xlsx`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

if (utils.requireLogin()) {
  setupHeader();
  byId('search').addEventListener('input', renderRegister);
  byId('filters').addEventListener('click', ({ target }) => {
    if (target.dataset.group === undefined) return;
    filter = target.dataset.group ? Number(target.dataset.group) : null;
    renderFilters();
    renderRegister();
  });
  byId('register').addEventListener('click', ({ target }) => {
    if (target.dataset.open) openStudent(Number(target.dataset.open));
    if (target.dataset.session) openMarkMenu(target);
  });
  byId('markMenu').addEventListener('click', ({ target }) => {
    if (!target.dataset.status) return;
    byId('markMenu').hidePopover();
    changeMark(editing, target.dataset.status).catch((e) => utils.showError(e));
  });
  byId('groups').addEventListener('click', onGroupClick);
  onSubmit(byId('addGroup'), async ({ groupName }) => {
    await utils.api(`${base}/groups`, { method: 'POST', body: { group_name: groupName.value } });
    groupName.value = '';
    await load();
  });
  byId('export').addEventListener('click', (e) => runAction(e.currentTarget, exportToExcel));

  byId('startSession').addEventListener('click', () => {
    byId('sessionGroup').innerHTML = groupOptions('The whole class', filter);
    byId('startDialog').showModal();
  });
  onDialogSubmit(byId('startDialog'), async ({ method, sessionGroup, topic }) => {
    const session = await utils.api(`${base}/sessions`, {
      method: 'POST',
      body: { method: method.value, group_id: Number(sessionGroup.value) || null, topic: topic.value.trim() || null },
    });
    // The session page can already show who is expected.
    const expected = students.filter((s) => !session.group_id || s.group_id === session.group_id);
    utils.remember(`/sessions/${session.session_id}`, {
      ...session,
      class_name: overview.class_name,
      group_name: groups.find((g) => g.group_id === session.group_id)?.group_name ?? null,
      present_count: 0,
      roster: expected.map((s) => ({ user_id: s.user_id, name: fullName(s), status: null, method: null, marked_at: null, has_face: s.has_face })),
    });
    window.location.href = `session.html?id=${session.session_id}`;
  });

  onDialogSubmit(byId('studentDialog'), async ({ studentGroup }) => {
    await utils.api(`${base}/students/${byId('studentDialog').dataset.id}/group`, {
      method: 'PUT',
      body: { group_id: Number(studentGroup.value) || null },
    });
    await load();
  });
  byId('removeStudent').addEventListener('click', () => {
    const { id } = byId('studentDialog').dataset;
    const name = byId('studentName').textContent;
    byId('studentDialog').close();
    confirmAction({
      title: `Remove ${name}?`,
      text: 'They can join again with a group code.',
      label: 'Remove student',
    }, async () => {
      await utils.api(`${base}/students/${id}`, { method: 'DELETE' });
      await load();
    });
  });

  load({}).then(() => utils.prefetch('/classes')).catch((error) => {
    byId('className').textContent = error.status === 404 ? 'Class not found' : 'Could not load this class';
    utils.showError(error);
  });
}
