import utils, { byId, confirmAction, esc, runAction } from './utils.js';
import { setupHeader } from './layout.js';
import { captureFrame, connect, modelReady, startCamera, stopCamera } from './camera.js';

const sessionId = Number(new URLSearchParams(window.location.search).get('id'));
const path = `/sessions/${sessionId}`;
const STATES = { present: 'Present', absent: 'Absent', excused: 'Excused' };
const HOW = { face: ', by face', qr: ', by QR code', manual: ', marked by you' };
const BOX_COLORS = { marked: '#bba6f7', already_marked: '#bba6f7', confirming: '#ecc684', unknown: '#ffffff' };

let session = null;
let running = true;
let facingMode = 'user';

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function render() {
  byId('count').textContent = `${session.present_count} of ${session.roster.length} present`;
  const search = byId('search').value.trim().toLowerCase();
  byId('roster').innerHTML = session.roster
    .filter((r) => `${r.name} ${r.user_id}`.toLowerCase().includes(search))
    .map((r) => {
      const present = r.status === 'present';
      const noFace = session.method === 'face' && !r.has_face && !r.status;
      const state = r.status ? STATES[r.status] + (present ? HOW[r.method] : '') : `Not checked in${noFace ? ', no face set up' : ''}`;
      return `
        <li>
          <span>${esc(r.name)}</span>
          <span class="state ${r.status ?? ''}">${state}</span>
          <button class="link" data-student="${r.user_id}" data-status="${present ? 'absent' : 'present'}">Mark ${present ? 'absent' : 'present'}</button>
        </li>`;
    }).join('') || '<li class="muted">No students found.</li>';
}

const load = (options, onData = () => {}) => utils.load(path, (data) => {
  session = data;
  render();
  onData();
}, options);
const refresh = () => load({ fresh: true });

/** Repeat a task until the session ends. After an error, show it and slow down. */
async function repeat(task, onError) {
  while (running) {
    let delay;
    try {
      delay = await task();
    } catch (error) {
      if (!running) return;
      onError(error);
      delay = 3000;
    }
    await wait(delay);
  }
}

// --- Face recognition ---
function drawFaces({ faces, width, height }) {
  const canvas = byId('overlay');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  ctx.lineWidth = 3;
  ctx.font = '600 18px system-ui, Inter, sans-serif';
  faces.forEach(({ box: [x, y, w, h], status, name }) => {
    const label = status === 'confirming' ? 'Checking' : name || 'Not recognised';
    ctx.strokeStyle = BOX_COLORS[status];
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, 16);
    ctx.stroke();
    ctx.fillStyle = BOX_COLORS[status];
    ctx.beginPath();
    ctx.roundRect(x, y + h + 8, ctx.measureText(label).width + 24, 30, 15);
    ctx.fill();
    ctx.fillStyle = '#110e19';
    ctx.fillText(label, x + 12, y + h + 29);
  });
}

/** What the camera is seeing, in words. The numbers help to tune the model. */
function describe({ faces, threshold }) {
  if (!faces.length) return 'Looking for faces.';
  const known = faces.filter((f) => f.name && f.status !== 'confirming').map((f) => f.name);
  if (known.length) return `Recognised ${known.join(', ')}.`;
  if (faces.some((f) => f.status === 'confirming')) return 'Checking. Hold still.';
  const distances = faces.map((f) => f.distance).filter((d) => d !== null);
  if (!distances.length) return 'Face found, but nobody in this session has set up their face.';
  const closest = Math.min(...distances);
  return closest > threshold
    ? `Face found, but not recognised. Closest match ${closest.toFixed(2)}, needs ${threshold.toFixed(2)} or less.`
    : 'Face found, but it looks like more than one student.';
}

async function runFace() {
  const video = byId('video');
  const say = (text) => { byId('scanStatus').textContent = text; };
  const cover = (text) => {
    byId('cameraMessage').textContent = text;
    byId('cameraMessage').hidden = !text;
  };
  byId('faceView').hidden = false;
  const socket = connect(byId('connection'));
  window.addEventListener('session-ended', () => { stopCamera(video); socket.close(); });

  const openCamera = async () => {
    cover('Allow the camera when your browser asks.');
    try {
      await startCamera(video, facingMode);
      // The session may have been ended while the browser was asking.
      if (running) cover('');
      else stopCamera(video);
    } catch (error) {
      cover(error.message);
    }
  };
  byId('switchCamera').addEventListener('click', (e) => runAction(e.currentTarget, async () => {
    facingMode = facingMode === 'user' ? 'environment' : 'user';
    await openCamera();
  }));
  await openCamera();

  repeat(async () => {
    await modelReady(() => say('Loading the recognition model. This takes a few seconds.'));
    if (!video.srcObject || !video.videoWidth) return 500;
    const reply = await socket.request('scan_attendance', { session_id: sessionId, image: await captureFrame(video) });
    if (!running) return 0;
    drawFaces(reply);
    say(describe(reply));
    if (reply.faces.some((f) => f.status === 'marked')) await refresh();
    return 200;
  }, (error) => say(error.message));
}

// --- QR code ---
function runQr() {
  byId('qrView').hidden = false;
  const onError = (error) => { byId('qrStatus').textContent = error.message; };
  repeat(async () => {
    const qr = await utils.api(`${path}/qr`);
    byId('qrImage').src = qr.image;
    byId('qrStatus').textContent = 'Students scan this with their phone camera. The code changes every few seconds.';
    // Replace the code while the old one is still valid for a while.
    return (qr.expires_in * 1000) / 3;
  }, onError);
  repeat(async () => {
    await refresh();
    return 2000;
  }, onError);
}

if (utils.requireLogin()) {
  setupHeader();
  byId('search').addEventListener('input', () => session && render());
  byId('roster').addEventListener('click', ({ target }) => {
    if (!target.dataset.student) return;
    runAction(target, async () => {
      const { student, status } = target.dataset;
      // Show it at once. The refresh takes it back if it couldn't be saved.
      Object.assign(session.roster.find((r) => r.user_id === Number(student)), { status, method: 'manual' });
      session.present_count = session.roster.filter((r) => r.status === 'present').length;
      utils.remember(path, session);
      render();
      try {
        await utils.api(`${path}/attendance/${student}`, { method: 'PUT', body: { status } });
      } finally {
        await refresh();
      }
    });
  });
  byId('end').addEventListener('click', () => {
    const missing = session.roster.filter((r) => !r.status).length;
    confirmAction({
      title: 'End this session?',
      text: missing
        ? `${missing} student${missing === 1 ? ' has' : 's have'} not checked in and will be marked absent. You can change marks later.`
        : 'Everyone has a mark. You can change marks later.',
      label: 'End session',
    }, async () => {
      await utils.api(`${path}/end`, { method: 'POST' });
      utils.forget(path);
      utils.forget('/classes');
      running = false;
      window.dispatchEvent(new Event('session-ended'));
      window.location.href = `class.html?id=${session.class_id}`;
    });
  });

  let started = false;
  load({}, () => {
    if (started) return;
    started = true;
    const open = !session.ended_at;
    byId('title').textContent = session.topic || 'Attendance';
    byId('about').textContent = `${session.class_name}, ${session.group_name || 'whole class'}${open ? '' : '. This session has ended.'}`;
    byId('back').href = `class.html?id=${session.class_id}`;
    byId('end').hidden = !open;
    const live = open && session.method !== 'manual';
    byId('media').hidden = !live;
    byId('layout').classList.toggle('single', !live);
    if (live && session.method === 'face') runFace();
    if (live && session.method === 'qr') runQr();
  }).catch((error) => {
    byId('title').textContent = error.status === 404 ? 'Session not found' : 'Could not load this session';
    utils.showError(error);
  });
}
