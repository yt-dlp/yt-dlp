'use strict';
// Minimal yt-dlp web UI. Zero npm dependencies.
const http = require('http');
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

const PORT = parseInt(process.env.PORT || '8080', 10);
const HOST = process.env.HOST || '0.0.0.0';
const DL_DIR = path.resolve(process.env.DOWNLOAD_DIR || '/downloads');
const HOST_DL_DIR = process.env.HOST_DOWNLOAD_DIR || DL_DIR; // shown in the UI
const MAX_PARALLEL = parseInt(process.env.MAX_PARALLEL || '3', 10);
const IN_DOCKER = fs.existsSync('/.dockerenv');
const PYTHON = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const REPO_ROOT = path.resolve(__dirname, '..');

fs.mkdirSync(DL_DIR, { recursive: true });

const MODES = {
  best: ['-f', 'bv*+ba/b', '--merge-output-format', 'mp4'],
  '720p': ['-f', 'bv*[height<=720]+ba/b[height<=720]/b', '--merge-output-format', 'mp4'],
  audio: ['-x', '--audio-format', 'mp3'],
};

let nextId = 1;
const jobs = [];
const clients = new Set();

function publicJob(j) {
  const { id, url, mode, status, percent, speed, eta, title, file, error } = j;
  return { id, url, mode, status, percent, speed, eta, title, file, error };
}
function broadcast(j) {
  const data = `data: ${JSON.stringify(publicJob(j))}\n\n`;
  for (const c of clients) c.write(data);
}

function startNext() {
  const running = jobs.filter(j => j.status === 'downloading').length;
  const queued = jobs.filter(j => j.status === 'queued');
  for (let i = 0; i < queued.length && running + i < MAX_PARALLEL; i++) run(queued[i]);
}

function run(job) {
  job.status = 'downloading';
  broadcast(job);
  const args = [
    '-m', 'yt_dlp', '--no-playlist', '--no-warnings', '--newline', '-N', '4',
    '--progress', // --print implies --quiet, which would hide progress
    '--js-runtimes', 'node', '--no-mtime',
    '--progress-template', 'download:PROG|%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s',
    '--print', 'before_dl:TITLE|%(title)s',
    '--print', 'after_move:FILE|%(filepath)s',
    ...MODES[job.mode],
    '-P', DL_DIR, '-o', '%(title).150B [%(id)s].%(ext)s',
    '--', job.url,
  ];
  const p = spawn(PYTHON, args, { cwd: REPO_ROOT, env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' } });
  let errBuf = '';
  let buf = '';
  p.stdout.setEncoding('utf8');
  p.stdout.on('data', chunk => {
    buf += chunk;
    const lines = buf.split(/\r?\n/);
    buf = lines.pop();
    for (const line of lines) {
      if (line.startsWith('PROG|')) {
        const [, pct, speed, eta] = line.split('|');
        job.percent = parseFloat(pct) || job.percent;
        job.speed = speed.trim(); job.eta = eta.trim();
      } else if (line.startsWith('TITLE|')) job.title = line.slice(6);
      else if (line.startsWith('FILE|')) job.file = path.basename(line.slice(5));
      else continue;
      broadcast(job);
    }
  });
  p.stderr.setEncoding('utf8');
  p.stderr.on('data', d => { errBuf = (errBuf + d).slice(-2000); });
  p.on('error', e => { job.status = 'error'; job.error = `Could not start yt-dlp: ${e.message}`; broadcast(job); startNext(); });
  p.on('close', code => {
    if (job.status !== 'error') {
      if (code === 0) { job.status = 'done'; job.percent = 100; }
      else { job.status = 'error'; job.error = (errBuf.trim().split('\n').pop() || `exit code ${code}`); }
      broadcast(job);
    }
    startNext();
  });
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let b = '';
    req.on('data', d => { b += d; if (b.length > 1e6) { reject(new Error('too large')); req.destroy(); } });
    req.on('end', () => resolve(b));
  });
}
function json(res, code, obj) {
  res.writeHead(code, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify(obj));
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://x');
  try {
    if (req.method === 'GET' && url.pathname === '/') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      return fs.createReadStream(path.join(__dirname, 'index.html')).pipe(res);
    }
    if (req.method === 'GET' && url.pathname === '/api/events') {
      res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', Connection: 'keep-alive' });
      res.write(`event: init\ndata: ${JSON.stringify({ dir: HOST_DL_DIR, canOpen: !IN_DOCKER, jobs: jobs.map(publicJob) })}\n\n`);
      clients.add(res);
      req.on('close', () => clients.delete(res));
      return;
    }
    if (req.method === 'POST' && url.pathname === '/api/download') {
      const { urls, mode } = JSON.parse(await readBody(req) || '{}');
      if (!MODES[mode]) return json(res, 400, { error: 'bad mode' });
      const list = (Array.isArray(urls) ? urls : []).map(u => String(u).trim()).filter(u => /^https?:\/\//i.test(u));
      for (const u of list) {
        const job = { id: nextId++, url: u, mode, status: 'queued', percent: 0, speed: '', eta: '', title: '', file: '', error: '' };
        jobs.push(job); broadcast(job);
      }
      startNext();
      return json(res, 200, { queued: list.length });
    }
    if (req.method === 'POST' && url.pathname === '/api/clear') {
      // Requiring JSON stops other websites from calling this cross-origin.
      if (req.headers['content-type'] !== 'application/json') return json(res, 415, { error: 'JSON required' });
      const { deleteFiles } = JSON.parse(await readBody(req) || '{}');
      const ids = [];
      let failed = 0;
      // Backwards so splicing is safe. Queued and downloading jobs are kept.
      for (let i = jobs.length - 1; i >= 0; i--) {
        const j = jobs[i];
        if (j.status !== 'done' && j.status !== 'error') continue;
        // Only files listed here are deleted: DL_DIR may hold the user's other files.
        if (deleteFiles === true && j.file) {
          try { fs.rmSync(path.join(DL_DIR, j.file), { force: true }); }
          catch { failed++; continue; }
        }
        ids.push(j.id);
        jobs.splice(i, 1);
      }
      for (const c of clients) c.write(`event: cleared\ndata: ${JSON.stringify(ids)}\n\n`);
      return json(res, 200, { cleared: ids.length, failed });
    }
    if (req.method === 'POST' && url.pathname === '/api/open-folder') {
      if (IN_DOCKER) return json(res, 400, { error: 'Cannot open folders from inside Docker' });
      const [cmd, a] = process.platform === 'win32' ? ['explorer', [DL_DIR]]
        : process.platform === 'darwin' ? ['open', [DL_DIR]] : ['xdg-open', [DL_DIR]];
      spawn(cmd, a, { detached: true, stdio: 'ignore' }).unref();
      return json(res, 200, { ok: true });
    }
    if (req.method === 'GET' && url.pathname.startsWith('/files/')) {
      const name = decodeURIComponent(url.pathname.slice(7));
      const full = path.resolve(DL_DIR, name);
      if (!full.startsWith(DL_DIR + path.sep) || !fs.existsSync(full) || !fs.statSync(full).isFile()) {
        res.writeHead(404); return res.end('not found');
      }
      res.writeHead(200, {
        'Content-Length': fs.statSync(full).size,
        'Content-Disposition': `attachment; filename*=UTF-8''${encodeURIComponent(path.basename(full))}`,
      });
      return fs.createReadStream(full).pipe(res);
    }
    res.writeHead(404); res.end('not found');
  } catch (e) {
    json(res, 500, { error: String(e.message || e) });
  }
});

server.listen(PORT, HOST, () => console.log(`yt-dlp UI on http://${HOST}:${PORT}  (downloads: ${DL_DIR})`));
