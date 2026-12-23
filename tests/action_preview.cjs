// Run only against the generated synthetic preview in the example workflow.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const html = fs.readFileSync(process.argv[2], "utf8");
const script = html.split("<script>")[1].split("</script>")[0];
const controls = {};
const noop = () => {};
const el = id => controls[id] ??= {setAttribute: noop, getAttribute: () => "false"};
let draw, pixels;
const ctx = new Proxy({
  createImageData: (w,h) => ({data: new Uint8ClampedArray(4*w*h)}),
  putImageData: image => { pixels = image.data; },
  measureText: () => ({width: 60}),
}, {get: (obj,key) => obj[key] ?? noop});
// At this size some projected triangles have a tiny negative edge weight.
const canvas = {clientWidth: 600, clientHeight: 360, getContext: () => ctx, addEventListener: noop};
vm.runInNewContext(script, {
  document: {getElementById: el, querySelector: () => canvas}, window: {},
  requestAnimationFrame: fn => { draw = fn; return 1; }
});
for (const view of ["top","iso","front"]) {
  pixels = null;
  controls[view].onclick();
  draw();
  assert.ok(pixels.some(x => x), view);
}
