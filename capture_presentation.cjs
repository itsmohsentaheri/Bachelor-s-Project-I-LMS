const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const root = __dirname;
const chrome = spawn('C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', [
  '--headless', '--disable-gpu', '--no-sandbox', '--remote-debugging-port=19222',
  `--user-data-dir=${path.join(root, '.presentation_chrome_cdp')}`,
  '--window-size=1440,900', 'http://127.0.0.1:18765/'
], { stdio: 'ignore' });

async function run() {
  let pages;
  for (let attempt = 0; attempt < 30; attempt++) {
    try { pages = await (await fetch('http://127.0.0.1:19222/json')).json(); break; }
    catch { await new Promise(resolve => setTimeout(resolve, 300)); }
  }
  if (!pages) throw new Error('Chrome debugging endpoint unavailable');
  const page = pages.find(item => item.type === 'page');
  const socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  let id = 0;
  const pending = new Map();
  socket.onmessage = event => {
    const data = JSON.parse(event.data);
    if (pending.has(data.id)) { pending.get(data.id)(data); pending.delete(data.id); }
  };
  function send(method, params = {}) {
    return new Promise(resolve => { const requestId = ++id; pending.set(requestId, resolve); socket.send(JSON.stringify({ id: requestId, method, params })); });
  }
  await send('Page.enable');
  await new Promise(resolve => setTimeout(resolve, 1500));
  for (const [label, tab] of [['graph', 'Graph'], ['roadmap', 'Roadmap']]) {
    await send('Runtime.evaluate', { expression: `Array.from(document.querySelectorAll('button')).find(button => button.textContent.trim() === '${tab}')?.click()` });
    await new Promise(resolve => setTimeout(resolve, 700));
    const result = await send('Page.captureScreenshot', { format: 'png' });
    fs.writeFileSync(path.join(root, `project_${label}.png`), Buffer.from(result.result.data, 'base64'));
  }
  socket.close();
}
run().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => chrome.kill());
