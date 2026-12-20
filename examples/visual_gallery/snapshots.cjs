"use strict";

// Render both states with a single camera, depth buffer and projected extent.
// The output is two tightly packed RGBA buffers for the illustration script.
const fs = require("node:fs");
const renderer = require("./viewer/mesh.js")();
const [source,w,h,ratio] = process.argv.slice(2);
const item = JSON.parse(fs.readFileSync(source, "utf8"));
const {meshes} = renderer.prepare(item);
const [x,y,z] = item.view;
const horizontal = Math.hypot(x,y);
const project = renderer.projection({
  az: horizontal ? Math.atan2(y,x) : -Math.PI/2,
  el: Math.atan2(z,horizontal)
});
const width = Number(w), height = Number(h), px = Number(ratio);
const pair = meshes.map(m => m.vertices.map(project));
const points = pair.flat();
const bounds = [0,1].map(i => {
  const values = points.map(p=>p[i]);
  return [Math.min(...values), Math.max(...values)];
});
const [mx,my] = bounds.map(([a,b]) => (a+b)/2);
const scale = 0.9 * Math.min(...bounds.map(([a,b],i) => [width,height][i]/(b-a)));
for (const [i,mesh] of meshes.entries()) {
  const data = new Uint8ClampedArray(width*height*4);
  const buffer = {width,height,px, image:{data},wire:true,changes:true,
    depth:new Float32Array(width*height).fill(-Infinity)};
  const vertices = pair[i].map(([u,v,t]) =>
    [(u-mx)*scale+width/2, (v-my)*scale+height/2, t*scale]);
  for (const face of mesh.faces) {
    const [a,b,c] = face.indices;
    renderer.triangle(buffer,vertices[a],vertices[b],vertices[c],face,mesh.accent);
  }
  for (const marker of mesh.markers) {
    const [u,v] = vertices[marker];
    const r = 6*px;
    for (let y=Math.max(0,Math.floor(v-r)); y<Math.min(height,v+r); y++) {
      for (let x=Math.max(0,Math.floor(u-r)); x<Math.min(width,u+r); x++) {
        const d = Math.hypot(u-x,v-y);
        if (d < r) data.set(d<r-1.5*px ? (i ? [8,124,112,255]:[203,83,28,255]) :
          [255,255,255,255], 4*(y*width+x));
      }
    }
  }
  process.stdout.write(Buffer.from(data.buffer));
}
