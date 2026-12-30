// The header of the pages for signed-in people.
import utils, { byId } from './utils.js';

export function setupHeader(current) {
  const link = (href, label) => `<a href="${href}" ${label === current ? 'aria-current="page"' : ''}>${label}</a>`;
  byId('header').innerHTML = `
    <div>
      <a class="brand" href="dashboard.html">Attendify</a>
      <nav>${link('dashboard.html', 'Classes')}${link('settings.html', 'Settings')}<button id="logout">Log out</button></nav>
    </div>`;
  byId('logout').addEventListener('click', () => utils.logout());
}
