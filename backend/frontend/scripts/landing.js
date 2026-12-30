// The moving parts of the home page. Everything is drawn here, without libraries.
import { byId } from './utils.js';
import { TRIANGLES, VERTICES } from './face-mesh.js';

const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, t) => a + (b - a) * t;
const ease = (t) => t * t * (3 - 2 * t);

/** The same "random" numbers on every visit. */
function randomizer(seed) {
  let s = seed;
  return () => {
    s = (s * 16807) % 2147483647;
    return s / 2147483647;
  };
}

/** Fit a canvas to its element. Returns its context and size in CSS pixels. */
function fit(canvas) {
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  const { clientWidth: w, clientHeight: h } = canvas;
  canvas.width = Math.round(w * ratio);
  canvas.height = Math.round(h * ratio);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  return { ctx, w, h };
}

/** Call draw(seconds since the last frame) while the element is on screen. */
function whileVisible(element, draw) {
  let frame = 0;
  let last = 0;
  const loop = (now) => {
    draw(Math.min(0.05, (now - last) / 1000));
    last = now;
    frame = requestAnimationFrame(loop);
  };
  new IntersectionObserver(([entry]) => {
    cancelAnimationFrame(frame);
    if (!entry.isIntersecting) return;
    if (still) {
      draw(0);
    } else {
      last = performance.now();
      frame = requestAnimationFrame(loop);
    }
  }).observe(element);
}

// --- The lecture hall, seen from the front of the room ---
const NAMES = ['Amel B.', 'Karim D.', 'Lina H.', 'Yanis M.', 'Sara T.', 'Omar K.', 'Ines R.', 'Noah P.', 'Maya S.', 'Adam L.'];
const ROWS = 14;
const SWEEP = 4.2; // seconds for the light to cross the room

/** A person in a seat, drawn once and then only copied. */
function personSprite(present) {
  const canvas = document.createElement('canvas');
  canvas.width = 160;
  canvas.height = 160;
  const c = canvas.getContext('2d');
  const body = new Path2D();
  body.arc(80, 58, 17, 0, Math.PI * 2);
  body.moveTo(46, 122);
  body.bezierCurveTo(46, 92, 60, 82, 80, 82);
  body.bezierCurveTo(100, 82, 114, 92, 114, 122);
  body.closePath();
  if (present) {
    const fill = c.createLinearGradient(0, 40, 0, 122);
    fill.addColorStop(0, '#efe8ff');
    fill.addColorStop(0.45, '#a985ff');
    fill.addColorStop(1, '#5227c9');
    c.shadowColor = 'rgb(136 92 255 / 85%)';
    c.shadowBlur = 26;
    c.fillStyle = fill;
    c.fill(body);
  } else {
    c.fillStyle = 'rgb(150 130 210 / 9%)';
    c.fill(body);
    c.strokeStyle = 'rgb(176 160 230 / 34%)';
    c.lineWidth = 2;
    c.stroke(body);
  }
  return canvas;
}

function lectureHall(canvas, { full = false, onCount } = {}) {
  const random = randomizer(77);
  const lit = personSprite(true);
  const dark = personSprite(false);
  const seats = [];
  for (let row = ROWS - 1; row >= 0; row -= 1) { // back to front
    const radius = 7 + row * 1.35;
    const n = Math.floor(2.3 / (0.98 / radius));
    for (let i = 0; i < n; i += 1) {
      const angle = -1.15 + (2.3 * (i + 0.5)) / n;
      seats.push({ row, angle, x: radius * Math.sin(angle), y: row * 0.66, z: radius * Math.cos(angle), order: random(), on: full || still ? 1 : 0, present: false });
    }
  }
  // A few people are always missing.
  seats.forEach((s) => { s.present = (full || still) && s.order < 0.95; if (!s.present) s.on = 0; });

  let view = fit(canvas);
  let time = -0.4;
  let labels = [];
  let look = 0;
  let target = 0;
  const count = () => onCount?.(seats.filter((s) => s.present).length, seats.length);

  function place(s) {
    const x = s.x * Math.cos(look) - s.z * Math.sin(look);
    const z = s.x * Math.sin(look) + s.z * Math.cos(look);
    const focal = Math.max(view.w * 0.56, 520);
    s.sx = view.w / 2 + (focal * x) / z;
    s.sy = view.h * 0.7 - (focal * (s.y - 1.55)) / z;
    s.size = (focal * 1.25) / z;
  }

  function arrive(s) {
    s.present = true;
    count();
    if (s.row < 5 && Math.abs(s.sx - view.w / 2) < view.w * 0.42 && labels.length < 3
      && labels.every((l) => Math.abs(l.seat.sx - s.sx) > 150)) {
      labels.push({ seat: s, name: NAMES[Math.floor(s.order * 997) % NAMES.length], age: 0 });
    }
  }

  function draw(dt) {
    const { ctx, w, h } = view;
    ctx.clearRect(0, 0, w, h);
    time += dt;
    look = lerp(look, target, 0.05);
    const pass = Math.floor(time / SWEEP);
    const sweeping = !full && !still && time > 0 && pass < 2;
    const progress = (time % SWEEP) / SWEEP;
    const beam = lerp(-1.2, 1.2, pass % 2 ? 1 - progress : progress);

    seats.forEach((s) => {
      place(s);
      const passed = pass % 2 ? s.angle > beam : s.angle < beam;
      if (sweeping && !s.present && !s.touched && passed && s.order < (pass ? 0.95 : 0.7)) arrive(s);
      s.on = lerp(s.on, s.present ? 1 : 0, still ? 1 : 1 - Math.exp(-dt * 7));
      if (s.sx < -80 || s.sx > w + 80) return;
      const distance = 1 - (s.row / ROWS) * 0.5;
      const at = [s.sx - s.size / 2, s.sy - s.size / 2, s.size, s.size];
      if (s.on < 0.98) {
        ctx.globalAlpha = distance * (1 - s.on);
        ctx.drawImage(dark, ...at);
      }
      if (s.on > 0.02) {
        ctx.globalAlpha = distance * s.on * (0.93 + 0.07 * Math.sin(time * 1.3 + s.order * 40));
        ctx.drawImage(lit, ...at);
      }
      const near = Math.abs(s.angle - beam);
      if (sweeping && near < 0.05) { // brightest where the light is
        ctx.globalAlpha = (1 - near / 0.05) * 0.8;
        ctx.globalCompositeOperation = 'lighter';
        ctx.drawImage(lit, ...at);
        ctx.globalCompositeOperation = 'source-over';
      }
    });

    ctx.globalAlpha = 1;
    ctx.font = '600 13px -apple-system, BlinkMacSystemFont, Inter, sans-serif';
    labels = labels.filter((l) => l.age < 2.2);
    labels.forEach((l) => {
      l.age += dt;
      const width = ctx.measureText(l.name).width + 24;
      const y = l.seat.sy - l.seat.size * 0.36 - 26 - Math.min(1, l.age * 5) * 6;
      ctx.globalAlpha = clamp(Math.min(l.age * 6, (2.2 - l.age) * 3));
      ctx.fillStyle = '#f4f2f9';
      ctx.beginPath();
      ctx.roundRect(l.seat.sx - width / 2, y, width, 26, 13);
      ctx.fill();
      ctx.fillStyle = '#1b1230';
      ctx.fillText(l.name, l.seat.sx - width / 2 + 12, y + 17.5);
    });
    ctx.globalAlpha = 1;
  }

  window.addEventListener('resize', () => { view = fit(canvas); if (still) draw(0); });
  if (!still) window.addEventListener('pointermove', (e) => { target = (e.clientX / window.innerWidth - 0.5) * 0.09; });
  if (!full) {
    canvas.addEventListener('click', (e) => {
      const box = canvas.getBoundingClientRect();
      const [x, y] = [e.clientX - box.left, e.clientY - box.top];
      const hit = seats.findLast((s) => Math.hypot(s.sx - x, s.sy - y) < s.size * 0.3);
      if (!hit) return;
      hit.present = !hit.present;
      hit.touched = true;
      count();
      if (still) draw(0);
    });
  }
  count();
  whileVisible(canvas, draw);
}

// --- A scanned face that can turn into numbers ---

/** The face as points along horizontal scan lines, with the direction the surface faces. */
const { points: POINTS, corners: CORNERS, edges: EDGES } = (() => {
  const random = randomizer(5);
  const vertex = (i) => [VERTICES[i * 3] / 84, VERTICES[i * 3 + 1] / 84, VERTICES[i * 3 + 2] / 84 - 0.5];
  const normals = Array.from({ length: VERTICES.length / 3 }, () => [0, 0, 0]);
  const faces = [];
  for (let i = 0; i < TRIANGLES.length; i += 3) {
    const ids = TRIANGLES.slice(i, i + 3);
    const [a, b, c] = ids.map(vertex);
    const u = b.map((k, j) => k - a[j]);
    const v = c.map((k, j) => k - a[j]);
    const n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    ids.forEach((id) => n.forEach((k, j) => { normals[id][j] += k; }));
    faces.push(ids);
  }
  const corners = normals.map((n, i) => [...vertex(i), ...n.map((k) => k / (Math.hypot(...n) || 1))]);
  const points = [];
  const mix = (a, b, t) => a.map((k, i) => lerp(k, b[i], t));
  const gap = 0.0215;
  faces.forEach((ids) => {
    const t = ids.map((id) => corners[id]).sort((a, b) => a[1] - b[1]);
    for (let line = Math.ceil(t[0][1] / gap); line * gap < t[2][1]; line += 1) {
      const y = line * gap;
      const from = mix(t[0], t[2], (y - t[0][1]) / (t[2][1] - t[0][1]));
      const to = y < t[1][1] ? mix(t[0], t[1], (y - t[0][1]) / (t[1][1] - t[0][1])) : mix(t[1], t[2], (y - t[1][1]) / (t[2][1] - t[1][1] || 1));
      const steps = Math.hypot(to[0] - from[0], to[2] - from[2]) / 0.0125;
      for (let k = random(); k < steps; k += 1) {
        const q = mix(from, to, k / steps);
        points.push({ p: q.slice(0, 3), n: q.slice(3), r: random() });
      }
    }
  });
  const edges = new Map();
  faces.forEach((ids) => ids.forEach((id, i) => {
    const pair = [id, ids[(i + 1) % 3]].sort((a, b) => a - b);
    edges.set(pair.join(), pair);
  }));
  return { points, corners, edges: [...edges.values()] };
})();

const COLUMNS = 8;
const LINES = 13;
const VALUES = (() => {
  const random = randomizer(311);
  return Array.from({ length: COLUMNS * LINES }, () => {
    const v = random() * 0.5 - 0.25;
    return (v < 0 ? '\u2212' : '\u2002') + Math.abs(v).toFixed(3);
  });
})();

/** Returns draw(turn, options). Morph goes from 0, the face, to 1, only numbers. */
function scannedFace(canvas) {
  let view = fit(canvas);
  window.addEventListener('resize', () => { view = fit(canvas); });
  const shades = Array.from({ length: 9 }, () => []);
  const strokes = Array.from({ length: 9 }, () => []);

  return (turn, { morph = 0, scan = null, size = 1 } = {}) => {
    const { ctx, w, h } = view;
    ctx.clearRect(0, 0, w, h);
    const scale = Math.min(w / 2, h / 2.35) * size;
    const [cx, cy] = [w / 2, h * 0.5];
    const [sin, cos] = [Math.sin(turn), Math.cos(turn)];
    const gridW = Math.min(w * 0.92, 560);
    const gridH = Math.min(h * 0.86, gridW * 0.95);
    const spot = (i) => [
      cx - gridW / 2 + ((i % COLUMNS) + 0.5) * (gridW / COLUMNS),
      h / 2 - gridH / 2 + (Math.floor(i / COLUMNS) + 0.5) * (gridH / LINES),
    ];
    [...shades, ...strokes].forEach((s) => { s.length = 0; });
    // A strong light from the upper left, and a violet edge on the right.
    const lighting = (nx, ny, nz, y) => {
      const light = 0.12 + 0.95 * Math.max(0, nx * -0.6 + ny * 0.4 + nz * 0.68) ** 2 + 0.5 * Math.max(0, nx) * (1 - nz) ** 2;
      return clamp(light + (scan === null ? 0 : 0.9 * Math.exp(-(((y - scan) / 0.05) ** 2))));
    };

    POINTS.forEach(({ p, n, r }, i) => {
      const nz = n[2] * cos - n[0] * sin;
      if (nz < 0.02) return;
      const nx = n[0] * cos + n[2] * sin;
      const z = p[2] * cos - p[0] * sin;
      const near = 5 / (5 - z);
      let x = cx + (p[0] * cos + p[2] * sin) * scale * near;
      let y = cy - p[1] * scale * near;
      let light = lighting(nx, n[1], nz, p[1]) * 0.62;
      if (morph > 0) {
        const t = ease(clamp(morph * 1.9 - r * 0.75));
        const [gx, gy] = spot(Math.floor(r * VALUES.length));
        const swirl = Math.sin(t * Math.PI) * 60 * (((i * 7) % 11) / 11 - 0.5);
        x = lerp(x, gx + ((i % 9) - 4) * 4, t) + swirl;
        y = lerp(y, gy + ((i % 5) - 2) * 2, t) + swirl * 0.4;
        light *= 1 - clamp((t - 0.72) / 0.28);
      }
      if (light > 0.02) shades[Math.min(8, Math.floor(light * 9))].push(x, y);
    });
    const dot = clamp(scale / 165, 1.1, 2.3);
    shades.forEach((list, level) => {
      ctx.fillStyle = `rgb(${lerp(104, 240, level / 8)} ${lerp(62, 232, level / 8)} 255 / ${lerp(0.35, 1, level / 8)})`;
      for (let i = 0; i < list.length; i += 2) ctx.fillRect(list[i], list[i + 1], dot, dot);
    });

    const mesh = 1 - clamp(morph * 5); // the lines go first
    if (mesh > 0) {
      const flat = CORNERS.map(([x, y, z, nx, ny, nz]) => {
        const near = 5 / (5 - (z * cos - x * sin));
        const facing = nz * cos - nx * sin;
        return [cx + (x * cos + z * sin) * scale * near, cy - y * scale * near, facing, lighting(nx * cos + nz * sin, ny, facing, y)];
      });
      EDGES.forEach(([i, j]) => {
        const [a, b] = [flat[i], flat[j]];
        if (a[2] + b[2] > 0.1) strokes[Math.min(8, Math.floor((a[3] + b[3]) * 4.5))].push(a, b);
      });
      ctx.lineWidth = 1;
      strokes.forEach((list, level) => {
        ctx.strokeStyle = `rgb(${lerp(120, 236, level / 8)} ${lerp(82, 226, level / 8)} 255 / ${lerp(0.22, 0.8, level / 8) * mesh})`;
        ctx.beginPath();
        for (let i = 0; i < list.length; i += 2) {
          ctx.moveTo(list[i][0], list[i][1]);
          ctx.lineTo(list[i + 1][0], list[i + 1][1]);
        }
        ctx.stroke();
      });
      ctx.fillStyle = `rgb(244 238 255 / ${mesh})`;
      flat.forEach(([x, y, facing, light], i) => {
        if (facing > 0.1 && i % 3 === 0) {
          const radius = 0.7 + light * 1.5;
          ctx.fillRect(x - radius / 2, y - radius / 2, radius, radius);
        }
      });
    }

    if (morph > 0.45) {
      ctx.font = `500 ${Math.max(10, gridW / 40)}px ui-monospace, "SF Mono", Menlo, Consolas, monospace`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      VALUES.forEach((value, i) => {
        const t = clamp((morph - 0.45 - ((i * 37) % 100) / 400) * 4);
        ctx.fillStyle = `rgb(205 188 255 / ${t * (0.55 + 0.45 * ((i * 13) % 7 === 0))})`;
        ctx.fillText(value, ...spot(i));
      });
    }
  };
}

// --- Check in by face, QR code or hand ---
function setupMethods() {
  const stage = byId('stage');
  const steps = [...document.querySelectorAll('[data-step]')];
  const observer = new IntersectionObserver((entries) => entries.forEach((entry) => {
    if (!entry.isIntersecting) return;
    stage.dataset.show = entry.target.dataset.step;
    steps.forEach((s) => s.classList.toggle('current', s === entry.target));
  }), { rootMargin: window.innerWidth > 900 ? '-49% 0px -49%' : '-72% 0px -26%' });
  steps.forEach((s) => observer.observe(s));

  const draw = scannedFace(byId('faceCanvas'));
  let time = 0;
  whileVisible(byId('faceCanvas'), (dt) => {
    if (stage.dataset.show !== 'face') return;
    time += dt;
    const cycle = time % 6;
    const found = still || cycle > 2.4;
    byId('faceBox').classList.toggle('found', found);
    byId('faceName').textContent = found ? 'Lina H.' : 'Checking';
    draw(still ? -0.25 : Math.sin(time * 0.6) * 0.42, { scan: found ? null : 1.15 - cycle, size: 0.8 });
  });

  const codes = [...document.querySelectorAll('#codes path')];
  let shown = 0;
  if (!still) {
    setInterval(() => {
      codes[shown].classList.remove('shown');
      shown = (shown + 1) % codes.length;
      codes[shown].classList.add('shown');
    }, 2600);
  }
  byId('handList').addEventListener('click', ({ target }) => {
    const button = target.closest('button');
    if (!button) return;
    const present = button.getAttribute('aria-pressed') !== 'true';
    button.setAttribute('aria-pressed', present);
    button.textContent = present ? 'Present' : 'Absent';
  });
}

// --- A face becomes numbers, driven by scrolling ---
function setupPrivacy() {
  const section = byId('privacy');
  const draw = scannedFace(byId('morphCanvas'));
  let time = 0;
  let shown = 0;
  whileVisible(section, (dt) => {
    time += dt;
    const box = section.getBoundingClientRect();
    const progress = clamp(-box.top / Math.max(1, box.height - window.innerHeight));
    const morph = still ? 1 : clamp((progress - 0.12) / 0.62);
    shown = still ? morph : lerp(shown, morph, 1 - Math.exp(-dt * 9));
    section.classList.toggle('done', shown > 0.6);
    draw(-0.34 + Math.sin(time * 0.5) * 0.16, { morph: shown < 0.002 ? 0 : shown });
  });
}

// --- The register, which fills in as it scrolls into view ---
const REGISTER = [
  ['Amel Benali', 'PPPPAPPP'], ['Karim Diallo', 'PPEPPPPP'], ['Lina Haddad', 'PPPPPPPP'], ['Yanis Morel', 'PAPPPPPP'],
  ['Sara Tazi', 'PPPPPPEP'], ['Omar Kaya', 'PPPAPPPP'], ['Ines Roche', 'PPPPPPPP'],
];
const DAYS = ['3 Mar', '5 Mar', '10 Mar', '12 Mar', '17 Mar', '19 Mar', '24 Mar', '26 Mar'];
const KINDS = { P: ['present', 'Present', 'A'], A: ['absent', 'Absent', 'E'], E: ['excused', 'Excused', 'P'] };

function setupRegister() {
  const table = byId('demoRegister');
  table.innerHTML = `
    <thead><tr><th>Student</th>${DAYS.map((d) => `<th class="day">${d}</th>`).join('')}<th class="num">Attended</th></tr></thead>
    <tbody>${REGISTER.map(([name, marks], row) => `
      <tr><th>${name}</th>${[...marks].map((m, i) => `
        <td class="cell"><button class="mark ${KINDS[m][0]}" style="--i:${i * 3 + row}" data-mark="${m}" aria-label="${name}, ${DAYS[i]}: ${KINDS[m][1]}">${m}</button></td>`).join('')}
        <td class="num"></td></tr>`).join('')}
    </tbody>`;
  const total = (row) => {
    row.lastElementChild.textContent = `${row.querySelectorAll('[data-mark="P"]').length} of ${DAYS.length}`;
  };
  table.querySelectorAll('tbody tr').forEach(total);
  table.addEventListener('click', ({ target }) => {
    const { mark } = target.dataset;
    if (!mark) return;
    const next = KINDS[mark][2];
    target.dataset.mark = next;
    target.textContent = next;
    target.className = `mark ${KINDS[next][0]}`;
    target.setAttribute('aria-label', target.getAttribute('aria-label').replace(/: .*/, `: ${KINDS[next][1]}`));
    total(target.closest('tr'));
  });
}

setupRegister();
lectureHall(byId('hall'), {
  onCount: (present, all) => { byId('hallCount').textContent = `${present} of ${all} present`; },
});
lectureHall(byId('hallFull'), { full: true });
setupMethods();
setupPrivacy();

// Sections come in as they are reached. Without JavaScript they are simply there.
document.documentElement.classList.add('animated');
const reveal = new IntersectionObserver((entries) => entries.forEach((entry) => {
  if (!entry.isIntersecting) return;
  entry.target.classList.add('seen');
  reveal.unobserve(entry.target);
}), { threshold: 0.2 });
document.querySelectorAll('.reveal').forEach((e) => reveal.observe(e));
