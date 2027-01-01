// Validate local bytes only. No URI resolver and no data upload.
const fs = require('node:fs');
const path = require('node:path');
const validator = require('gltf-validator');
async function check() {
  const results = {};
  for (const file of process.argv.slice(2)) {
    const bytes = new Uint8Array(fs.readFileSync(file));
    const {issues} = await validator.validateBytes(bytes, {maxIssues: 10000});
    const {numErrors, numWarnings, truncated} = issues;
    results[path.basename(file)] = {
      errors: numErrors, warnings: numWarnings, truncated,
      codes: [...new Set(issues.messages.filter(m => m.severity <= 1).map(m => m.code))].sort()
    };
  }
  console.log(JSON.stringify({version: validator.version(), results}));
}
check().catch(err => {console.error(err); process.exitCode = 1;});
