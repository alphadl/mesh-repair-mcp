/* Orthographic view of the two shipped OBJs, rendered locally with a depth buffer. */
(() => {
  "use strict";
  const panel = document.getElementById("collar-demo");
  const canvas = document.getElementById("collar-view");
  const buttons = [...panel.querySelectorAll("[data-collar]")];
  const edge = (a, b) => a < b ? a * 288 + b : b * 288 + a;

  // This parser is deliberately limited to the fixed, triangulated gallery pair.
  async function read(name, triangles, boundaries) {
    const res = await fetch("gallery/cases/missing-collar/" + name + ".obj");
    if (!res.ok) throw new Error("Collar unavailable");
    const vertices = [], faces = [], edges = new Map();
    for (const row of (await res.text()).trim().split(/\r?\n/)) {
      const [op, ...fields] = row.trim().split(/\s+/);
      const xyz = fields.map(Number);
      if (xyz.length !== 3 || !xyz.every(Number.isFinite)) throw new Error("Invalid record");
      if (op === "v" && xyz.every(x => Math.abs(x) < 2)) {
        vertices.push(xyz);
      } else if (op === "f" && xyz.every(x => Number.isInteger(x) && x > 0 && x <= vertices.length)) {
        const face = xyz.map(x => x - 1);
        faces.push(face);
        face.forEach((a, i) => {
          const id = edge(a, face[(i + 1) % 3]);
          edges.set(id, (edges.get(id) || 0) + 1);
        });
      } else throw new Error("Invalid collar data");
    }
    const counts = [...edges.values()];
    if (vertices.length !== 288 || faces.length !== triangles || counts.some(n => n > 2) ||
        counts.filter(n => n === 1).length !== boundaries) throw new Error("Unexpected topology");
    return { vertices, faces, edges };
  }

  function setup([input, fixed]) {
    if (JSON.stringify(input.vertices) !== JSON.stringify(fixed.vertices) ||
        JSON.stringify(input.faces) !== JSON.stringify(fixed.faces.slice(0, input.faces.length))) {
      throw new Error("Expected a reference that only adds faces");
    }
    const ctx = canvas.getContext("2d");
    const buffer = document.createElement("canvas");
    const width = 960, height = 720;
    canvas.width = buffer.width = width;
    canvas.height = buffer.height = height;
    const scene = buffer.getContext("2d");
    const image = scene.createImageData(width, height);
    const depth = new Float32Array(width * height);
    const marks = new Uint8Array(width * height);
    let yaw = -0.82, pitch = 0.51, drag = null, frame = 0;

    function draw() {
      frame = 0;
      const state = panel.dataset.state;
      const model = state === "input" ? input : fixed;
      const ca = Math.cos(yaw), sa = Math.sin(yaw);
      const cp = Math.cos(pitch), sp = Math.sin(pitch);
      const roll = -0.33, c = Math.cos(roll), s = Math.sin(roll);
      const points = model.vertices.map(([x, y, z]) => {
        const h = x * ca - y * sa, r = x * sa + y * ca;
        const v = r * sp - z * cp;
        return [456 + 223 * (h*c - v*s), 354 + 223 * (h*s + v*c), 223 * (r*cp + z*sp)];
      });
      depth.fill(-Infinity);
      const rgba = image.data;
      rgba.fill(0);
      marks.fill(0);

      model.faces.forEach(([a, b, d], i) => {
        const [x, y, z] = points[a], [u, v, w] = points[b], [p, q, r] = points[d];
        const det = (u-x)*(q-y) - (v-y)*(p-x);
        if (Math.abs(det) < 0.001) return;
        const nx = (v-y)*(r-z) - (w-z)*(q-y);
        const ny = (w-z)*(p-x) - (u-x)*(r-z);
        const scale = 1 / Math.hypot(nx, ny, det);
        const spec = Math.max(0, scale * (-0.45*nx - 0.34*ny + 0.825*det)) ** 12 +
          0.75 * Math.max(0, scale * (-0.48*nx + 0.6*ny + 0.64*det)) ** 16;
        const diffuse = Math.max(0, scale * (-0.45*nx - 0.75*ny + 0.48*det));
        const rim = Math.max(0, scale * (0.95*nx - 0.31*ny)) ** 4;
        const fill = Math.max(0, scale * (-0.32*nx + 0.32*ny + 0.89*det));
        const light = det < 0 ? 0.05 : 0.08 + 0.62*diffuse + 0.37*rim + 0.27*fill;
        const added = state === "difference" && i >= input.faces.length;
        const color = added ? [220+38*light, 107+114*light, 10+80*light] :
          [5+42*light+122*spec, 52+184*light+67*spec, 61+144*light+77*spec];
        const da = Math.abs(det) / Math.hypot(p-u, q-v);
        const db = Math.abs(det) / Math.hypot(p-x, q-y);
        const dd = Math.abs(det) / Math.hypot(u-x, v-y);
        const ea = model.edges.get(edge(b,d)) === 1;
        const eb = model.edges.get(edge(a,d)) === 1;
        const ed = model.edges.get(edge(a,b)) === 1;
        const x0 = Math.max(0, Math.floor(Math.min(x,u,p))), x1 = Math.min(width-1, Math.ceil(Math.max(x,u,p)));
        const y0 = Math.max(0, Math.floor(Math.min(y,v,q))), y1 = Math.min(height-1, Math.ceil(Math.max(y,v,q)));
        for (let j=y0; j<=y1; j++) for (let k=x0; k<=x1; k++) {
          const B = ((k-x)*(q-y) - (j-y)*(p-x)) / det;
          const D = ((j-y)*(u-x) - (k-x)*(v-y)) / det;
          const A = 1 - B - D;
          if (A < 0 || B < 0 || D < 0) continue;
          const h = A*z + B*w + D*r, n = j*width + k;
          if (h <= depth[n]) continue;
          depth[n] = h;
          const boundary = (ea && A*da < 5) || (eb && B*db < 5) || (ed && D*dd < 5);
          const wire = Math.min(A*da, B*db, D*dd) < 0.78;
          const shade = (0.92 + h / 2200) * (wire ? 0.58 : 1);
          marks[n] = boundary || added && det > 0 ? 1 : 0;
          rgba[4*n]   = boundary ? 255 : color[0] * shade;
          rgba[4*n+1] = boundary ? 75  : color[1] * shade;
          rgba[4*n+2] = boundary ? 35  : color[2] * shade;
          rgba[4*n+3] = 255;
        }
      });
      scene.putImageData(image, 0, 0);
      ctx.clearRect(0,0,width,height);
      ctx.save();
      ctx.translate(475,651);
      ctx.scale(1,0.16);
      const shadow = ctx.createRadialGradient(0,0,0,0,0,280);
      shadow.addColorStop(0,"#133a4745");
      shadow.addColorStop(1,"#133a4700");
      ctx.fillStyle = shadow;
      ctx.fillRect(-280,-280,560,560);
      ctx.restore();
      ctx.drawImage(buffer, 0, 0);

      // Anchor the callout on a visible pixel, so it follows the view after rotation.
      let target = -1, best = -Infinity;
      for (let n=0; n<marks.length; n++) if (marks[n]) {
        const score = (n%width) - 0.16 * Math.abs((n/width|0) - 354);
        if (score > best) { best = score; target = n; }
      }
      if (target < 0) return;
      const tx = target % width, ty = target / width | 0;
      const zh = document.documentElement.lang.startsWith("zh");
      const label = state === "input" ? (zh ? "开口边" : "OPEN EDGE") : (zh ? "新增面" : "ADDED FACES");
      const box = state === "input" ? 159 : 182;
      ctx.strokeStyle = ctx.fillStyle = "#102f40";
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.moveTo(tx, ty);
      ctx.lineTo(819, ty - 58);
      ctx.lineTo(819, 94);
      ctx.stroke();
      ctx.fillRect(819-box/2, 46, box, 49);
      ctx.fillStyle = "#ffffff";
      ctx.font = "bold 23px monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(label, 819, 71);
      ctx.beginPath();
      ctx.arc(tx, ty, 8, 0, Math.PI*2);
      ctx.fill();
      ctx.stroke();
    }

    function schedule() {
      if (!frame) frame = requestAnimationFrame(draw);
    }
    function select(mode) {
      panel.dataset.state = mode;
      buttons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.collar === mode)));
      schedule();
    }
    buttons.forEach(b => b.addEventListener("click", () => select(b.dataset.collar)));
    canvas.addEventListener("pointerdown", e => {
      if (!e.isPrimary || e.button !== 0) return;
      canvas.setPointerCapture(e.pointerId);
      drag = [e.clientX, e.clientY, yaw, pitch];
    });
    canvas.addEventListener("pointermove", e => {
      if (!drag || !canvas.hasPointerCapture(e.pointerId)) return;
      yaw = drag[2] + (e.clientX - drag[0]) * 0.013;
      pitch = Math.max(-1.46, Math.min(1.46, drag[3] + (e.clientY - drag[1]) * 0.009));
      schedule();
    });
    canvas.addEventListener("lostpointercapture", () => { drag = null; });
    canvas.addEventListener("keydown", e => {
      if (e.key === "ArrowLeft") yaw -= 0.19;
      else if (e.key === "ArrowRight") yaw += 0.19;
      else if (e.key === "ArrowUp") pitch = Math.min(1.46, pitch + 0.1);
      else if (e.key === "ArrowDown") pitch = Math.max(-1.46, pitch - 0.1);
      else if (e.key === "Home") { yaw = -0.82; pitch = 0.51; }
      else return;
      e.preventDefault();
      schedule();
    });
    new MutationObserver(schedule).observe(document.documentElement, {attributes: true, attributeFilter: ["lang"]});
    select("input");
    draw();
    panel.dataset.loaded = "true";
  }
  Promise.all([read("before", 480, 96), read("after", 576, 0)])
    .then(setup).catch(() => { panel.dataset.loaded = "false"; });
})();
