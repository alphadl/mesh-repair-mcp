'use strict';

const PlaygroundReport = (() => {
  const escape = value => String(value).replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  })[c]);

  function unavailable(key, stats) {
    return (key === 'pinch' && stats.crowded) || (key === 'wind' && (stats.crowded || stats.pinch));
  }

  // This text may be pasted into a public issue. Build it only from fixed
  // codes and bounded integer counts. Never stringify a job or raw exception.
  function diagnostics(job, error) {
    const lines = ['STL Playground (topology only)'];
    const errors = ['size','multiple','format','empty','range','worker','timeout','read'];
    const states = ['clean','blocked','fixable','verified'];
    const blockers = ['metadata','open','crowded','pinch','orient','volume',
      'empty','shells','precision','extent','recheck'];
    if (!job) return lines[0] + '\nerror=' + (errors.includes(error) ? error : 'unknown');
    lines.push('status=' + (states.includes(job.status) ? job.status : 'unknown'));
    const codes = blockers.filter(code => job.before.blockers.includes(code));
    if (codes.length) lines.push('blockers=' + codes.join(', '));
    for (const part of ['before','after']) {
      if (!job[part]) continue;
      const stats = job[part].stats;
      const counts = ['faces','duplicate','flat','wind','open','crowded','pinch','shells'].map(key => {
        const n = stats[key];
        const known = !unavailable(key, stats) && Number.isSafeInteger(n) && n >= 0 && n <= 180000;
        return key + '=' + (known ? n : 'n/a');
      });
      lines.push(part + ' ' + counts.join(' '));
    }
    return lines.join('\n');
  }

  function describe(job, zh) {
    const t = (en,cn) => zh ? cn : en;
    const titles = {
      clean:t('No cleanup needed here','本次检查无需清理'),
      blocked:t('Review needed · No copy released','需人工复核 · 未输出副本'),
      fixable:t('Cleanup available','发现可清理的问题'),
      verified:t('Copy passed the topology recheck','副本已通过拓扑复验')
    };
    const reasons = {
      metadata:t('Binary attributes or colors may be lost.','二进制属性或颜色可能丢失。'),
      open:t('Open edges remain. Inspect the gap in the source.','存在开口边，请在源模型中核对缺口。'),
      crowded:t('More than two faces share an edge.','有边被两个以上的面共用。'),
      pinch:t('Separate surface fans meet at a vertex.','同一顶点连接了彼此分离的曲面。'),
      orient:t('The winding constraints conflict.','面朝向约束冲突。'),
      volume:t('The enclosed volume is too small to establish orientation.','封闭体积过小，无法可靠判断朝向。'),
      empty:t('No faces would remain.','清理后没有可保留的面。'),
      shells:t('Separate shells need review before cleanup.','多壳体需要人工判断。'),
      precision:t('Extremely thin triangles need closer inspection.','极细的三角面需要人工判断。'),
      extent:t('Cleanup would change the overall bounds. Inspect isolated points.','清理会改变外形包围盒，请检查孤立点。'),
      recheck:t('The saved bytes did not pass the second check.','导出字节未能通过二次检查。')
    };
    const next = {
      clean:t('This surface passed the listed checks. The original is unchanged.','已通过下列检查，原件未改动。'),
      blocked:job.before.blockers.map(key => reasons[key]).join(' '),
      fixable:t('Repair a copy to remove exact repeats or flat faces and correct winding.','点击修复副本，清除完全重复面或零面积面并纠正绕序。'),
      verified:t('The STL was reopened. Its triangles match the planned cleanup and the original stays intact.','已重新读取 STL，三角形与预期修复结果一致，原件未改动。')
    };
    const rows = [
      ['faces',t('Triangles','三角面')], ['duplicate',t('Repeated triangles','重复面')],
      ['flat',t('Zero-area triangles','零面积面')], ['wind',t('Faces to reorient','待翻转面')],
      ['open',t('Open edges','开口边')], ['crowded',t('Edges with 3+ faces','共用面过多的边')],
      ['pinch',t('Disconnected vertex fans','扇区分离的顶点')], ['shells',t('Connected shells','连通壳体')]
    ];
    const cell = (key,stats) => {
      if (unavailable(key,stats)) return '<td>—</td>';
      const warn = key !== 'faces' && (key === 'shells' ? stats[key] !== 1 : stats[key] !== 0);
      return (warn ? '<td class="flag">' : '<td>') + stats[key] + '</td>';
    };
    const stats = '<thead><tr><th scope="col">' + t('Measure','指标') + '</th><th scope="col">' +
      t('Original','原件') + '</th>' + (job.after ? '<th scope="col">'+t('Reopened','复验')+'</th>' : '') +
      '</tr></thead><tbody>' + rows.map(([key,name]) => '<tr><th scope="row">' + name + '</th>' +
        cell(key,job.before.stats) + (job.after ? cell(key,job.after.stats) : '') + '</tr>').join('') + '</tbody>';
    const format = values => values.map(x => Number(x.toPrecision(7))).join(' × ');
    return {
      stats, title:titles[job.status], next:next[job.status],
      extent:job.before.format + ' · XYZ ' + format(job.before.size) + t(' model units',' 模型单位'),
      scope:t('Topology only. Self-intersections, drawing tolerances and printability are unchecked.',
        '仅检查拓扑，未验证自相交、图纸公差或可打印性。'),
      method:t('Vertices match by exact position. Winding, edges and connectivity use distinct nonzero-area faces. A dash indicates an unavailable check.',
        '按精确坐标匹配顶点。绕序、边与连通性以去重后的非零面积面为准。短横线表示该项无法判定。')
    };
  }

  function html(job, filename, images, zh) {
    const t = (en,cn) => zh ? cn : en;
    const d = describe(job,zh);
    const title = t('STL topology report','STL 拓扑报告');
    const pictures = images.map((src,i) => {
      const label = i ? t('Reopened copy','复验后的副本') : t('Original','原件');
      const img = /^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(src)
        ? '<img alt="'+ label +'" src="' +src+ '">' : '<p>'+t('Preview unavailable','预览不可用')+'</p>';
      return '<figure><figcaption>'+label+'</figcaption>'+img+'</figure>';
    }).join('');
    return '<!doctype html><html lang="'+(zh?'zh':'en')+'"><head><meta charset="utf-8">' +
      '<meta name="viewport" content="width=device-width,initial-scale=1">' +
      '<meta http-equiv="Content-Security-Policy" content="default-src \'none\';style-src \'unsafe-inline\';img-src data:;base-uri \'none\';form-action \'none\'">' +
      '<title>' + title + '</title><style>body{font:16px/1.55 system-ui,sans-serif;margin:3% auto;max-width:945px;padding:15px;color:#102f36;overflow-wrap:anywhere}' +
      'h1{line-height:1.18;color:#006758}small{color:#526970}main{display:flex;gap:13px;flex-wrap:wrap}figure{flex:1 1 270px;margin:0}' +
      'img{width:100%;background:#10313d;border-radius:13px}table{width:100%;border-collapse:collapse;margin-top:16px}' +
      'th,td{text-align:right;border-bottom:1px solid #ccd;padding:6px}th:first-child{text-align:left}.flag{color:#954307;font-weight:bold}tr,figure{break-inside:avoid}</style></head><body>' +
      '<small>MESH REPAIR MCP · STL PLAYGROUND</small><h1>'+title+'</h1><bdi>'+escape(filename)+'</bdi><p>'+d.extent+'</p><h2>'+d.title+'</h2><p>'+d.next+'</p>' +
      '<p><strong>'+d.scope+'</strong></p><main>'+pictures+'</main><p>'+t('Orange marks visible affected faces.','橙色标记可见缺陷面。')+'</p><table>'+d.stats+'</table><p>'+d.method+'</p></body></html>';
  }
  return {describe,html,diagnostics};
})();

if (typeof module !== 'undefined') module.exports = PlaygroundReport;
if (typeof document !== 'undefined') {
  const $ = id => document.getElementById(id);
  let zh = (new URLSearchParams(location.search).get('lang') || navigator.language).toLowerCase().startsWith('zh');
  const t = (en,cn) => zh ? cn : en;
  const backup = new Map();
  let job, name, input, example, busy = false, error, generation = 0, worker, timer;
  let preview = true;
  const controller = PlaygroundView.controller([$('original'),$('copy')], visible => {
    preview = visible;
    tip();
  });

  function tip() {
    $('tips').textContent = preview
      ? t('Drag or use the arrow keys to rotate','拖动或用方向键旋转')
      : t('View too dense. Zoom out or use local Auto.','视图过密，请缩小或使用本地 Auto。');
  }

  function update() {
    $('live').className = error ? 'error' : '';
    const errors = {
      size:t('Choose a smaller STL, up to 12 MiB and 60,000 triangles.','请选择 12 MiB、6 万面以内的 STL。'),
      multiple:t('Choose one STL file at a time.','每次请选择一个 STL 文件。'),
      format:t('Could not parse this file. Try an intact binary STL or a single ASCII solid.','无法解析。请选择完整的二进制 STL 或只含一个 solid 的 ASCII STL。'),
      empty:t('No triangles found. Choose a non-empty STL.','没有三角面，请选择非空 STL。'),
      range:t('A coordinate is outside the supported numeric range.','检测到超出数值范围的坐标。'),
      worker:t('Use a file below 1 MiB when background workers are unavailable.','无法使用后台线程时，请选择 1 MiB 内的文件。'),
      timeout:t('Inspection timed out. Try a smaller mesh.','检查超时，请尝试更小的网格。')
    };
    $('live').textContent = busy ? t('Checking the STL locally…','正在本机检查 STL…') :
      error ? (errors[error] || t('Could not inspect this file. Try local Auto.','无法检查此文件，请尝试本地 Auto。')) : '';
    for (const key of ['bracket','open']) $(key).setAttribute('aria-pressed', String(example===key));
    $('viewer').hidden = $('result').hidden = !job;
    $('feedback').hidden = !job && !error;
    $('diagnostics').value = $('feedback').hidden ? '' : PlaygroundReport.diagnostics(job,error);
    $('copyStatus').textContent = '';
    $('save').hidden = job?.status !== 'verified';
    $('repair').hidden = job?.status !== 'fixable';
    if (!job) return;
    $('second').hidden = !job.after;
    $('source').textContent = (example ? t('Example · ','示例 · ') : '') + name;
    const count = model => model.stats.faces.toLocaleString(zh ? 'zh-CN':'en-US') + t(' triangles',' 个面');
    $('beforeCount').textContent = count(job.before);
    $('afterCount').textContent = job.after ? count(job.after) : '';
    const d = PlaygroundReport.describe(job,zh);
    $('counts').innerHTML = d.stats;
    $('decision').dataset.stage = job.status;
    $('outcome').textContent = d.title;
    $('next').textContent = d.next;
    for (const id of ['extent','method','scope']) $(id).textContent = d[id];
    tip();
    controller.schedule();
  }

  function localize() {
    const lang = zh ? 'zh' : 'en';
    document.documentElement.lang = lang;
    document.title = t('STL Playground','STL 在线体验') + ' · Mesh Repair MCP';
    $('language').textContent = zh ? 'English' : '中文';
    for (const el of document.querySelectorAll('[data-zh], [data-label]')) {
      if (el.dataset.label) {
        if (!backup.has(el)) backup.set(el,el.getAttribute('aria-label'));
        el.setAttribute('aria-label',zh ? el.dataset.label : backup.get(el));
      } else {
        if (!backup.has(el)) backup.set(el,el.textContent);
        el.textContent = zh ? el.dataset.zh : backup.get(el);
      }
    }
    for (const id of ['home','auto','drawing','gallery']) $(id).search = '?lang='+lang;
    update();
  }

  function start(filename, key) {
    if (worker) worker.terminate();
    clearTimeout(timer);
    name = filename;
    example = key;
    job = input = error = null;
    $('feedback').open = false;
    busy = true;
    controller.set(null,null);
    update();
    return ++generation;
  }

  function finish(id, response) {
    if (id !== generation || !busy) return;
    clearTimeout(timer);
    worker?.terminate();
    worker = null;
    busy = false;
    if (response.error) { error = response.error; input = null; }
    else job = response;
    update();
    if (job) controller.set(job.before, job.after);
  }

  function processBytes(id, bytes, repair) {
    if (id !== generation) return;
    input = bytes;
    const fallback = () => {
      if (id !== generation || !busy) return;
      if (bytes.byteLength > 1024*1024) return finish(id,{error:'worker'});
      try { finish(id,PlaygroundMesh.run(bytes,repair)); }
      catch (e) { finish(id,{error:e.message}); }
    };
    try {
      worker = new Worker('mesh.js');
      worker.onmessage = ({data}) => finish(id,data);
      worker.onerror = fallback;
      timer = setTimeout(() => finish(id,{error:'timeout'}),25000);
      const copy = bytes.slice(0);
      worker.postMessage({bytes:copy,repair},[copy]);
    } catch { fallback(); }
  }

  async function choose(files) {
    if (!files.length) return;
    const file = files[0], id = start(file.name);
    if (files.length !== 1) return finish(id,{error:'multiple'});
    if (file.size > PlaygroundMesh.fileLimit) return finish(id,{error:'size'});
    try { processBytes(id, await file.arrayBuffer(), false); }
    catch { finish(id,{error:'read'}); }
  }

  function examplePart(key) {
    const id = start(key==='open' ? 'open.stl':'bracket.stl',key);
    let bytes = Uint8Array.from(atob(BRACKET_STL), c => c.charCodeAt(0)).buffer;
    if (key === 'open') {
      // Remove two adjacent top triangles from a clean part, leaving an open surface.
      const clean = PlaygroundMesh.run(bytes,true).bytes;
      const data = new Uint8Array(clean);
      const open = new Uint8Array(data.length - 100);
      const k = 84 + 50*34;
      open.set(data.subarray(0,k));
      open.set(data.subarray(k+100),k);
      bytes = open.buffer;
      new DataView(bytes).setUint32(80,(open.length-84)/50,true);
    }
    processBytes(id,bytes,key==='bracket');
  }

  function download(data, suffix, mime) {
    const blob = new Blob([data],{type:mime});
    const link = document.createElement('a');
    link.download = name.replace(/\.stl$/i,'').replace(/[^a-z0-9_\u3400-\u9fff-]/gi,'_').slice(0,90) + suffix;
    link.href = URL.createObjectURL(blob);
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href),30000);
  }

  $('browse').onclick = () => $('file').click();
  $('feedbackLink').onclick = () => {
    $('feedback').open = true;
    $('feedback').querySelector('summary').focus();
  };
  $('copyDiagnostics').onclick = async () => {
    const field = $('diagnostics'), id = generation;
    if (!field.value || busy) return;
    try {
      await navigator.clipboard.writeText(field.value);
      if (id === generation) $('copyStatus').textContent = t('Summary copied.','已复制摘要。');
    } catch {
      if (id !== generation) return;
      field.focus();
      field.select();
      $('copyStatus').textContent = t('Text selected. Use Copy.','已选中文字，请手动复制。');
    }
  };
  $('file').onchange = () => {
    const files = Array.from($('file').files);
    $('file').value = '';
    choose(files);
  };
  $('bracket').onclick = () => examplePart('bracket');
  $('open').onclick = () => examplePart('open');
  $('repair').onclick = () => {
    if (job?.status !== 'fixable') return;
    const bytes = input;
    processBytes(start(name,example),bytes,true);
  };
  $('save').onclick = () => {
    if (job?.status === 'verified' && job.bytes) download(job.bytes,'-repaired.stl','model/stl');
  };
  $('report').onclick = () => {
    if (!job) return;
    const images = [controller.image(0)];
    if (job.after) images.push(controller.image(1));
    download(PlaygroundReport.html(job,name,images,zh),'-report.html','text/html;charset=utf-8');
  };
  // Prevent a dropped file from navigating away from the checker.
  for (const type of ['dragover','drop']) document.addEventListener(type, e => {
    e.preventDefault();
    $('tray').classList.toggle('over', type === 'dragover');
    if (type === 'drop') choose(Array.from(e.dataTransfer.files));
  });
  document.addEventListener('dragleave',e => { if (!e.relatedTarget) $('tray').classList.remove('over'); });
  $('language').onclick = () => {
    zh = !zh;
    localize();
    if (location.protocol !== 'file:') history.replaceState(null,'','?lang='+(zh?'zh':'en'));
  };
  $('reset').onclick = () => controller.reset();
  $('top').onclick = () => controller.reset(true);
  $('in').onclick = () => controller.zoom(1.23);
  $('out').onclick = () => controller.zoom(1/1.23);
  for (const key of ['wire','issues']) $(key).onclick = () => {
    controller.camera[key] = !controller.camera[key];
    $(key).setAttribute('aria-pressed',String(controller.camera[key]));
    controller.schedule();
  };

  localize();
  examplePart('bracket');
}
