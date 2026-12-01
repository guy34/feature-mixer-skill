'use strict';
// The core loop end to end (PRD journeys 1-4). features: M01-M11, level: journey
const test = require('node:test');
const assert = require('node:assert');
const { start, client } = require('./helpers');

test('journey: sign in, publish, read and comment, edit, tidy up, strangers read only', async (t) => {
  const s = await start(); t.after(s.close);
  s.addMember('ann', 'pw-a');
  s.addMember('bob', 'pw-b');
  const ann = client(s.base);
  const bob = client(s.base);
  const anon = client(s.base);
  assert.strictEqual((await ann('POST', '/api/login', { username: 'ann', password: 'pw-a' })).status, 200);
  const slug = (await ann('POST', '/api/articles', { title: 'Our plan', description: 'q4', body: 'ship it' })).json.article.slug;
  await bob('POST', '/api/login', { username: 'bob', password: 'pw-b' });
  assert.strictEqual((await bob('GET', `/api/articles/${slug}`)).json.article.body, 'ship it');
  await bob('POST', `/api/articles/${slug}/comments`, { body: 'agreed' });
  const mine = (await ann('POST', `/api/articles/${slug}/comments`, { body: 'thanks' })).json.comment.id;
  const renamed = (await ann('PUT', `/api/articles/${slug}`, { title: 'Our Q4 plan' })).json.article.slug;
  assert.strictEqual(renamed, 'our-q4-plan-1');
  assert.strictEqual((await ann('DELETE', `/api/articles/${renamed}/comments/${mine}`)).status, 204);
  const comments = (await anon('GET', `/api/articles/${renamed}/comments`)).json.comments;
  assert.deepStrictEqual(comments.map((c) => c.body), ['agreed']);
  assert.strictEqual((await anon('PUT', `/api/articles/${renamed}`, { body: 'x' })).status, 401);
  assert.strictEqual((await ann('POST', '/api/logout')).status, 204);
  assert.strictEqual((await ann('POST', '/api/articles', { title: 't', description: 'd', body: 'b' })).status, 401);
});
