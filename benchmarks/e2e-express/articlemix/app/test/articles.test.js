'use strict';
// U02 read articles (M04, M05); U03 write, edit and delete own articles (M06, M07, M08)
const test = require('node:test');
const assert = require('node:assert');
const { start, client } = require('./helpers');

async function signedIn(s, name) {
  s.addMember(name, 'pw');
  const c = client(s.base);
  await c('POST', '/api/login', { username: name, password: 'pw' });
  return c;
}
const A = { title: 'Hello World', description: 'd', body: 'b' };

test('strangers read but cannot write', async (t) => {
  const s = await start(); t.after(s.close);
  const ann = await signedIn(s, 'ann');
  await ann('POST', '/api/articles', A);
  const anon = client(s.base);
  const list = await anon('GET', '/api/articles');
  assert.strictEqual(list.status, 200);
  assert.strictEqual(list.json.articlesCount, 1);
  assert.strictEqual((await anon('GET', '/api/articles/hello-world-1')).json.article.author, 'ann');
  for (const [m, u] of [['POST', '/api/articles'], ['PUT', '/api/articles/hello-world-1'], ['DELETE', '/api/articles/hello-world-1']]) {
    assert.strictEqual((await anon(m, u, A)).status, 401, `${m} ${u}`);
  }
});

test('write: required fields, slug from title and author, unique', async (t) => {
  const s = await start(); t.after(s.close);
  const ann = await signedIn(s, 'ann');
  for (const k of ['title', 'description', 'body']) {
    const r = await ann('POST', '/api/articles', { ...A, [k]: '' });
    assert.strictEqual(r.status, 422);
    assert.deepStrictEqual(r.json.errors, { [k]: ["can't be blank"] });
  }
  const r = await ann('POST', '/api/articles', A);
  assert.strictEqual(r.status, 201);
  assert.strictEqual(r.json.article.slug, 'hello-world-1');
  assert.deepStrictEqual((await ann('POST', '/api/articles', A)).json.errors, { title: ['must be unique'] });
  const bob = await signedIn(s, 'bob');
  assert.strictEqual((await bob('POST', '/api/articles', A)).json.article.slug, 'hello-world-2');
});

test('list newest first, filter by author, page', async (t) => {
  const s = await start(); t.after(s.close);
  const ann = await signedIn(s, 'ann');
  const bob = await signedIn(s, 'bob');
  await ann('POST', '/api/articles', { ...A, title: 'one' });
  await bob('POST', '/api/articles', { ...A, title: 'two' });
  await ann('POST', '/api/articles', { ...A, title: 'three' });
  s.db.exec("UPDATE article SET created_at = '2026-01-0' || id || ' 10:00:00'");
  const all = (await ann('GET', '/api/articles')).json;
  assert.deepStrictEqual(all.articles.map((a) => a.title), ['three', 'two', 'one']);
  assert.deepStrictEqual((await ann('GET', '/api/articles?author=ann')).json.articles.map((a) => a.title), ['three', 'one']);
  const page = (await ann('GET', '/api/articles?limit=1&offset=1')).json;
  assert.deepStrictEqual([page.articles.map((a) => a.title), page.articlesCount], [['two'], 3]);
});

test('missing article is 404', async (t) => {
  const s = await start(); t.after(s.close);
  const ann = await signedIn(s, 'ann');
  assert.strictEqual((await ann('GET', '/api/articles/nope')).status, 404);
  assert.strictEqual((await ann('PUT', '/api/articles/nope', A)).status, 404);
  assert.strictEqual((await ann('DELETE', '/api/articles/nope')).status, 404);
});

test('only the author edits or deletes; a new title gives a new slug', async (t) => {
  const s = await start(); t.after(s.close);
  const ann = await signedIn(s, 'ann');
  const bob = await signedIn(s, 'bob');
  await ann('POST', '/api/articles', A);
  assert.strictEqual((await bob('PUT', '/api/articles/hello-world-1', { body: 'x' })).status, 403);
  assert.strictEqual((await bob('DELETE', '/api/articles/hello-world-1')).status, 403);
  const r = await ann('PUT', '/api/articles/hello-world-1', { title: 'New Title' });
  assert.strictEqual(r.json.article.slug, 'new-title-1');
  assert.strictEqual((await ann('GET', '/api/articles/hello-world-1')).status, 404);
  assert.strictEqual((await ann('PUT', '/api/articles/new-title-1', { body: '' })).status, 422);
  assert.strictEqual((await ann('DELETE', '/api/articles/new-title-1')).status, 204);
  assert.strictEqual((await ann('GET', '/api/articles')).json.articlesCount, 0);
});
