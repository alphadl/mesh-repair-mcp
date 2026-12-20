"use strict";

// Both the static comparison plates and interactive viewer use this renderer.
function meshRenderer() {
  const states = ["before", "after"];
  const colors = [[231, 124, 67], [55, 176, 151]];
  const neutral = [159, 183, 193];

  let origin, radius, meshes;

  // Match oriented triangles by coordinates, independent of vertex numbering.
  // Use multiplicities so two coincident copies do not disappear into a set.
  function describe(mesh, step) {
    const positions = mesh.vertices.map(v =>
      v.map((x, i) => Math.round((x - origin[i]) / step)).join(",")
    );
    const used = new Set();
    const faceCounts = new Map(), edgeCounts = new Map();
    const increment = (map, key) => map.set(key, (map.get(key) || 0) + 1);
    const faces = mesh.faces.map(indices => {
      const [a, b, c] = indices.map(i => positions[i]);
      indices.forEach(i => used.add(i));
      const key = [a+";"+b+";"+c, b+";"+c+";"+a, c+";"+a+";"+b].sort()[0];
      increment(faceCounts, key);
      // Each edge is opposite its corresponding barycentric vertex.
      const edges = [[b,c], [c,a], [a,b]].map(([u,v]) => {
        const edge = u < v ? u+";"+v : v+";"+u;
        increment(edgeCounts, edge);
        return edge;
      });
      return {indices, key, edges};
    });
    const markers = mesh.highlightVertices ?? mesh.vertices.map((_,i) => i).filter(i => !used.has(i));
    return {vertices:mesh.vertices, faces, markers, faceCounts, edgeCounts};
  }

  function prepare(item) {
    const points = item.before.vertices.concat(item.after.vertices);
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    for (const point of points) {
      point.forEach((n,i) => {
        lo[i] = Math.min(lo[i],n);
        hi[i] = Math.max(hi[i],n);
      });
    }
    origin = lo.map((n,i) => (n + hi[i]) / 2);
    const span = Math.max(...hi.map((n,i) => n - lo[i])) || 1;
    radius = points.reduce((r, [x,y,z]) =>
      Math.max(r, Math.hypot(x-origin[0],y-origin[1],z-origin[2])), 0) || 1;
    meshes = states.map(id => describe(item[id], span * 1e-6));
    meshes.forEach((mesh, i) => {
      const other = meshes[1-i];
      const ids = item[states[i]].highlightFaces;
      const explicit = ids ? new Set(ids) : null;
      let count = 0;
      mesh.faces.forEach((face, index) => {
        face.changed = explicit ? explicit.has(index)
          : mesh.faceCounts.get(face.key) > (other.faceCounts.get(face.key) || 0);
        if (face.changed) count++;
        face.outline = face.edges.map(key => {
          const n = mesh.edgeCounts.get(key);
          return n !== 2 && n !== other.edgeCounts.get(key);
        });
      });
      // Retain shading and fine detail when a remesh changes most triangles.
      const weight = count > mesh.faces.length * 0.72 ? 0.52 : 1;
      mesh.accent = neutral.map((n,j) => n + (colors[i][j] - n) * weight);
    });
    return {meshes, radius};
  }

  // Orthographic camera, +Z up. Both sides use one origin, scale and rotation.
  function projection(camera) {
    const a = Math.cos(camera.az), b = Math.sin(camera.az);
    const c = Math.cos(camera.el), d = Math.sin(camera.el);
    return ([u,v,w]) => {
      const x = u-origin[0], y = v-origin[1], z = w-origin[2];
      const h = x*a + y*b;
      return [y*a - x*b, h*d - z*c, h*c + z*d];
    };
  }

  // A small depth buffer draws occluded triangles and wires correctly, including
  // in local file viewers and browsers with hardware acceleration disabled.
  function triangle(buffer, a, b, c, face, tint) {
    const {width, height, depth, image, px, wire, changes} = buffer;
    const [x,y,z] = a;
    const bx = b[0]-x, by = b[1]-y, bz = b[2]-z;
    const cx = c[0]-x, cy = c[1]-y, cz = c[2]-z;
    const nx = by*cz-bz*cy, ny = bz*cx-bx*cz, nz = bx*cy-by*cx;
    if (Math.abs(nz) < 1e-6) return;
    const left = Math.max(0, Math.ceil(Math.min(x,b[0],c[0])));
    const right = Math.min(width-1, Math.floor(Math.max(x,b[0],c[0])));
    const top = Math.max(0, Math.ceil(Math.min(y,b[1],c[1])));
    const bottom = Math.min(height-1, Math.floor(Math.max(y,b[1],c[1])));
    if (left > right || top > bottom) return;

    const length = Math.hypot(nx,ny,nz);
    const lit = Math.sign(nz) * (-0.38*nx - 0.71*ny + 0.59*nz) / length;
    const light = 0.66 + 0.53*Math.max(lit,0) + 0.10*Math.abs(nz)/length;
    const color = changes && face.changed ? tint : neutral;
    const [r,g,blue] = color.map(value => Math.min(253,value * light));
    const widths = [Math.hypot(bx-cx,by-cy), Math.hypot(cx,cy), Math.hypot(bx,by)]
      .map(len => len * px / Math.abs(nz));
    const [ea,eb,ec] = widths.map((n,i) => changes && face.outline[i] ? n*1.85 : 0);
    const [wa,wb,wc] = widths.map(n => wire ? n*0.35 : 0);
    const pixels = image.data;
    for (let row = top; row <= bottom; row++) {
      const dy = row-y;
      for (let col = left; col <= right; col++) {
        const dx = col-x;
        const v = (dx*cy-dy*cx)/nz;
        const w = (dy*bx-dx*by)/nz;
        const u = 1-v-w;
        if (u < -1e-7 || v < -1e-7 || w < -1e-7) continue;
        const i = row*width + col;
        const distance = z + v*bz + w*cz;
        if (distance < depth[i] || (buffer.section && distance > 0)) continue;
        depth[i] = distance;
        const accent = u < ea || v < eb || w < ec;
        const shade = u < wa || v < wb || w < wc ? 0.58 : 1;
        pixels[4*i] = accent ? tint[0]*0.85 : r*shade;
        pixels[4*i+1] = accent ? tint[1]*0.76 : g*shade;
        pixels[4*i+2] = accent ? tint[2]*0.68 : blue*shade;
        pixels[4*i+3] = 255;
      }
    }
  }

  return {prepare, projection, triangle};
}

if (typeof module !== "undefined") module.exports = meshRenderer;
