// Shared orthographic camera, per-pixel depth test and flat lighting.
// Rendering has its own work bound and never participates in the verdict.
'use strict';

const PlaygroundView = (() => {
  function render(canvas, model, frame, camera, copy, moving = false) {
    const {xyz, marks} = model;
    const {width:w, height:h} = canvas;
    const ctx = canvas.getContext('2d');
    if (!ctx) return false;
    ctx.clearRect(0, 0, w, h);
    const pixels = ctx.createImageData(w, h);
    const depth = new Float32Array(w * h).fill(-Infinity);
    const stride = Math.max(1, Math.ceil(marks.length / (moving ? 16000 : 60000)));
    const ca = Math.cos(camera.yaw), sa = Math.sin(camera.yaw);
    const cb = Math.cos(camera.pitch), sb = Math.sin(camera.pitch);
    const point = new Float64Array(xyz.length);
    const span = Math.max(...frame.size) || 1;
    const [cx,cy,cz] = frame.center;
    // Fit the same projected bounds, using the original's center for both views.
    let ex = 0, ey = 0;
    for (let k = 0; k < xyz.length; k += 3) {
      const x = (xyz[k]-cx) / span, y = (xyz[k+1]-cy) / span, z = (xyz[k+2]-cz) / span;
      const d = sa*x + ca*y;
      point[k] = ca*x - sa*y;
      point[k+1] = -sb*d - cb*z;
      point[k+2] = sb*z - cb*d;
      ex = Math.max(ex, Math.abs(point[k]));
      ey = Math.max(ey, Math.abs(point[k+1]));
    }
    const scale = camera.zoom * Math.min(w * .434 / Math.max(1e-6, ex), h * .398 / Math.max(1e-6, ey));
    let budget = moving ? 22000000 : 52000000;
    const base = copy ? [87,224,187] : [164,208,239];
    const warning = [255,153,61];
    for (let face = 0; face < marks.length; face += stride) {
      const k = 9 * face;
      const x = .5*w + point[k]*scale, y = .5*h + point[k+1]*scale, z = point[k+2];
      const x1 = (point[k+3]-point[k])*scale, y1 = (point[k+4]-point[k+1])*scale;
      const x2 = (point[k+6]-point[k])*scale, y2 = (point[k+7]-point[k+1])*scale;
      const z1 = point[k+5]-z, z2 = point[k+8]-z;
      const left = Math.max(0, Math.floor(x + Math.min(0,x1,x2)));
      const right = Math.min(w-1, Math.ceil(x + Math.max(0,x1,x2)));
      const top = Math.max(0, Math.floor(y + Math.min(0,y1,y2)));
      const bottom = Math.min(h-1, Math.ceil(y + Math.max(0,y1,y2)));
      const area = x1*y2 - x2*y1;
      if (!area || left > right || top > bottom) continue;
      budget -= (right-left+1)*(bottom-top+1);
      if (budget < 0) return false;
      const nx = (y1*z2-y2*z1)*scale, ny = (z1*x2-z2*x1)*scale;
      const normal = Math.hypot(nx, ny, area);
      const lighting = Math.max(-1, Math.min(1,
        (-.32*nx - .52*ny + .79*area) * Math.sign(area) / normal));
      const light = .52 + .47 * lighting;
      const flagged = marks[face] && camera.issues;
      const pigment = flagged ? warning : base;
      const shade = flagged ? .72 + .32 * lighting : Math.max(.26, light);
      const m1 = Math.abs(area) / Math.hypot(x2,y2);
      const m2 = Math.abs(area) / Math.hypot(x1,y1);
      const m3 = Math.abs(area) / Math.hypot(x1-x2,y1-y2);
      for (let py = top; py <= bottom; ++py) {
        for (let px = left; px <= right; ++px) {
          const dx = px + .5-x, dy = py + .5-y;
          const u = (dx*y2 - dy*x2)/area;
          if (u < -1e-8 || u > 1+1e-8) continue;
          const v = (x1*dy - y1*dx)/area, q = 1-u-v;
          if (v < -1e-8 || q < -1e-8) continue;
          const index = py*w+px;
          const d = z + u*z1 + v*z2;
          if (d < depth[index]) continue;
          depth[index] = d;
          const edge = Math.min(u*m1,v*m2,q*m3);
          const line = camera.wire ? Math.min(1,.56+edge*.7) : 1;
          const t = index*4;
          pixels.data[t] = pigment[0]*shade*line;
          pixels.data[t+1] = pigment[1]*shade*line;
          pixels.data[t+2] = pigment[2]*shade*line;
          pixels.data[t+3] = 255;
        }
      }
    }
    ctx.putImageData(pixels,0,0);
    return true;
  }

  function controller(canvases, onPreview) {
    let models = [], pending = false;
    const camera = {yaw:-.46, pitch:.75, zoom:1, wire:true, issues:true};
    let drag;
    function draw(moving) {
      let visible = true;
      canvases.forEach((canvas,i) => {
        const model = models[i];
        if (!model) return;
        const rect = canvas.getBoundingClientRect();
        if (rect.width < 1 || rect.height < 1) return;
        const ratio = Math.min((moving ? .92 : 1.8), 1200 / rect.width);
        canvas.width = Math.round(rect.width*ratio);
        canvas.height = Math.round(rect.height*ratio);
        if (!render(canvas, model, models[0], camera, !!i, moving)) visible = false;
      });
      onPreview(visible);
    }
    function schedule() {
      if (pending) return;
      pending = true;
      requestAnimationFrame(() => { pending = false; draw(!!drag); });
    }
    function change(yaw=0,pitch=0,factor=1) {
      camera.yaw += yaw;
      camera.pitch = Math.min(Math.PI/2,Math.max(-Math.PI/2, camera.pitch+pitch));
      camera.zoom = Math.min(3,Math.max(.45,camera.zoom*factor));
      schedule();
    }
    function reset(top = false) {
      Object.assign(camera,{yaw:top ? 0 : -.46, pitch:top ? Math.PI/2 : .75, zoom:1});
      schedule();
    }
    for (const canvas of canvases) {
      canvas.addEventListener('pointerdown', event => {
        if (!event.isPrimary || event.button !== 0) return;
        drag = {x:event.clientX,y:event.clientY,id:event.pointerId};
        canvas.setPointerCapture(event.pointerId);
      });
      canvas.addEventListener('pointermove', event => {
        if (drag?.id !== event.pointerId) return;
        change((drag.x-event.clientX)*.008, (event.clientY-drag.y)*.008);
        drag.x = event.clientX;
        drag.y = event.clientY;
      });
      canvas.addEventListener('lostpointercapture', () => { drag = null; schedule(); });
      canvas.addEventListener('keydown', event => {
        const move = {ArrowLeft:[.15],ArrowRight:[-.15],ArrowDown:[0,.15],ArrowUp:[0,-.15]};
        if (Object.hasOwn(move,event.key)) {
          event.preventDefault();
          change(...move[event.key]);
        }
      });
    }
    const observer = new ResizeObserver(schedule);
    canvases.forEach(canvas => observer.observe(canvas));
    return {
      reset, camera, schedule,
      zoom: factor => change(0,0,factor),
      set: (a,b) => { models = [a,b]; drag = null; reset(); },
      image(index) {
        const frame = document.createElement('canvas');
        frame.width = 940; frame.height = 540;
        const view = {...camera, zoom:1, issues:true};
        if (!render(frame,models[index],models[0],view,!!index)) return '';
        return frame.toDataURL('image/png');
      }
    };
  }

  return {controller, render};
})();

if (typeof module !== 'undefined') module.exports = PlaygroundView;
