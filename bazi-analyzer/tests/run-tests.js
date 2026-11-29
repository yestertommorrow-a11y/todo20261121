// Node runner for the simulated data-entry suite.
//   npm i lunar-javascript@1.7.8   (or uses ../src/lunar.js directly)
//   node tests/run-tests.js
const path = require('path');
const engine = require(path.join(__dirname, '..', 'src', 'lunar.js'));
const core = require(path.join(__dirname, '..', 'src', 'bazi-core.js'));
const suite = require(path.join(__dirname, '..', 'src', 'test-cases.js'));

const results = suite.run(core, engine);
for (const r of results) console.log(`${r.ok ? 'PASS' : 'FAIL'}  ${r.name}\n      ${r.detail}`);
const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} passed`);
process.exit(failed ? 1 : 0);
