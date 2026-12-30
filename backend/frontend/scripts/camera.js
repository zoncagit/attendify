// Camera capture and the Socket.IO connection to the recognition model.
import CONFIG from './config.js';
import utils from './utils.js';

const FRAME_WIDTH = 640;

export async function startCamera(video, facingMode = 'user') {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error('Browsers only allow the camera over HTTPS or on localhost.');
  }
  stopCamera(video);
  try {
    video.srcObject = await navigator.mediaDevices.getUserMedia({
      video: { facingMode, width: { ideal: 1280 }, height: { ideal: 720 } },
    });
  } catch (error) {
    const messages = {
      NotAllowedError: 'Camera access is blocked. Allow it in your browser, then reload the page.',
      NotFoundError: 'No camera found on this device.',
      NotReadableError: 'Another app is using the camera. Close it, then reload the page.',
    };
    throw new Error(messages[error.name] || `The camera could not be started (${error.name}).`);
  }
  await video.play();
}

export function stopCamera(video) {
  video.srcObject?.getTracks().forEach((track) => track.stop());
  video.srcObject = null;
}

/** The current picture as JPEG bytes. */
export async function captureFrame(video) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.min(FRAME_WIDTH, video.videoWidth);
  canvas.height = Math.round((canvas.width * video.videoHeight) / video.videoWidth);
  canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.85));
  return blob.arrayBuffer();
}

/** Wait until the server has loaded the model. Throws if it can't. */
export async function modelReady(onWaiting) {
  for (;;) {
    const response = await fetch(`${CONFIG.API_URL}/health`).catch(() => null);
    const status = (await response?.json().catch(() => null))?.face_recognition;
    if (status === 'ready') return;
    if (status === 'unavailable') {
      throw new Error('The server could not load the recognition model. Its log says why.');
    }
    if (!status) throw new Error('The server is not answering.');
    onWaiting();
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}

/**
 * Connect to the server. `element` always shows the state of the connection.
 * It reconnects by itself; `request` waits for that for a few seconds.
 */
export function connect(element) {
  const show = (text, state) => {
    element.textContent = text;
    element.className = `connection small ${state}`;
  };
  const socket = window.io(CONFIG.API_URL || window.location.origin, {
    auth: { token: utils.getAuthToken() },
    transports: ['websocket', 'polling'],
    tryAllTransports: true, // fall back where WebSockets are blocked
  });
  show('Connecting to the server', '');
  socket.on('connect', () => show('Connected', 'on'));
  socket.on('disconnect', (reason) => {
    if (reason !== 'io client disconnect') show('Connection lost. Reconnecting', 'off');
  });
  socket.on('connect_error', (error) => {
    // Refused by the server, as opposed to not reaching it.
    if (error.message === 'Please log in again.') utils.goToLogin();
    else show('Cannot connect to the server. Retrying', 'off');
  });

  const connected = () => socket.connected || new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      socket.off('connect', done);
      reject(new Error('Not connected to the server.'));
    }, 8000);
    function done() {
      clearTimeout(timer);
      resolve();
    }
    socket.once('connect', done);
  });

  return {
    /** Send an event and return the reply. Throws an Error with a message to show. */
    async request(event, data) {
      await connected();
      let reply;
      try {
        reply = await socket.timeout(30000).emitWithAck(event, data);
      } catch {
        throw new Error('The server took too long to answer.');
      }
      if (!reply.ok) throw new Error(reply.message);
      return reply;
    },
    close: () => socket.close(),
  };
}
