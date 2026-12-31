const path = require('node:path');

const types = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.woff2': 'font/woff2',
  '.woff': 'font/woff',
  '.ttf': 'font/ttf'
};
const frontend = path.join('..', '..', 'frontend');
const publicFiles = new Map([
  ['/', path.join(frontend, 'index.html')],
  ['/index.html', path.join(frontend, 'index.html')],
  ['/styles.css', path.join(frontend, 'styles.css')],
  ...['base.css', 'shell.css', 'dashboard.css', 'learning.css', 'chat.css', 'library.css', 'graph.css', 'panels.css', 'responsive.css'].map(file => ['/styles/' + file, path.join(frontend, 'styles', file)]),
  ...[
    "core/i18n.js",
    "core/workspace-state.js",
    "shell/app-shell.js",
    "shell/app-events.js",
    "learning/course-api.js",
    "learning/lesson-rendering.js",
    "learning/assessments.js",
    "learning/question-history.js",
    "graph/layout.js",
    "graph/viewer.js",
    "learning/resource-discovery.js",
    "chat/conversations.js",
    "learning/course-navigation.js",
    "library/uploads.js",
    "library/files.js"
  ].map(file => ['/scripts/' + file, path.join(frontend, 'scripts', file)]),
  ['/scripts/elk-api.js', path.join(frontend, 'node_modules', 'elkjs', 'lib', 'elk-api.js')],
  ['/scripts/elk-worker.min.js', path.join(frontend, 'node_modules', 'elkjs', 'lib', 'elk-worker.min.js')]
]);

module.exports = { types, publicFiles };
