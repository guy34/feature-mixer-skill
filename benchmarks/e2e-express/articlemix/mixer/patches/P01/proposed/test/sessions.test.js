'use strict';
// U01 member sessions (M01 sign in, M02 sign out, M03 members-only)
const test = require('node:test');
const assert = require('node:assert');
const { start, client } = require('./helpers');
const { createApp } = require('../src/app');
const { openDb } = require('../src/db');
const { checkPassword } = require('../src/passwords');

test('sign in, see who I am, sign out', async (t) => {
  const s = await start(); t.after(s.close);
  s.addMember('ann', 'secret');
  const c = client(s.base);
  assert.strictEqual((await c('GET', '/api/me')).status, 401);
  const login = await c('POST', '/api/login', { username: 'ann', password: 'secret' });
  assert.strictEqual(login.status, 200);
  assert.deepStrictEqual(login.json, { member: { username: 'ann' } });
  assert.strictEqual((await c('GET', '/api/me')).json.member.username, 'ann');
  assert.strictEqual((await c('POST', '/api/logout')).status, 204);
  assert.strictEqual((await c('GET', '/api/me')).status, 401);
});

test('wrong username or password: 401 and no session', async (t) => {
  const s = await start(); t.after(s.close);
  s.addMember('ann', 'secret');
  for (const body of [{ username: 'ann', password: 'nope' }, { username: 'zed', password: 'secret' }, {}]) {
    const c = client(s.base);
    const r = await c('POST', '/api/login', body);
    assert.strictEqual(r.status, 401);
    assert.strictEqual((await c('GET', '/api/me')).status, 401);
  }
});

test('sign-in regenerates the session id', async (t) => {
  const s = await start(); t.after(s.close);
  s.addMember('ann', 'secret');
  const c = client(s.base);
  await c('POST', '/api/login', { username: 'ann', password: 'nope' });
  const first = (await c('POST', '/api/login', { username: 'ann', password: 'secret' })).cookie;
  await c('POST', '/api/logout');
  const second = (await c('POST', '/api/login', { username: 'ann', password: 'secret' })).cookie;
  assert.ok(first && second && first.split(';')[0] !== second.split(';')[0]);
});

test('passwords are stored salted and hashed', async (t) => {
  const s = await start(); t.after(s.close);
  s.addMember('ann', 'secret');
  s.addMember('bob', 'secret');
  const rows = s.db.prepare('SELECT salt, hash FROM member ORDER BY id').all();
  assert.notStrictEqual(rows[0].hash, 'secret');
  assert.notStrictEqual(rows[0].hash, rows[1].hash); // different salts
  assert.ok(checkPassword('secret', rows[0].salt, rows[0].hash));
  assert.ok(!checkPassword('Secret', rows[0].salt, rows[0].hash));
});

test('no session secret: the app refuses to start', () => {
  assert.throws(() => createApp({ db: openDb(':memory:'), secret: '' }), /ARTICLEMIX_SESSION_SECRET/);
});
