'use strict';
// Sign-in, sign-out and the members-only guard (U01), adapted from Express examples/auth:
// authenticate() and restrict(), with JSON in and out and 401 instead of a redirect (an API).
const express = require('express');
const { checkPassword, hashPassword } = require('./passwords');

function addMember(db, username, password) {
  if (!username || !password) throw new Error('username and password are required');
  const { salt, hash } = hashPassword(password);
  return db.prepare('INSERT INTO member (username, salt, hash) VALUES (?, ?, ?)').run(username, salt, hash).lastInsertRowid;
}

function requireMember(req, res, next) {
  if (req.session && req.session.memberId) return next();
  res.status(401).json({ errors: { session: ['sign in first'] } });
}

function sessionsRouter(db) {
  const router = express.Router();

  router.post('/login', (req, res, next) => {
    const { username, password } = req.body || {};
    const m = username ? db.prepare('SELECT id, username, salt, hash FROM member WHERE username = ?').get(username) : null;
    if (!m || typeof password !== 'string' || !checkPassword(password, m.salt, m.hash)) {
      return res.status(401).json({ errors: { credentials: ['wrong username or password'] } });
    }
    req.session.regenerate((err) => { // a new session id on sign-in, against fixation (as in A)
      if (err) return next(err);
      req.session.memberId = m.id;
      req.session.username = m.username;
      res.json({ member: { username: m.username } });
    });
  });

  router.post('/logout', (req, res, next) => {
    req.session.destroy((err) => (err ? next(err) : res.status(204).end()));
  });

  router.get('/me', requireMember, (req, res) => res.json({ member: { username: req.session.username } }));
  return router;
}

module.exports = { sessionsRouter, requireMember, addMember };
