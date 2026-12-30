import utils, { byId } from './utils.js';
import { setupHeader } from './layout.js';
import { captureFrame, connect, modelReady, startCamera, stopCamera } from './camera.js';

const STEPS = ['Look straight at the camera.', 'Turn your head slightly left.', 'Turn your head slightly right.'];
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

if (utils.requireLogin()) {
  setupHeader();
  const video = byId('video');
  const button = byId('capture');
  const socket = connect(byId('connection'));
  const say = (text, failed = false) => {
    byId('status').textContent = text;
    byId('status').className = failed ? 'error' : 'notice';
  };

  const run = async () => {
    if (!video.srcObject) {
      await startCamera(video);
      byId('cameraMessage').hidden = true;
      button.textContent = 'Take 3 photos';
      say('Put your face in the middle of the picture, in good light.');
      return;
    }
    const images = [];
    for (const [i, step] of STEPS.entries()) {
      say(`Photo ${i + 1} of ${STEPS.length}. ${step}`);
      await wait(2000);
      images.push(await captureFrame(video));
    }
    await modelReady(() => say('Loading the recognition model. This takes a few seconds.'));
    say('Saving.');
    await socket.request('setup_face', { images });
    utils.forget(); // others now see that the face is set up
    stopCamera(video);
    socket.close();
    byId('camera').hidden = true;
    button.hidden = true;
    byId('skip').textContent = 'Go to your classes';
    say('Your face is set up. You can now check in by looking at the camera.');
  };

  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      await run();
    } catch (error) {
      say(error.message, true);
    } finally {
      button.disabled = false;
    }
  });
}
