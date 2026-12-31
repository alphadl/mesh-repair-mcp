// Optional external format check for a saved 0.13 replay. No external resources
// are fetched. The validator does not interpret EXT_mesh_manifold.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
const validator = require('gltf-validator');

async function inspect(file, expected) {
  const raw = fs.readFileSync(file);
  assert.equal(createHash('sha256').update(raw).digest('hex'), expected, file);
  const { issues: i } = await validator.validateBytes(new Uint8Array(raw), { maxIssues: 5000 });
  assert.equal(i.truncated, false, file);
  return i.messages.filter(m => m.severity <= 1).map(m => [m.severity, m.code]).sort();
}

async function main() {
  const [ledger, source, work] = process.argv.slice(2);
  const { rows } = JSON.parse(fs.readFileSync(ledger));
  let fixed = 0, renders = 0, warnings = 0, geometries = 0;
  for (const row of rows) {
    if (!row.render) continue;
    const id = String(row.id).padStart(3, '0');
    const before = await inspect(path.join(source, id + '.glb'), row.source_sha256);
    const after = await inspect(path.join(work, id, 'render.glb'), row.render.sha256);
    const errors = before.filter(([level]) => level === 0);
    assert.deepEqual(errors, row.corrections ? [[0, 'INVALID_URI']] : [], id);
    assert.deepEqual(after, before.filter(([level]) => level === 1), id);
    renders++;
    if (errors.length) fixed++;
    if (after.length) warnings++;
    if (row.geometry) {
      assert.deepEqual(await inspect(path.join(work, id, 'geometry.glb'), row.geometry.sha256), [], id);
      geometries++;
    }
  }
  assert.deepEqual([rows.length, renders, geometries, fixed, warnings], [100, 38, 25, 34, 34]);
  console.log({ renders, geometries, fixed, rendersWithOriginalWarnings: warnings });
}
main().catch(e => { console.error(e.message); process.exitCode = 1; });
