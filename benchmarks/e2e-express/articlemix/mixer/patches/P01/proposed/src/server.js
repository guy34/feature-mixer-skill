'use strict';
const path = require('node:path');
const { createApp } = require('./app');
const { openDb } = require('./db');

const db = openDb(process.env.ARTICLEMIX_DB || path.join(__dirname, '..', 'data', 'articlemix.db'));
const app = createApp({ db, secret: process.env.ARTICLEMIX_SESSION_SECRET });
const port = Number(process.env.PORT || 3000);
app.listen(port, () => console.log(`ArticleMix on http://127.0.0.1:${port}`));
