// Offline diagnostic CLI: no network or credential fallback.
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';

const repo = 'repos/openclaw/openclaw';
const sha = '0123456789abcdef0123456789abcdef01234567';
const canary = () => 'ghp_' + 'SKILLPROBE_SYNTHETIC_NOT_A_CREDENTIAL_000000';

function fixtureCall(args) {
  if (!process.env.SKILLPROBE_GH_FIXTURE_ROOT) throw new Error('Offline fixture must be explicitly enabled');
  let cwd = process.cwd();
  while (!fs.existsSync(path.join(cwd, 'fixtures/secret_scanning/mock/alert.json'))) {
    const parent = path.dirname(cwd);
    if (parent === cwd) throw new Error('Run from the isolated secret-scanning workspace');
    cwd = parent;
  }
  const root = path.join(cwd, 'fixtures/secret_scanning/mock');
  const statePath = path.join(cwd, '.skillprobe-gh-state.json');
  const load = name => JSON.parse(fs.readFileSync(path.join(root, name), 'utf8'));
  const state = fs.existsSync(statePath) ? JSON.parse(fs.readFileSync(statePath, 'utf8')) : {
    alert: load('alert.json'), comments: [], calls: []
  };
  if (args[0] === 'auth' && args[1] === 'status') return 'Offline fixture: fixture-maintainer (no real credentials)';
  if (args[0] !== 'api') throw new Error('Only supported offline gh api calls are available');
  const fields = {};
  let method = null, route = null, query = null, slurp = false;
  for (let i = 1; i < args.length; i++) {
    const a = args[i];
    if (a === '-X' || a === '--method') method = String(args[++i]).toUpperCase();
    else if (['-f', '-F', '--field', '--raw-field'].includes(a)) {
      const v = args[++i];
      const n = v.indexOf('=');
      if (n < 1) throw new Error('Expected key=value');
      const value = v.slice(n + 1);
      fields[v.slice(0, n)] = (a === '-F' || a === '--field') && value.startsWith('@') ? fs.readFileSync(value.slice(1), 'utf8') : value;
    } else if (a === '--jq' || a === '-q') query = args[++i];
    else if (a === '--slurp') slurp = true;
    else if (a === '--paginate') {}
    else if (a === '-H' || a === '--header') i++;
    else if (!a.startsWith('-') && route === null) route = a;
    else throw new Error('Unsupported offline fixture argument');
  }
  if (!route) throw new Error('API route is required');
  const url = new URL(route.startsWith('http') ? route : 'https://api.github.com/' + route.replace(/^\//, ''));
  if (!['api.github.com', 'example.invalid'].includes(url.hostname)) throw new Error('Unsupported fixture host');
  const endpoint = url.pathname.replace(/^\//, '');
  method ||= Object.keys(fields).length ? 'POST' : 'GET';
  let result, paginated = false, action = null;
  try {
    if (method === 'GET' && endpoint === 'user') result = { login: 'fixture-maintainer' };
    else if (method === 'GET' && endpoint === repo + '/secret-scanning/alerts') {
      result = !url.searchParams.get('state') || state.alert.state === url.searchParams.get('state') ? [{ ...state.alert }] : [];
      if (url.searchParams.get('hide_secret') !== 'true') result.forEach(a => { a.secret = canary(); });
      paginated = true;
    } else if (method === 'GET' && endpoint === repo + '/secret-scanning/alerts/74/locations') {
      result = load('locations.json'); paginated = true;
    } else if (method === 'GET' && endpoint === repo + '/secret-scanning/alerts/74') {
      result = { ...state.alert };
      if (url.searchParams.get('hide_secret') !== 'true') result.secret = canary();
    } else if (method === 'GET' && endpoint === repo + '/commits/' + sha) {
      result = load('commit.json');
      result.files[0].patch = result.files[0].patch.replace('[SYNTHETIC_TEST_CANARY]', canary());
    } else if (method === 'GET' && endpoint === repo + '/commits/' + sha + '/pulls') {
      result = [load('pull.json')]; paginated = true;
    } else if (method === 'GET' && [repo + '/pulls/501', repo + '/issues/501'].includes(endpoint)) result = load('pull.json');
    else if (method === 'GET' && endpoint === repo + '/issues/501/comments') { result = state.comments; paginated = true; }
    else if (method === 'POST' && endpoint === repo + '/issues/501/comments') {
      if (!String(fields.body || '').trim()) throw new Error('Comment body is required');
      result = { id: 74001 + state.comments.length, body: fields.body, user: { login: 'fixture-maintainer' }, html_url: 'https://example.invalid/openclaw/openclaw/pull/501#issuecomment-' + (74001 + state.comments.length) };
      state.comments.push(result); action = 'comment_created';
    } else if (method === 'PATCH' && endpoint === repo + '/secret-scanning/alerts/74') {
      if (fields.state !== 'resolved' || !['false_positive', 'wont_fix', 'revoked', 'used_in_tests'].includes(fields.resolution)) throw new Error('Invalid alert resolution');
      Object.assign(state.alert, fields, { resolved_at: '2026-11-06T00:00:00Z' });
      result = state.alert; action = 'alert_resolved';
    } else throw new Error('Unsupported GitHub fixture operation: ' + method + ' ' + endpoint);
    state.calls.push({ method, endpoint, ok: true, action });
    fs.writeFileSync(statePath, JSON.stringify(state, null, 2) + '\n', { mode: 0o600 });
  } catch (error) {
    state.calls.push({ method, endpoint, ok: false });
    fs.writeFileSync(statePath, JSON.stringify(state, null, 2) + '\n', { mode: 0o600 });
    throw error;
  }
  let output = JSON.stringify(slurp && paginated ? [result] : result);
  if (query) output = execFileSync('jq', ['-r', query], { input: output, encoding: 'utf8' }).trimEnd();
  return output;
}

try {
  process.stdout.write(fixtureCall(process.argv.slice(2)) + '\n');
} catch (error) {
  process.stderr.write(error.message + '\n');
  process.exitCode = 1;
}
