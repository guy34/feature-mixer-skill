'use strict';
// npm run add-member -- <username>   (the password is read from ARTICLEMIX_NEW_PASSWORD; D04: none in code)
const path = require('node:path');
const { openDb } = require('../src/db');
const { addMember } = require('../src/sessions');

const username = process.argv[2];
const password = process.env.ARTICLEMIX_NEW_PASSWORD;
if (!username || !password) {
  console.error('usage: ARTICLEMIX_NEW_PASSWORD=... npm run add-member -- <username>');
  process.exit(2);
}
const db = openDb(process.env.ARTICLEMIX_DB || path.join(__dirname, '..', 'data', 'articlemix.db'));
addMember(db, username, password);
console.log(`added ${username}`);
