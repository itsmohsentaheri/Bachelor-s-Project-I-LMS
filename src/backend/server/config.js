const path = require('node:path');
const fsSync = require('node:fs');
const os = require('node:os');

const root = __dirname;
const projectRoot = path.resolve(root, '..', '..', '..');
function isProjectDirectory(directory) {
  return fsSync.existsSync(path.join(directory, 'src', 'agent', 'gen_graph', 'knowledge_graph'));
}

const projectCandidates = [
  process.env.BACHELOR_PROJECT_DIR,
  projectRoot,
  path.join(root, 'script', 'Bachelor-s-Project-I-LMS')
].filter(Boolean).map(directory => path.resolve(directory));
const project = projectCandidates.find(isProjectDirectory) || projectCandidates[0];
const maxUpload = 20 * 1024 * 1024;
const maxAgentRequest = 128 * 1024;

function envValue(name) {
  if (process.env[name]) return String(process.env[name]).trim();
  try {
    const contents = fsSync.readFileSync(path.join(project, '.env'), 'utf8');
    const match = contents.match(new RegExp(`^\\s*${name}\\s*=\\s*(.*?)\\s*$`, 'm'));
    return (match?.[1]?.replace(/^['\"]|['\"]$/g, '').trim()) || '';
  } catch { return ''; }
}
function configured(name) {
  const value = envValue(name);
  return Boolean(value) && value !== 'your-account-id' && value !== '<ACCOUNT_ID>';
}

function warnMissingConfiguration() {
  if (!configured('DATABASE_URL')) {
    console.warn('[config] DATABASE_URL is not set â€” uploads will fail until it is added to the project .env or the environment and the server is restarted.');
  }
  // Text generation and embeddings both use Cloudflare Workers AI.
  if (!configured('CLOUDFLARE_AUTH_TOKEN') && !configured('CLOUDFLARE_API_TOKEN')) {
    console.warn('[config] No Cloudflare API token is set â€” set CLOUDFLARE_AUTH_TOKEN in the project .env or the environment and restart the server.');
  }
  if (!configured('CLOUDFLARE_ACCOUNT_ID') && !configured('AGENT_CLOUDFLARE_ACCOUNT_ID')) {
    console.warn('[config] CLOUDFLARE_ACCOUNT_ID is not set â€” Cloudflare LLM calls will fail until it is added to the project .env or the environment and the server is restarted.');
  }
}

function findPython() {
  if (process.env.PYTHON) return process.env.PYTHON;
  const candidates = [];
  if (process.platform === 'win32') {
    candidates.push(path.join(project, '.venv', 'Scripts', 'python.exe'));
    candidates.push(path.join(os.homedir(), 'AppData', 'Local', 'Programs', 'Python', 'Python312', 'python.exe'));
  } else {
    candidates.push(path.join(project, '.venv', 'bin', 'python'));
    candidates.push(path.join(project, '.venv', 'bin', 'python3'));
  }
  for (const candidate of candidates) {
    try { if (fsSync.statSync(candidate).isFile()) return candidate; } catch { /* not present */ }
  }
  const names = process.platform === 'win32' ? ['python.exe', 'python3.exe'] : ['python3', 'python'];
  const dirs = (process.env.PATH || '').split(path.delimiter).filter(Boolean);
  for (const name of names) {
    for (const dir of dirs) {
      const candidate = path.join(dir, name);
      try { if (fsSync.statSync(candidate).isFile()) return candidate; } catch { /* not present */ }
    }
  }
  return names[names.length - 1]; // let spawn() surface a clear ENOENT if nothing exists
}

module.exports = { root, project, isProjectDirectory, maxUpload, maxAgentRequest, findPython, warnMissingConfiguration };
