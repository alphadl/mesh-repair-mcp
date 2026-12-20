// Local STL topology checks. This is deliberately smaller than the Python verifier.
'use strict';

const PlaygroundMesh = (() => {
  const fileLimit = 12 * 1024 * 1024;
  const faceLimit = 60000;
  const fail = code => { throw new Error(code); };
  const finite = x => Number.isFinite(x) && Math.abs(x) <= 3.403e38 &&
    (x === 0 || Math.abs(x) >= 1.4e-45) && Number.isFinite(Math.fround(x));

  function read(bytes) {
    if (bytes.byteLength > fileLimit) fail('size');
    const view = new DataView(bytes);
    const n = bytes.byteLength >= 84 ? view.getUint32(80, true) : 0;
    // The binary header can also start with "solid".
    if (bytes.byteLength === 84 + 50 * n) {
      if (!n) fail('empty');
      if (n > faceLimit) fail('size');
      const xyz = new Float64Array(n * 9);
      let metadata = /COLOR=|MATERIAL=/i.test(new TextDecoder().decode(new Uint8Array(bytes, 0, 80)));
      for (let i = 0; i < n; ++i) {
        const at = 84 + i * 50;
        if (view.getUint16(at + 48, true)) metadata = true;
        for (let j = 0; j < 9; ++j) {
          const x = view.getFloat32(at + 12 + 4 * j, true);
          if (!finite(x)) fail('range');
          xyz[9 * i + j] = x;
        }
      }
      return {xyz, format: 'Binary STL', metadata};
    }
    let text;
    try { text = new TextDecoder('utf-8', {fatal: true}).decode(bytes); }
    catch { fail('format'); }
    if (!/^\s*solid\b/i.test(text) || text.includes('\0')) fail('format');
    const token = /\S+/g;
    function next() {
      const match = token.exec(text);
      if (!match) fail('format');
      return match[0];
    }
    function requireWord(expected) {
      if (next().toLowerCase() !== expected) fail('format');
    }
    function number() {
      const value = next();
      if (value.length > 80 || !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value)) fail('format');
      const x = Number(value);
      if (!finite(x) || (x === 0 && /[1-9]/.test(value.split(/[Ee]/)[0]))) fail('range');
      return x;
    }
    const xyz = [];
    // Skip the one name line only. Refuse additional solids and trailing non-line data.
    const start = /^\s*solid\b[^\r\n]*[\r\n]/i.exec(text);
    if (!start) fail('format');
    token.lastIndex = start[0].length;
    while (true) {
      const word = next().toLowerCase();
      if (word === 'endsolid') {
        const tail = text.slice(token.lastIndex).trimEnd();
        if (/[\r\n]/.test(tail)) fail('format');
        break;
      }
      if (word !== 'facet') fail('format');
      if (xyz.length >= faceLimit * 9) fail('size');
      requireWord('normal');
      number(); number(); number();
      requireWord('outer'); requireWord('loop');
      for (let i = 0; i < 3; ++i) {
        requireWord('vertex');
        xyz.push(number(), number(), number());
      }
      requireWord('endloop'); requireWord('endfacet');
    }
    if (!xyz.length) fail('empty');
    return {xyz: new Float64Array(xyz), format: 'ASCII STL', metadata: false};
  }

  function normal(xyz, k) {
    const u = xyz[k+3]-xyz[k], v = xyz[k+4]-xyz[k+1], w = xyz[k+5]-xyz[k+2];
    const x = xyz[k+6]-xyz[k], y = xyz[k+7]-xyz[k+1], z = xyz[k+8]-xyz[k+2];
    return [v*z-w*y, w*x-u*z, u*y-v*x];
  }

  // A near-zero float cross product is insufficient evidence to delete a face.
  // Scale each finite IEEE coordinate to a common exact integer grid.
  function collinear(xyz, k) {
    const p = Array.from(xyz.subarray(k, k + 9), x => BigInt(x * 2 ** 220));
    const [u,v,w,x,y,z] = p.slice(3).map((n, j) => n - p[j % 3]);
    return v*z === w*y && w*x === u*z && u*y === v*x;
  }

  function bounds(xyz) {
    const low = [Infinity, Infinity, Infinity], high = low.map(v => -v);
    for (let i = 0; i < xyz.length; ++i) {
      const j = i % 3;
      low[j] = Math.min(low[j], xyz[i]);
      high[j] = Math.max(high[j], xyz[i]);
    }
    return {center: low.map((v,i) => (v + high[i]) / 2), size: high.map((v,i) => v - low[i])};
  }

  function analyze({xyz, format, metadata}) {
    const n = xyz.length / 9, {center, size} = bounds(xyz);
    const span = Math.max(...size);
    const marks = new Uint8Array(n), vertex = new Map(), ordered = new Map();
    const ids = new Uint32Array(n * 3), keep = [], links = new Map();
    const stats = {faces:n, duplicate:0, flat:0, wind:0, open:0, crowded:0, pinch:0, shells:0};
    const blockers = new Set();
    if (metadata) blockers.add('metadata');
    for (let i = 0; i < n; ++i) {
      const p = 9*i;
      const [a,b,c] = normal(xyz, p);
      if (Math.hypot(a,b,c) <= span * span * 1e-14) {
        marks[i] = 1;
        if (collinear(xyz, p)) {
          ++stats.flat;
          continue;
        }
        blockers.add('precision');
      }
      for (let j = 0; j < 3; ++j) {
        const k = p + 3*j;
        const key = xyz[k] + ',' + xyz[k+1] + ',' + xyz[k+2];
        if (!vertex.has(key)) vertex.set(key, vertex.size);
        ids[3*i+j] = vertex.get(key);
      }
      let l = ids[3*i], m = ids[3*i+1], r = ids[3*i+2];
      if (l > m) [l,m] = [m,l];
      if (m > r) [m,r] = [r,m];
      if (l > m) [l,m] = [m,l];
      const key = l + ',' + m + ',' + r;
      if (ordered.has(key)) {
        marks[i] = marks[ordered.get(key)] = 1;
        ++stats.duplicate;
        continue;
      }
      ordered.set(key, i);
      keep.push(i);
    }
    if (!keep.length) blockers.add('empty');
    // Edge and shell counts use distinct, non-degenerate triangles on both sides.
    const nextCorner = j => j % 3 === 2 ? j - 2 : j + 1;
    const mate = new Int32Array(n * 3).fill(-1);
    const parent = new Int32Array(n * 3);
    for (let i = 0; i < parent.length; ++i) parent[i] = i;
    function root(x) {
      while (parent[x] !== x) { parent[x] = parent[parent[x]]; x = parent[x]; }
      return x;
    }
    for (const i of keep) {
      for (let j = 3*i; j < 3*i+3; ++j) {
        const a = ids[j], b = ids[nextCorner(j)];
        const key = Math.min(a,b) * vertex.size + Math.max(a,b);
        const prev = links.get(key);
        if (prev === undefined) {
          links.set(key, j);
        } else if (mate[prev] !== -1) {
          if (mate[prev] !== -2) {
            ++stats.crowded;
            marks[Math.floor(mate[prev]/3)] = 1;
            mate[mate[prev]] = -2;
            mate[prev] = -2;
          }
          marks[i] = marks[Math.floor(prev/3)] = 1;
          mate[j] = -2;
        } else {
          mate[prev] = j; mate[j] = prev;
        }
      }
    }
    for (const j of links.values()) {
      const other = mate[j];
      if (other === -1) {
        ++stats.open;
        marks[Math.floor(j/3)] = 1;
      } else if (other >= 0) {
        const same = ids[j] === ids[other];
        parent[root(j)] = root(same ? other : nextCorner(other));
        parent[root(nextCorner(j))] = root(same ? nextCorner(other) : other);
      }
    }
    if (stats.open) blockers.add('open');
    if (stats.crowded) blockers.add('crowded');
    if (!stats.crowded) {
      const fans = new Int32Array(vertex.size).fill(-1);
      for (const i of keep) {
        for (let j = 3*i; j < 3*i+3; ++j) {
          const prev = fans[ids[j]];
          if (prev >= 0 && prev !== root(j)) {
            fans[ids[j]] = -2;
            ++stats.pinch;
          } else if (prev === -1) fans[ids[j]] = root(j);
        }
      }
      if (stats.pinch) {
        blockers.add('pinch');
        for (const i of keep) for (let j = 3*i; j < 3*i+3; ++j) if (fans[ids[j]] === -2) marks[i] = 1;
      }
    }
    const flips = new Int8Array(n).fill(-1);
    for (const seed of keep) {
      if (flips[seed] !== -1) continue;
      ++stats.shells;
      flips[seed] = 0;
      const queue = [seed];
      let total = 0, reversed = 0;
      for (let head = 0; head < queue.length; ++head) {
        const i = queue[head], p = 9*i;
        const [a,b,c] = normal(xyz,p);
        total += (flips[i] ? -1 : 1) *
          (a*(xyz[p]-center[0]) + b*(xyz[p+1]-center[1]) + c*(xyz[p+2]-center[2]));
        reversed += flips[i];
        for (let j = i*3; j < i*3+3; ++j) {
          const other = mate[j];
          if (other < 0) continue;
          const face = Math.floor(other/3);
          const state = flips[i] ^ Number(ids[j] === ids[other]);
          if (flips[face] === -1) { flips[face] = state; queue.push(face); }
          else if (flips[face] !== state) { blockers.add('orient'); marks[i] = marks[face] = 1; }
        }
      }
      const closed = !stats.open && !stats.crowded;
      if (closed && Math.abs(total) <= span ** 3 * 1e-12) blockers.add('volume');
      const invert = closed ? total < 0 : reversed * 2 > queue.length;
      for (const i of queue) {
        if (invert) flips[i] ^= 1;
        if (flips[i]) { marks[i] = 1; ++stats.wind; }
      }
    }
    if (stats.shells > 1) blockers.add('shells');
    const changed = !!(stats.duplicate || stats.flat || stats.wind);
    const model = {xyz, marks, format, center, size, stats, changed, blockers:Array.from(blockers)};
    return {model, keep, flips};
  }

  function write(xyz, ascii) {
    const bytes = ascii ? null : new ArrayBuffer(84 + xyz.length / 9 * 50);
    const view = ascii ? null : new DataView(bytes);
    const text = ['solid mesh'];
    if (view) view.setUint32(80, xyz.length / 9, true);
    for (let i = 0; i < xyz.length; i += 9) {
      const vec = normal(xyz, i), norm = Math.hypot(...vec);
      const direction = vec.map(c => norm ? c / norm : 0);
      if (ascii) {
        text.push('facet normal ' + direction.join(' '), 'outer loop');
        for (let j = i; j < i+9; j += 3) text.push('vertex ' + xyz.subarray(j,j+3).join(' '));
        text.push('endloop', 'endfacet');
      } else {
        const k = 84 + 50 * (i / 9);
        for (let j = 0; j < 3; ++j) view.setFloat32(k+4*j, direction[j], true);
        for (let j = 0; j < 9; ++j) view.setFloat32(k+12+4*j, xyz[i+j], true);
      }
    }
    if (!ascii) return bytes;
    text.push('endsolid mesh', '');
    return new TextEncoder().encode(text.join('\n')).buffer;
  }

  function recheck(bytes, expected) {
    const reopened = read(bytes);
    if (reopened.xyz.length !== expected.length || reopened.xyz.some((v,i) => v !== expected[i])) fail('recheck');
    const result = analyze(reopened).model;
    if (result.blockers.length || result.changed) fail('recheck');
    return result;
  }

  function run(bytes, repair) {
    const {model:before, keep, flips} = analyze(read(bytes));
    const job = {before, after:null, bytes:null, status:'blocked'};
    if (before.blockers.length) return job;
    if (!before.changed) return {...job, status:'clean'};
    if (!repair) return {...job, status:'fixable'};
    const copy = new Float64Array(keep.length * 9);
    for (let i = 0; i < keep.length; ++i) {
      const p = keep[i] * 9;
      for (let j = 0; j < 9; ++j) {
        const from = !flips[keep[i]] || j < 3 ? j : j < 6 ? j+3 : j-3;
        copy[9*i+j] = before.xyz[p+from];
      }
    }
    // Preserve the input encoding so decimal ASCII data never passes through Float32.
    try {
      const output = write(copy, before.format === 'ASCII STL');
      const after = recheck(output, copy);
      // A degenerate triangle can still encode an isolated witness point.
      if (before.size.some((value, j) => value !== after.size[j] || before.center[j] !== after.center[j])) {
        before.blockers.push('extent');
        return job;
      }
      return {before, after, bytes:output, status:'verified'};
    } catch {
      before.blockers.push('recheck');
      return job;
    }
  }

  return {fileLimit, faceLimit, read, run, write, recheck};
})();

if (typeof module !== 'undefined') module.exports = PlaygroundMesh;
if (typeof WorkerGlobalScope !== 'undefined' && self instanceof WorkerGlobalScope) {
  self.onmessage = ({data}) => {
    try {
      const result = PlaygroundMesh.run(data.bytes, data.repair);
      const transfer = [result.before.xyz.buffer, result.before.marks.buffer];
      if (result.after) transfer.push(result.bytes, result.after.xyz.buffer, result.after.marks.buffer);
      self.postMessage(result, transfer);
    } catch (e) {
      self.postMessage({error:e.message});
    }
  };
}
