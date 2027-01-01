// Exercise the exact scripts served by the static playground, without a browser.
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const core = require('../docs/playground/mesh.js');
const view = require('../docs/playground/viewer.js');
const report = require('../docs/playground/app.js');
const sampleScript = fs.readFileSync(path.join(__dirname,'../docs/playground/sample.js'),'utf8');
const sample = sampleScript.match(/"[A-Za-z0-9+/=]+"/g).map(s => JSON.parse(s)).join('');
const input = Uint8Array.from(Buffer.from(sample,'base64')).buffer;
const original = input.slice(0);
const inspected = core.run(input,false);
assert.equal(inspected.status,'fixable');
assert.equal(inspected.bytes,null);
assert.equal(inspected.after,null);
const job = core.run(input,true);
assert.equal(job.status,'verified');
assert.deepEqual(job.before.stats, {
  faces:481, duplicate:1, flat:0, wind:40, open:0, crowded:0, pinch:0, shells:1
});
assert.equal(job.after.stats.faces,480);
assert.equal(job.after.stats.wind,0);
assert.deepEqual(job.after.blockers,[]);
assert.deepEqual(original,input);
assert.equal(job.bytes.byteLength,84+480*50);
const clean = core.run(job.bytes,true);
assert.equal(clean.status,'clean');
assert.equal(clean.bytes,null);
assert.deepEqual(clean.before.xyz,job.after.xyz);

function blocked(bytes, reason) {
  const result = core.run(bytes,true);
  assert.equal(result.status,'blocked');
  assert.ok(result.before.blockers.includes(reason));
  assert.equal(result.bytes,null);
  assert.equal(result.after,null);
  return result;
}

const faces = Array.from(job.after.xyz);
faces.splice(34*9,2*9);
const open = blocked(core.write(faces,false),'open');
assert.equal(open.before.stats.open,4);
assert.equal(open.before.stats.faces,478);
const bare = report.html(open,'unresolved.stl',[],false);
assert.match(bare,/Open edges remain/);
assert.doesNotMatch(bare,/Reopened copy/);

// A diagnostic can be copied by choice without including the private report.
const summary = report.diagnostics(job);
assert.match(summary,/status=verified\nbefore faces=481 duplicate=1 flat=0 wind=40/);
assert.match(summary,/\nafter faces=480 duplicate=0 flat=0 wind=0/);
assert.match(report.diagnostics(open),/status=blocked\nblockers=open\nbefore faces=478 .*open=4/);
assert.doesNotMatch(report.diagnostics(open),/\nafter /);
const tagged = {
  status:'private.stl', name:'private.stl',
  before:{...open.before,blockers:['private.stl','open'],format:'private.stl',
          size:[1234.56789,1,2],stats:{...open.before.stats,
          faces:'private.stl',dimension:1234.56789,wind:-5,flat:Infinity,duplicate:0.75}}
};
const redacted = report.diagnostics(tagged);
assert.match(redacted,/status=unknown\nblockers=open\nbefore faces=n\/a duplicate=n\/a flat=n\/a wind=n\/a/);
assert.doesNotMatch(redacted,/private|1234|XYZ|dimension|\.stl|Infinity/);
assert.match(report.diagnostics(null,'timeout'),/error=timeout$/);
assert.equal(report.diagnostics(null,'Could not read private.stl'),'STL Playground (topology only)\nerror=unknown');

// One consistent component must face outwards. Preserve decimal ASCII vertices.
const a = [0,0,0], b = [1,0,0], c = [0,1,0], d = [0,0,1];
const shell = [a,c,b,a,b,d,a,d,c,b,c,d].flat();
const inward = [a,b,c,a,d,b,a,c,d,b,d,c].flat();
const thin = [.25,0,0,.5,0,0,.75,0,0];
for (const ascii of [true,false]) {
  const broken = [ ...inward, ...inward.slice(0,9), ...thin ];
  if (ascii) for (let i=0;i<broken.length;i+=3) broken[i] += .000000123;
  const fixed = core.run(core.write(new Float64Array(broken),ascii),true);
  assert.equal(fixed.status,'verified');
  assert.equal(fixed.before.stats.duplicate,1);
  assert.equal(fixed.before.stats.flat,1);
  assert.equal(fixed.before.stats.wind,4);
  assert.equal(fixed.after.format,ascii?'ASCII STL':'Binary STL');
  const coords = core.read(fixed.bytes).xyz;
  assert.deepEqual([...coords],shell.map((v,i) => ascii && i%3===0 ? v+.000000123 : v));
  const mismatch = coords.slice();
  mismatch[1] = 42;
  assert.throws(() => core.recheck(fixed.bytes,mismatch),/recheck/);
}
const colored = input.slice(0);
new DataView(colored).setUint16(84+48,0x1234,true);
blocked(colored,'metadata');
const head = input.slice(0);
new Uint8Array(head).set(new TextEncoder().encode('solid binary header'));
assert.equal(core.run(head,true).status,'verified');
const damaged = input.slice(0);
new DataView(damaged).setFloat32(84+12,NaN,true);
assert.throws(()=>core.run(damaged,true),/range/);
assert.throws(()=>core.run(input.slice(0,-1),true),/format/);
assert.throws(()=>core.run(new ArrayBuffer(core.fileLimit+1),true),/size/);
const tooMany = new ArrayBuffer(84 + (core.faceLimit+1)*50);
new DataView(tooMany).setUint32(80,core.faceLimit+1,true);
assert.throws(()=>core.run(tooMany,true),/size/);
for (const malformed of ['solid a\nendsolid a','solid a\nfoo','solid a\nfacet normal 0 0 0\nendfacet\nendsolid a']) {
  assert.throws(()=>core.run(new TextEncoder().encode(malformed).buffer,true));
}
const second = shell.map(n => n+4);
blocked(core.write(shell.concat(second),false),'shells');
blocked(core.write(shell.concat(shell.map(n => -n)),false),'pinch');
const crowded = blocked(core.write(shell.concat([...a,...b,0,-2,1]),false),'crowded');
assert.match(report.diagnostics(crowded),/wind=n\/a .*crowded=1 pinch=n\/a/);
blocked(core.write(thin,false),'empty');
blocked(core.write(shell.concat([2,0,0,3,0,0,4,0,0]),false),'extent');
const one = new TextDecoder().decode(core.write(new Float64Array(shell),true));
assert.throws(()=>core.run(new TextEncoder().encode(one + one).buffer,true),/format/);
blocked(core.write(shell.concat([0,0,0,1,0,0,.7,1e-18,0]),false),'precision');

// Test the software rasterizer, including same-angle comparison and occlusion.
function render(model, copy, overrides={}) {
  let pixels;
  const ctx = {
    clearRect(){},
    createImageData:(w,h)=>({data:new Uint8ClampedArray(4*w*h)}),
    putImageData:image=>{ pixels=image.data; }
  };
  const canvas = {width:390,height:244,getContext:()=>ctx};
  const options = {yaw:-.46,pitch:.75,zoom:1,wire:true,issues:true,...overrides};
  assert.equal(view.render(canvas,model,job.before,options,copy),true);
  let amber=0, lit=0;
  for (let i=0;i<pixels.length;i+=4) {
    if (pixels[i+3]) ++lit;
    if (pixels[i] > pixels[i+1]) ++amber;
  }
  return {pixels,amber,lit};
}
const left = render(job.before,false);
const right = render(job.after,true);
assert.ok(left.lit>1000 && left.amber>200);
assert.equal(left.lit,right.lit);
assert.equal(right.amber,0);
assert.equal(render(job.before,false,{issues:false}).amber,0);
assert.notDeepEqual(left.pixels,render(job.before,false,{pitch:Math.PI/2}).pixels);

const html = report.html(job,'<svg onload=alert(1)>.stl',['data:image/png;base64,YQ==','javascript:alert(1)'],true);
assert.match(html,/副本已通过拓扑复验/);
assert.match(html,/&lt;svg onload=alert\(1\)&gt;/);
assert.match(html,/data:image\/png/);
assert.match(html,/default-src 'none'/);
assert.match(html,/未验证自相交/);
assert.doesNotMatch(html,/<script|<svg|javascript:|https?:\/\//);
console.log('Verified STL cleanup, refusal cases, rendering and offline report');
