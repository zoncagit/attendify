// Camera capture and the authenticated Socket.IO connection.
import CONFIG from './config.js';
import utils from './utils.js';

const FRAME_WIDTH = 640;

export async function startCamera(video, facingMode = 'user') {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error('The camera only works over HTTPS or on localhost.');
  }
  try {
    video.srcObject = await navigator.mediaDevices.getUserMedia({
      video: { facingMode, width: { ideal: 1280 }, height: { ideal: 720 } },
    });
  } catch (error) {
    throw new Error(error.name === 'NotAllowedError'
      ? 'Camera access was refused. Allow it in your browser and try again.'
      : 'The camera could not be started.');
  }
  await video.play();
}

export function stopCamera(video) {
  video.srcObject?.getTracks().forEach((track) => track.stop());
  video.srcObject = null;
}

export function captureFrame(video) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.min(FRAME_WIDTH, video.videoWidth);
  canvas.height = Math.round((canvas.width * video.videoHeight) / video.videoWidth);
  canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL('image/jpeg', 0.85);
}

export function connect() {
  const socket = window.io(CONFIG.API_URL || undefined, { auth: { token: utils.getAuthToken() } });
  return {
    /** Send an event and return the reply, or throw an Error with its message. */
    async request(event, data) {
      let reply;
      try {
        // The first request may have to wait for the model to load.
        reply = await socket.timeout(60000).emitWithAck(event, data);
      } catch {
        throw new Error('The server did not answer. Please try again.');
      }
      if (!reply.ok) throw new Error(reply.message);
      return reply;
    },
    close: () => socket.close(),
  };
}
