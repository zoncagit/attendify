import utils, { byId, confirmAction, esc, onDialogSubmit } from './utils.js';
import { setupHeader } from './layout.js';

const table = (head, rows) => `
  <div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`;

function renderTeaching(classes) {
  byId('teaching').innerHTML = classes.length ? table(
    '<th>Class</th><th class="num optional">Groups</th><th class="num">Students</th><th></th>',
    classes.map((c) => `
      <tr>
        <th><a href="class.html?id=${c.class_id}">${esc(c.class_name)}</a></th>
        <td class="num optional">${c.group_count}</td>
        <td class="num">${c.student_count}</td>
        <td class="actions"><button class="link danger" data-delete="${c.class_id}" data-name="${esc(c.class_name)}">Delete</button></td>
      </tr>`),
  ) : '<p class="empty">You are not teaching any classes. Create one, then add a group to get a code for your students.</p>';
}

function renderTaking(classes) {
  byId('taking').innerHTML = classes.length ? table(
    '<th>Class</th><th class="optional">Group</th><th class="num">Attended</th><th></th>',
    classes.map((c) => `
      <tr>
        <th>${esc(c.class_name)}</th>
        <td class="optional">${esc(c.group_name || 'None')}</td>
        <td class="num">${c.total_sessions ? `${c.attendance_count} of ${c.total_sessions}` : 'No sessions yet'}</td>
        <td class="actions"><button class="link danger" data-leave="${c.class_id}" data-name="${esc(c.class_name)}">Leave</button></td>
      </tr>`),
  ) : '<p class="empty">You are not taking any classes. Ask your teacher for a group code to join one.</p>';
}

const load = (options) => utils.load('/classes', ({ teaching, taking }) => {
  renderTeaching(teaching);
  renderTaking(taking);
}, options);

/** Get the pages that can be opened from here ready. */
async function prepare() {
  const { teaching = [] } = utils.recall('/classes') ?? {};
  for (const c of teaching.slice(0, 5)) await utils.prefetch(`/classes/${c.class_id}/overview`);
  await utils.prefetch('/users/me');
}

if (utils.requireLogin()) {
  setupHeader('Classes');
  load().then(prepare).catch((e) => utils.showError(e));

  byId('createClass').addEventListener('click', () => byId('createDialog').showModal());
  byId('joinClass').addEventListener('click', () => byId('joinDialog').showModal());
  onDialogSubmit(byId('createDialog'), async ({ className }) => {
    const cls = await utils.api('/classes', { method: 'POST', body: { class_name: className.value } });
    window.location.href = `class.html?id=${cls.class_id}`;
  });
  onDialogSubmit(byId('joinDialog'), async ({ groupCode }) => {
    const cls = await utils.api(`/classes/join/${encodeURIComponent(groupCode.value.trim())}`, { method: 'POST' });
    utils.notify(`You joined ${cls.class_name}`);
    await load({ fresh: true });
  });
  byId('teaching').addEventListener('click', ({ target }) => {
    const { delete: id, name } = target.dataset;
    if (!id) return;
    confirmAction({
      title: `Delete ${name}?`,
      text: 'This deletes its groups and all attendance records. It cannot be undone.',
      label: 'Delete class',
    }, async () => {
      await utils.api(`/classes/${id}`, { method: 'DELETE' });
      await load({ fresh: true });
    });
  });
  byId('taking').addEventListener('click', ({ target }) => {
    const { leave: id, name } = target.dataset;
    if (!id) return;
    confirmAction({ title: `Leave ${name}?`, text: 'You can join again with a group code.', label: 'Leave class' }, async () => {
      await utils.api(`/classes/${id}/leave`, { method: 'DELETE' });
      await load({ fresh: true });
    });
  });
}
