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
function render(label) {
  assert.ok(draw, label + " should schedule a frame");
  const frame = draw;
  draw = null;
  pixels = null;
  frame();
  assert.ok(pixels?.some(x => x), label);
  // Copy the pixels before the next frame reuses the buffer.
  return Buffer.from(pixels);
}

function arrow(key, modifiers = {}) {
  let prevented = false;
  canvas.onkeydown({key, ...modifiers, preventDefault() { prevented = true; }});
  return prevented;
}

for (const view of ["top","iso"]) {
  controls[view].onclick();
  render(view);
}
controls.front.onclick();
const front = render("front");
assert.ok(arrow("ArrowRight"));
const rotated = render("ArrowRight");
assert.ok(!rotated.equals(front), "an arrow should rotate the plate");

assert.ok(arrow("ArrowUp", {shiftKey: true}));
const panned = render("Shift + ArrowUp");
// Both edges must move up. Zooming in would move the bottom edge down.
const row = byte => Math.floor(byte / (4 * canvas.width));
assert.ok(row(panned.findIndex(Boolean)) < row(rotated.findIndex(Boolean)), "top edge should rise");
assert.ok(row(panned.findLastIndex(Boolean)) < row(rotated.findLastIndex(Boolean)), "bottom edge should rise");
controls.fit.onclick();
assert.ok(render("Fit").equals(rotated), "Fit should undo the pan and keep the rotation");

for (const modifier of ["ctrlKey","altKey","metaKey"]) {
  for (const shiftKey of [false, true]) {
    assert.equal(arrow("ArrowLeft", {[modifier]: true, shiftKey}), false, modifier);
    assert.equal(draw, null, modifier + " should leave the view alone");
  }
}
