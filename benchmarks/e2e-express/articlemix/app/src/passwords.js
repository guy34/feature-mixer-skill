'use strict';
// Salted pbkdf2, as Express's auth example does with pbkdf2-password, but with node:crypto (D02).
const crypto = require('node:crypto');

const ITERATIONS = 210000;
const KEYLEN = 32;

function hashPassword(password, salt = crypto.randomBytes(16).toString('base64')) {
  const hash = crypto.pbkdf2Sync(password, salt, ITERATIONS, KEYLEN, 'sha512').toString('base64');
  return { salt, hash };
}

function checkPassword(password, salt, hash) {
  const got = Buffer.from(hashPassword(password, salt).hash, 'base64');
  const want = Buffer.from(hash, 'base64');
  return got.length === want.length && crypto.timingSafeEqual(got, want);
}

module.exports = { hashPassword, checkPassword };
