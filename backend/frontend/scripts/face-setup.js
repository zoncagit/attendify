import utils from './utils.js';
import { captureFrame, connect, startCamera, stopCamera } from './camera.js';

const STEPS = ['Look straight at the camera', 'Turn your head slightly left', 'Turn your head slightly right'];
const byId = (id) => document.getElementById(id);
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function show(message, type = 'success') {
  byId('status').textContent = message;
  byId('status').className = type;
}

async function capture(video) {
  const images = [];
  for (const [i, step] of STEPS.entries()) {
    show(`${i + 1}/${STEPS.length}: ${step}`);
    await wait(2000);
    images.push(captureFrame(video));
  }
  return images;
}

if (utils.requireLogin()) {
  const video = byId('video');
  const socket = connect();

  byId('startButton').addEventListener('click', async () => {
    byId('startButton').disabled = true;
    try {
      await startCamera(video);
      byId('captureButton').disabled = false;
      show('Place your face in the middle of the picture, then press "Capture Face".');
    } catch (error) {
      byId('startButton').disabled = false;
      show(error.message, 'error');
    }
  });

  byId('captureButton').addEventListener('click', async () => {
    byId('captureButton').disabled = true;
    try {
      const images = await capture(video);
      show('Saving...');
      await socket.request('setup_face', { images });
      stopCamera(video);
      show('Your face is set up. Taking you to the dashboard...');
      setTimeout(() => { window.location.href = 'dashboard.html'; }, 1500);
    } catch (error) {
      show(error.message, 'error');
      byId('captureButton').disabled = false;
    }
  });
}
