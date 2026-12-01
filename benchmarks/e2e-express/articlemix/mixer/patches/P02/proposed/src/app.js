'use strict';
const express = require('express');
const session = require('express-session');
const { sessionsRouter } = require('./sessions');
const { articlesRouter } = require('./articles');
const { commentsRouter } = require('./comments');

function createApp({ db, secret }) {
  if (!secret) throw new Error('set ARTICLEMIX_SESSION_SECRET'); // D03: no literal fallback
  const app = express();
  app.disable('x-powered-by');
  app.use(express.json());
  app.use(session({ secret, resave: false, saveUninitialized: false, cookie: { httpOnly: true, sameSite: 'lax' } }));
  app.use('/api', sessionsRouter(db));
  app.use('/api', articlesRouter(db));
  app.use('/api', commentsRouter(db));
  app.use((err, req, res, next) => { // eslint-disable-line no-unused-vars
    if (err.type === 'entity.parse.failed') return res.status(400).json({ errors: { body: ['not valid JSON'] } });
    res.status(500).json({ errors: { server: ['unexpected error'] } });
  });
  return app;
}

module.exports = { createApp };
