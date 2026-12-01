'use strict';
// Articles (U02 read, U03 write / edit / delete own), rebuilt from the rules of RealWorld's article.service.ts:
// title, description and body required (422); slug = slugify(title)-authorId, unique; author-only changes (403),
// 404 when missing; a new title gives a new slug; deleting an article deletes its comments (foreign key cascade).
const express = require('express');
const { requireMember } = require('./sessions');

function slugify(title) {
  return String(title).normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'article';
}

function invalid(res, errors) {
  return res.status(422).json({ errors });
}

const SELECT = 'SELECT a.id, a.slug, a.title, a.description, a.body, a.created_at AS createdAt, '
  + 'a.updated_at AS updatedAt, m.username AS author FROM article a JOIN member m ON m.id = a.author_id';

function articlesRouter(db) {
  const router = express.Router();
  const bySlug = (slug) => db.prepare(`${SELECT} WHERE a.slug = ?`).get(slug);

  router.get('/articles', (req, res) => {
    const limit = Math.min(Math.max(parseInt(req.query.limit, 10) || 20, 1), 100);
    const offset = Math.max(parseInt(req.query.offset, 10) || 0, 0);
    const where = req.query.author ? ' WHERE m.username = ?' : '';
    const args = req.query.author ? [req.query.author] : [];
    const articles = db.prepare(`${SELECT}${where} ORDER BY a.created_at DESC, a.id DESC LIMIT ? OFFSET ?`)
      .all(...args, limit, offset);
    const { n } = db.prepare(`SELECT count(*) AS n FROM article a JOIN member m ON m.id = a.author_id${where}`).get(...args);
    res.json({ articles, articlesCount: n });
  });

  router.get('/articles/:slug', (req, res) => {
    const article = bySlug(req.params.slug);
    if (!article) return res.status(404).json({ errors: { article: ['not found'] } });
    res.json({ article });
  });

  router.post('/articles', requireMember, (req, res) => {
    const { title, description, body } = req.body || {};
    for (const [k, v] of Object.entries({ title, description, body })) {
      if (!v || typeof v !== 'string') return invalid(res, { [k]: ["can't be blank"] });
    }
    const slug = `${slugify(title)}-${req.session.memberId}`;
    if (db.prepare('SELECT 1 FROM article WHERE slug = ?').get(slug)) return invalid(res, { title: ['must be unique'] });
    db.prepare('INSERT INTO article (slug, title, description, body, author_id) VALUES (?, ?, ?, ?, ?)')
      .run(slug, title, description, body, req.session.memberId);
    res.status(201).json({ article: bySlug(slug) });
  });

  function own(req, res) {
    const row = db.prepare('SELECT id, author_id FROM article WHERE slug = ?').get(req.params.slug);
    if (!row) { res.status(404).json({ errors: { article: ['not found'] } }); return null; }
    if (row.author_id !== req.session.memberId) { res.status(403).json({ errors: { article: ['not yours'] } }); return null; }
    return row;
  }

  router.put('/articles/:slug', requireMember, (req, res) => {
    const row = own(req, res);
    if (!row) return;
    const cur = db.prepare('SELECT title, description, body FROM article WHERE id = ?').get(row.id);
    const next = { ...cur };
    for (const k of ['title', 'description', 'body']) {
      if (req.body && k in req.body) {
        if (!req.body[k] || typeof req.body[k] !== 'string') return invalid(res, { [k]: ["can't be blank"] });
        next[k] = req.body[k];
      }
    }
    let slug = req.params.slug;
    if (next.title !== cur.title) {
      slug = `${slugify(next.title)}-${req.session.memberId}`;
      if (slug !== req.params.slug && db.prepare('SELECT 1 FROM article WHERE slug = ?').get(slug)) {
        return invalid(res, { title: ['must be unique'] });
      }
    }
    db.prepare("UPDATE article SET slug = ?, title = ?, description = ?, body = ?, updated_at = datetime('now') WHERE id = ?")
      .run(slug, next.title, next.description, next.body, row.id);
    res.json({ article: bySlug(slug) });
  });

  router.delete('/articles/:slug', requireMember, (req, res) => {
    const row = own(req, res);
    if (!row) return;
    db.prepare('DELETE FROM article WHERE id = ?').run(row.id);
    res.status(204).end();
  });

  return router;
}

module.exports = { articlesRouter, slugify };
