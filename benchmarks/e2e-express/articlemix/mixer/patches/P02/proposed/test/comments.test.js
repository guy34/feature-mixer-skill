'use strict';
// U04 comments (M09 read, M10 comment, M11 delete own)
const test = require('node:test');
const assert = require('node:assert');
const { start, client } = require('./helpers');

async function setup() {
  const s = await start();
  const who = {};
  for (const n of ['ann', 'bob']) {
    s.addMember(n, 'pw');
    who[n] = client(s.base);
    await who[n]('POST', '/api/login', { username: n, password: 'pw' });
  }
  await who.ann('POST', '/api/articles', { title: 'First', description: 'd', body: 'b' });
  await who.ann('POST', '/api/articles', { title: 'Second', description: 'd', body: 'b' });
  return { s, ...who };
}

test('everyone reads comments; members comment; body required', async (t) => {
  const { s, bob } = await setup(); t.after(s.close);
  const anon = client(s.base);
  assert.strictEqual((await anon('POST', '/api/articles/first-1/comments', { body: 'hi' })).status, 401);
  assert.strictEqual((await bob('POST', '/api/articles/first-1/comments', { body: '' })).status, 422);
  assert.strictEqual((await bob('POST', '/api/articles/nope/comments', { body: 'x' })).status, 404);
  const c = await bob('POST', '/api/articles/first-1/comments', { body: 'nice' });
  assert.strictEqual(c.status, 201);
  const list = await anon('GET', '/api/articles/first-1/comments');
  assert.deepStrictEqual(list.json.comments.map((x) => [x.body, x.author]), [['nice', 'bob']]);
  assert.strictEqual((await anon('GET', '/api/articles/nope/comments')).status, 404);
});

test("someone else's comment is 403; a comment of another article is 404 (D05)", async (t) => {
  const { s, ann, bob } = await setup(); t.after(s.close);
  const id = (await bob('POST', '/api/articles/first-1/comments', { body: 'mine' })).json.comment.id;
  assert.strictEqual((await ann('DELETE', `/api/articles/first-1/comments/${id}`)).status, 403);
  assert.strictEqual((await bob('DELETE', `/api/articles/second-1/comments/${id}`)).status, 404);
  assert.strictEqual((await bob('DELETE', '/api/articles/first-1/comments/999')).status, 404);
  assert.strictEqual((await bob('DELETE', `/api/articles/first-1/comments/${id}`)).status, 204);
  assert.strictEqual((await bob('GET', '/api/articles/first-1/comments')).json.comments.length, 0);
});

test('deleting an article deletes its comments', async (t) => {
  const { s, ann, bob } = await setup(); t.after(s.close);
  await bob('POST', '/api/articles/first-1/comments', { body: 'x' });
  await ann('DELETE', '/api/articles/first-1');
  assert.strictEqual(s.db.prepare('SELECT count(*) AS n FROM comment').get().n, 0);
});
