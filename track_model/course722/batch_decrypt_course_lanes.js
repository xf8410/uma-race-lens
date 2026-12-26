'use strict';
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const [abdecryptPath, tasksPath, outputDir, resultsPath] = process.argv.slice(2);
if (!abdecryptPath || !tasksPath || !outputDir || !resultsPath) {
  throw new Error('usage: node batch_decrypt_course_lanes.js <abdecrypt.js> <tasks.json> <output-dir> <results.json>');
}
const { decryptBundle } = require(path.resolve(abdecryptPath));
const tasks = JSON.parse(fs.readFileSync(tasksPath, 'utf8'));
fs.mkdirSync(outputDir, { recursive: true });
const results = [];
for (const task of tasks) {
  const encrypted = fs.readFileSync(task.encrypted_path);
  const encryptedSha256 = crypto.createHash('sha256').update(encrypted).digest('hex');
  if (encrypted.length !== task.encrypted_size || encryptedSha256 !== task.encrypted_sha256) {
    throw new Error(`encrypted input mismatch: ${task.name}`);
  }
  const decrypted = decryptBundle(encrypted, task.manifest_key);
  const outputPath = path.join(outputDir, `${task.name}.bundle`);
  fs.writeFileSync(outputPath, decrypted);
  results.push({
    name: task.name,
    decrypted_path: outputPath,
    decrypted_size: decrypted.length,
    decrypted_sha256: crypto.createHash('sha256').update(decrypted).digest('hex')
  });
}
fs.writeFileSync(resultsPath, JSON.stringify(results, null, 1) + '\n');
console.log(`decrypted=${results.length}`);
