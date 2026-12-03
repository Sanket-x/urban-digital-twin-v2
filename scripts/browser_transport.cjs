const { spawn } = require('node:child_process');
const { createInterface } = require('node:readline');
const { resolve } = require('node:path');

const root = resolve(__dirname, '..');
const origin = 'http://udt.test';

function createBrowserTransport({ desktop = false } = {}) {
  const args = ['-u', 'scripts/browser_asgi_bridge.py'];
  if (desktop) args.push('--desktop');
  const backend = spawn(resolve(root, '.venv/Scripts/python.exe'), args, {
    cwd: root, stdio: ['pipe', 'pipe', 'inherit'], windowsHide: true,
  });
  let failure;
  let nextId = 0;
  const pending = new Map();

  function fail(error) {
    failure = error;
    for (const waiter of pending.values()) {
      clearTimeout(waiter.timer);
      waiter.reject(error);
    }
    pending.clear();
  }

  createInterface({ input: backend.stdout }).on('line', line => {
    let reply;
    try {
      reply = JSON.parse(line);
    } catch {
      console.error(line);
      return;
    }
    const waiter = pending.get(reply.id);
    if (!waiter) return;
    pending.delete(reply.id);
    clearTimeout(waiter.timer);
    if (reply.error) waiter.reject(new Error(reply.error));
    else waiter.resolve(reply);
  });
  backend.on('exit', code => fail(new Error(`The local API process exited (${code})`)));
  backend.on('error', fail);
  backend.stdin.on('error', fail);

  function requestApp(path, method = 'GET', body = null) {
    if (failure) return Promise.reject(failure);
    return new Promise((resolve, reject) => {
      const id = ++nextId;
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(new Error(`The local API did not respond at ${path}`));
      }, 90000);
      pending.set(id, { resolve, reject, timer });
      backend.stdin.write(JSON.stringify({ id, method, path, body }) + '\n');
    });
  }

  return { requestApp, close: () => backend.stdin.end() };
}

module.exports = { createBrowserTransport, origin, root };
