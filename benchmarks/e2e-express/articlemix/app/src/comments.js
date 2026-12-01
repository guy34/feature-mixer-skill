'use strict';
// Comments (U04), rebuilt from RealWorld's getCommentsByArticle / addComment / deleteComment, with D05: someone
// else's comment answers 403 (RealWorld looked the comment up by id and author, so it answered 404), and a comment
// id that belongs to another article answers 404 (RealWorld ignored the slug).
const express = require('express');
const { requireMember } = require('./sessions');

function commentsRouter(db) {
  const router = express.Router();
  const article = (slug) => db.prepare('SELECT id FROM article WHERE slug = ?').get(slug);
  const notFound = (res, what) => res.status(404).json({ errors: { [what]: ['not found'] } });

  router.get('/articles/:slug/comments', (req, res) => {
    const a = article(req.params.slug);
    if (!a) return notFound(res, 'article');
    const comments = db.prepare('SELECT c.id, c.body, c.created_at AS createdAt, m.username AS author FROM comment c '
      + 'JOIN member m ON m.id = c.author_id WHERE c.article_id = ? ORDER BY c.created_at DESC, c.id DESC').all(a.id);
    res.json({ comments });
  });

  router.post('/articles/:slug/comments', requireMember, (req, res) => {
    const a = article(req.params.slug);
    if (!a) return notFound(res, 'article');
    const body = req.body && req.body.body;
    if (!body || typeof body !== 'string') return res.status(422).json({ errors: { body: ["can't be blank"] } });
    const id = db.prepare('INSERT INTO comment (body, article_id, author_id) VALUES (?, ?, ?)')
      .run(body, a.id, req.session.memberId).lastInsertRowid;
    res.status(201).json({ comment: { id: Number(id), body, author: req.session.username } });
  });

  router.delete('/articles/:slug/comments/:id', requireMember, (req, res) => {
    const a = article(req.params.slug);
    if (!a) return notFound(res, 'article');
    const c = db.prepare('SELECT id, author_id FROM comment WHERE id = ? AND article_id = ?').get(Number(req.params.id), a.id);
    if (!c) return notFound(res, 'comment');
    if (c.author_id !== req.session.memberId) return res.status(403).json({ errors: { comment: ['not yours'] } });
    db.prepare('DELETE FROM comment WHERE id = ?').run(c.id);
    res.status(204).end();
  });

  return router;
}

module.exports = { commentsRouter };
