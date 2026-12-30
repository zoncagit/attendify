// The app serves these pages itself, so the API is normally on the same
// address. Editor preview servers (Live Server uses ports 5500 and up) only
// serve files, so there the API is the app on port 8000.
const { protocol, hostname, port } = window.location;
const isPreviewServer = ['localhost', '127.0.0.1'].includes(hostname) && /^55\d\d$/.test(port);

const CONFIG = Object.freeze({
  // To host the pages somewhere else, put the app's address here and add the
  // address of the pages to CORS_ORIGINS.
  API_URL: isPreviewServer ? `${protocol}//${hostname}:8000` : '',
  TOKEN_KEY: 'attendify_token',
});

export default CONFIG;
