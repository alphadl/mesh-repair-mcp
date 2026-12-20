"use strict";

(() => {
  const cases = window.MESH_CASES;
  const $ = id => document.getElementById(id);
  if (!cases || !cases.length) return;

  const states = ["before", "after"];
  const panels = states.map(id => {
    const el = $(id);
    const canvas = el.querySelector("canvas");
    return {el, canvas, ctx: canvas.getContext("2d")};
  });
  const {prepare, projection, triangle} = meshRenderer();
  const camera = {};
  let current, radius, meshes, frame;

  function draw(panel, index, project) {
    const {canvas, ctx} = panel;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    const px = Math.max(1, Math.min(2, 1250 / Math.max(w,h)));
    const width = Math.round(w*px), height = Math.round(h*px);
    if (!panel.buffer || canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
      panel.buffer = {width,height,px, image:ctx.createImageData(width,height),
                      depth:new Float32Array(width*height)};
    }
    const buf = panel.buffer;
    buf.depth.fill(-Infinity);
    buf.image.data.fill(0);
    buf.changes = $("changes").checked;
    buf.wire = $("wire").checked;
    buf.section = $("section").checked;
    const scale = camera.zoom * Math.min(width*0.86, height*0.91) / (2*radius);
    const mesh = meshes[index];
    const positions = mesh.vertices.map(v => {
      const [x,y,z] = project(v);
      return [x*scale+width/2+px*camera.x, y*scale+height/2+px*camera.y, z*scale];
    });
    for (const face of mesh.faces) {
      const [a,b,c] = face.indices;
      triangle(buf, positions[a], positions[b], positions[c], face, mesh.accent);
    }
    ctx.putImageData(buf.image,0,0);
    if (buf.changes) {
      ctx.fillStyle = index ? "#087c70" : "#cb531c";
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = 2*px;
      for (const id of mesh.markers) {
        const [x,y,z] = positions[id];
        if (buf.section && z > 0) continue;
        ctx.beginPath();
        ctx.arc(x,y,5*px,0,Math.PI*2);
        ctx.fill();
        ctx.stroke();
      }
    }
  }

  function update() {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = null;
      const project = projection(camera);
      panels.forEach((panel,i) => draw(panel,i,project));
      $("scale").textContent = Math.round(camera.zoom*100) + "%";
    });
  }

  function preset(key) {
    const eye = {home:current.view, top:[0,0,1], front:[0,-1,0]}[key] || [1,-1,0.85];
    const [x,y,z] = eye;
    const horizontal = Math.hypot(x,y);
    camera.az = horizontal ? Math.atan2(y,x) : -Math.PI/2;
    camera.el = Math.atan2(z,horizontal);
    camera.zoom = 1;
    camera.x = camera.y = 0;
    if (key === "home") $("section").checked = current.operation === "remove_nested_shells";
    update();
  }

  function zoom(factor) {
    const next = Math.max(0.35, Math.min(6, camera.zoom * factor));
    camera.x *= next/camera.zoom;
    camera.y *= next/camera.zoom;
    camera.zoom = next;
    update();
  }

  function drag(dx,dy,pan) {
    if (pan) {
      camera.x += dx;
      camera.y += dy;
    } else {
      camera.az -= dx * 0.011;
      camera.el = Math.max(-Math.PI/2, Math.min(Math.PI/2, camera.el + dy*0.011));
    }
    update();
  }

  function mode(value) {
    $("pair").dataset.mode = value;
    document.querySelectorAll("button[data-mode]").forEach(button =>
      button.setAttribute("aria-pressed", String(button.dataset.mode === value)));
    update();
  }

  function keyboard(e) {
    const actions = {
      ArrowLeft: () => drag(-12,0,e.shiftKey), ArrowRight: () => drag(12,0,e.shiftKey),
      ArrowUp: () => drag(0,-12,e.shiftKey), ArrowDown: () => drag(0,12,e.shiftKey),
      "+": () => zoom(1.2), "=": () => zoom(1.2), "-": () => zoom(1/1.2),
      r: () => preset("home"), w: () => $("wire").click(), c: () => $("changes").click(),
      "1": () => mode("before"), "2": () => mode("both"), "3": () => mode("after")
    };
    if (!e.altKey && !e.ctrlKey && !e.metaKey && actions[e.key]) {
      e.preventDefault();
      actions[e.key]();
      if (!e.target.clientWidth) panels.find(p => p.canvas.clientWidth).canvas.focus();
    }
  }

  function bindCanvas({canvas}) {
    const points = new Map();
    canvas.addEventListener("pointerdown", e => {
      canvas.setPointerCapture(e.pointerId);
      points.set(e.pointerId,e);
    });
    canvas.addEventListener("pointermove", e => {
      const old = points.get(e.pointerId);
      if (!old) return;
      const dx = e.clientX-old.clientX, dy = e.clientY-old.clientY;
      if (points.size === 1) drag(dx,dy,e.shiftKey || e.buttons === 4);
      if (points.size === 2) {
        const other = [...points.values()].find(t => t.pointerId !== e.pointerId);
        const dist = v => Math.max(1,Math.hypot(v.clientX-other.clientX,v.clientY-other.clientY));
        zoom(dist(e) / dist(old));
        drag(dx/2,dy/2,true);
      }
      points.set(e.pointerId,e);
    });
    for (const event of ["lostpointercapture","pointerup","pointercancel"]) {
      canvas.addEventListener(event,e => points.delete(e.pointerId));
    }
    canvas.addEventListener("dblclick",() => preset("home"));
    canvas.addEventListener("wheel", e => {
      e.preventDefault();
      zoom(Math.exp(Math.min(0.4,Math.max(-0.4,-0.002*e.deltaY))));
    }, {passive:false});
    canvas.addEventListener("keydown",keyboard);
  }

  function select() {
    current = cases.find(item => item.id === location.hash.slice(1)) || cases[0];
    const i = cases.indexOf(current);
    $("position").textContent = (i+1) + " / " + cases.length;
    $("picker").value = current.id;
    [...$("list").children].forEach((a,index) => {
      if (index !== i) return a.removeAttribute("aria-current");
      a.setAttribute("aria-current","page");
      const list = $("list");
      const bounds = list.getBoundingClientRect();
      const row = a.getBoundingClientRect();
      if (row.bottom > bounds.bottom) list.scrollTop += row.bottom - bounds.bottom;
      if (row.top < bounds.top) list.scrollTop -= bounds.top - row.top;
    });
    $("name").textContent = current.title;
    document.title = current.title + " · Mesh Repair MCP";
    $("tool").textContent = current.operation && current.operation !== current.tool
      ? current.tool + "  ·  " + current.operation : current.tool;
    $("summary").textContent = current.summary;
    const dir = "cases/" + encodeURIComponent(current.id) + "/";
    for (const [id,file] of [["input-file","before.obj"],["output-file","after.obj"],["recipe","recipe.json"]]) {
      $(id).href = dir + file;
      $(id).download = current.id + "-" + file;
    }
    ({radius, meshes} = prepare(current));
    panels.forEach(({el,canvas},index) => {
      const id = states[index];
      const metric = current[id+"Label"];
      const count = current[id].faces.length;
      el.querySelector(".measure").textContent = metric;
      el.querySelector("figcaption span").textContent = count.toLocaleString()+(count === 1 ? " triangle" : " triangles");
      canvas.setAttribute("aria-label",id+" · "+current.title+" · "+metric);
    });
    preset("home");
  }

  cases.forEach((item,i) => {
    const link = document.createElement("a");
    link.textContent = item.title;
    link.dataset.index = String(i+1).padStart(2,"0");
    link.href = "#"+item.id;
    $("list").append(link);
    $("picker").add(new Option(link.dataset.index+" · "+item.title, item.id));
  });
  $("picker").onchange = e => {location.hash = e.target.value;};
  $("prev").onclick = () => {location.hash = cases[(cases.indexOf(current)+cases.length-1)%cases.length].id;};
  $("next").onclick = () => {location.hash = cases[(cases.indexOf(current)+1)%cases.length].id;};
  $("plus").onclick = () => zoom(1.2);
  $("minus").onclick = () => zoom(1/1.2);
  $("wire").onchange = $("changes").onchange = $("section").onchange = update;
  document.querySelectorAll("button[data-mode]").forEach(b => {b.onclick = () => mode(b.dataset.mode);});
  document.querySelectorAll("button[data-view]").forEach(b => {b.onclick = () => preset(b.dataset.view);});
  panels.forEach(bindCanvas);
  window.addEventListener("hashchange",select);
  $("offline-kit").hidden = location.protocol === "file:";
  $("loading").hidden = true;
  $("layout").hidden = false;
  mode("both");
  select();
  const observer = new ResizeObserver(update);
  panels.forEach(({canvas}) => observer.observe(canvas));
})();
