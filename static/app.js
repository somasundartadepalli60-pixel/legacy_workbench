'use strict';
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
let result = null, tab = 'overview', pid = null, samples = [], view = {phase: 'after', fn: 0};

async function api(path, opts) {
  const r = await fetch(path, opts);
  const ct = r.headers.get('content-type') || '';
  const d = ct.includes('json') ? await r.json() : null;
  if (!r.ok) throw Object.assign(new Error(d && d.error || r.statusText), {line: d && d.line});
  return d;
}
const post = (p, b) => api(p, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)});
function status(msg, err) { const s = $('#status'); s.textContent = msg; s.className = 'status' + (err ? ' err' : ''); }

async function init() {
  samples = await api('/api/samples');
  samples.forEach((s, i) => $('#sample').add(new Option(s.name, i)));
  $('#sample').onchange = e => {
    if (e.target.value === '') return;
    const s = samples[+e.target.value];
    $('#src').value = s.source; $('#lang').value = s.lang; pid = null; result = null; setExport(); render();
  };
  $('#run').onclick = run; $('#save').onclick = save;
  document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => {
    document.querySelectorAll('#tabs button').forEach(x => x.classList.remove('on'));
    b.classList.add('on'); tab = b.dataset.t; render();
  });
  loadProjects();
}

async function run() {
  const source = $('#src').value;
  if (!source.trim()) return status('Enter some source code first.', true);
  status('Analysing, transpiling and verifying…');
  $('#run').disabled = true;
  try {
    result = await post('/api/pipeline', {source, lang: $('#lang').value, project_id: pid});
    view = {phase: 'after', fn: 0};
    const v = result.verify;
    status(`Done in ${result.seconds}s — ${v.passed.python}/${v.total} generated tests pass, coverage ${result.coverage.coverage_pct}%.`);
    setExport(); loadProjects();
  } catch (e) { result = null; status(e.line ? `Line ${e.line}: ${e.message}` : e.message, true); }
  $('#run').disabled = false; render();
}

async function save() {
  const source = $('#src').value;
  if (!source.trim()) return;
  const name = prompt('Project name', pid ? '' : 'My legacy program');
  if (name === null) return;
  const r = await post('/api/projects', {id: pid, name: name || 'Untitled', source, lang: $('#lang').value || (/^\s*\d/.test(source) ? 'basic' : 'c')});
  pid = r.id; status('Saved. Run the pipeline to attach results to this project.'); loadProjects();
}

function setExport() {
  const a = $('#export');
  a.classList.toggle('disabled', !(pid && result));
  a.href = pid ? `/api/export/${pid}` : '#';
}

async function loadProjects() {
  const list = await api('/api/projects'), ul = $('#projects');
  ul.innerHTML = list.length ? '' : '<li class="muted">No saved projects yet.</li>';
  list.forEach(p => {
    const li = document.createElement('li');
    li.innerHTML = `<span>${esc(p.name)} <small>${p.lang}${p.debt_after != null ? ' · debt ' + p.debt_after : ''}</small></span><button class="x" title="Delete">✕</button>`;
    li.onclick = async e => {
      if (e.target.classList.contains('x')) {
        if (confirm('Delete this project?')) { await api('/api/projects/' + p.id, {method: 'DELETE'}); if (pid === p.id) pid = null; loadProjects(); }
        return;
      }
      const d = await api('/api/projects/' + p.id);
      pid = d.id; $('#src').value = d.source; $('#lang').value = d.lang; result = d.result; setExport(); render();
      status(`Opened “${d.name}”.`);
    };
    ul.appendChild(li);
  });
}

function metricCards(m, base) {
  const keys = [['debt_score', 'Debt score'], ['gotos', 'GOTOs'], ['gosubs', 'GOSUBs'], ['cyclomatic', 'Cyclomatic'], ['loops', 'Loops'],
    ['dead_stores', 'Dead stores'], ['unreachable_blocks', 'Unreachable'], ['uninitialized_uses', 'Implicit init'], ['max_nesting', 'Max nesting'], ['statements', 'Statements']];
  return '<div class="cards">' + keys.map(([k, l]) => {
    const d = base ? ` <span class="${m[k] < base[k] ? 'good' : m[k] > base[k] ? 'bad' : ''}">${base[k]} → ${m[k]}</span>` : '';
    return `<div class="card"><b>${m[k]}</b><span>${l}</span>${base ? '<br>' + d : ''}</div>`;
  }).join('') + '</div>';
}

function cfgSvg(cfg) {
  const nodes = cfg.nodes, byId = Object.fromEntries(nodes.map(n => [n.id, n]));
  const out = {}; cfg.edges.forEach(e => (out[e.from] = out[e.from] || []).push(e));
  const level = {}, q = [];
  if (nodes.length) { level[nodes[0].id] = 0; q.push(nodes[0].id); }
  while (q.length) { const x = q.shift(); (out[x] || []).forEach(e => { if (!(e.to in level) && !e.back) { level[e.to] = level[x] + 1; q.push(e.to); } }); }
  nodes.forEach(n => { if (!(n.id in level)) level[n.id] = 0; });
  const cols = {}; nodes.forEach(n => (cols[level[n.id]] = cols[level[n.id]] || []).push(n));
  const W = 250, pos = {}; let H = 0, maxx = 0, y = 20;
  Object.keys(cols).map(Number).sort((a, b) => a - b).forEach(l => {
    let x = 20, rowH = 0;
    cols[l].forEach(n => { const h = 24 + 14 * n.lines.length; pos[n.id] = {x, y, h}; x += W + 30; rowH = Math.max(rowH, h); });
    maxx = Math.max(maxx, x); y += rowH + 46; H = y;
  });
  let s = `<svg width="${maxx + 20}" height="${H + 20}"><defs><marker id="ar" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" fill="currentColor"/></marker></defs>`;
  cfg.edges.forEach(e => {
    const a = pos[e.from], b = pos[e.to]; if (!a || !b) return;
    const col = e.kind === 'true' ? 'var(--ok)' : e.kind === 'false' ? 'var(--bad)' : e.kind === 'call' || e.kind === 'return' ? 'var(--warn)' : 'var(--muted)';
    const x1 = a.x + W / 2, y1 = a.y + a.h, x2 = b.x + W / 2, y2 = b.y;
    const d = e.back || y2 <= y1 ? `M${a.x + W} ${a.y + a.h / 2} C${a.x + W + 50} ${a.y + a.h / 2} ${b.x + W + 50} ${b.y + 12} ${b.x + W} ${b.y + 12}` : `M${x1} ${y1} C${x1} ${y1 + 25} ${x2} ${y2 - 25} ${x2} ${y2}`;
    s += `<path d="${d}" fill="none" stroke="${col}" style="color:${col}" stroke-width="1.5" ${e.back ? 'stroke-dasharray="5 3"' : ''} marker-end="url(#ar)"/>`;
  });
  nodes.forEach(n => {
    const p = pos[n.id];
    s += `<rect class="n ${n.dead ? 'dead' : ''} ${n.loop ? 'loop' : ''}" x="${p.x}" y="${p.y}" width="${W}" height="${p.h}" rx="6"/>`;
    s += `<text x="${p.x + 8}" y="${p.y + 15}" style="font-weight:700">B${n.id}${n.line ? ' · line ' + n.line : ''}${n.loop ? ' ⟲' : ''}${n.dead ? ' (dead)' : ''}</text>`;
    n.lines.forEach((t, i) => s += `<text x="${p.x + 8}" y="${p.y + 31 + i * 14}">${esc(t)}</text>`);
  });
  return `<div class="svgwrap">${s}</svg></div>`;
}

function picker() {
  const fns = result[view.phase].functions;
  return `<div class="row inline"><select id="ph"><option value="before"${view.phase === 'before' ? ' selected' : ''}>Original</option><option value="after"${view.phase === 'after' ? ' selected' : ''}>After refactoring</option></select>
  <select id="fn">${fns.map((f, i) => `<option value="${i}"${i === view.fn ? ' selected' : ''}>${esc(f.name)}</option>`).join('')}</select></div>`;
}
function bindPicker() {
  $('#ph').onchange = e => { view.phase = e.target.value; view.fn = 0; render(); };
  $('#fn').onchange = e => { view.fn = +e.target.value; render(); };
}

function render() {
  const p = $('#panel');
  if (!result) { p.innerHTML = '<p class="muted">Pick a sample or paste code, then press <b>Analyze &amp; transpile</b>.</p>'; return; }
  const r = result, v = r.verify;
  if (tab === 'overview') {
    p.innerHTML = `<p class="muted">${r.lang.toUpperCase()} · ${r.lines} lines · ${r.tokens} tokens. Debt score = weighted count of jumps, dead code and complexity (0 = clean). Arrows show before → after.</p>` +
      metricCards(r.after.metrics, r.before.metrics) + '<h3>Findings in original code</h3>' +
      (r.before.findings.length ? '<table><tr><th>Severity</th><th>Line</th><th>Func</th><th>Finding</th></tr>' + r.before.findings.map(f =>
        `<tr><td class="sv-${f.severity}">${f.severity}</td><td>${f.line || ''}</td><td>${esc(f.func)}</td><td>${esc(f.message)}</td></tr>`).join('') + '</table>' : '<p class="muted">No findings.</p>');
  } else if (tab === 'cfg') {
    const f = r[view.phase].functions[view.fn];
    p.innerHTML = picker() + `<p class="muted">Cyclomatic complexity ${f.cyclomatic}. Green = true edge, red = false edge, orange = call/return, dashed = back edge, blue border = loop header, red dashed = unreachable.</p>` + cfgSvg(f.cfg);
    bindPicker();
  } else if (tab === 'flow') {
    const f = r[view.phase].functions[view.fn];
    p.innerHTML = picker() + `<p class="muted">Reaching-definition def-use chains (${f.chains.length}).</p><table><tr><th>Variable</th><th>Defined at line</th><th>Used at line</th></tr>` +
      f.chains.map(c => `<tr><td><code>${esc(c.var)}</code></td><td>${c.def || '—'}</td><td>${c.use || '—'}</td></tr>`).join('') + '</table>';
    bindPicker();
  } else if (tab === 'log') {
    p.innerHTML = r.log.length ? `<p class="muted">${r.log.length} semantics-preserving rewrites applied.</p><table><tr><th>Rule</th><th>Line</th><th>Detail</th></tr>` +
      r.log.map(l => `<tr><td>${l.rule}</td><td>${l.line || ''}</td><td><code>${esc(l.detail)}</code></td></tr>`).join('') + '</table>' : '<p class="muted">Nothing to rewrite — the code is already clean.</p>';
  } else if (tab === 'py') p.innerHTML = `<pre>${esc(r.python)}</pre>`;
  else if (tab === 'js') p.innerHTML = `<pre>${esc(r.javascript)}</pre>`;
  else if (tab === 'tests') {
    const c = r.coverage;
    p.innerHTML = `<p class="muted">${r.vectors.length} synthesized vectors · CFG edge coverage ${c.coverage_pct}% (${c.edges_covered}/${c.edges_total}) · ${c.attempts} candidates tried, ${c.discarded} discarded (runtime faults / timeouts). Expected output was recorded from the <i>original</i> program.</p>
    <table><tr><th>#</th><th>stdin</th><th>expected stdout</th><th>why kept</th></tr>` + r.vectors.map((t, i) =>
      `<tr><td>${i}</td><td><code>${esc(t.stdin.trim())}</code></td><td><code>${esc(t.stdout.slice(0, 120))}</code></td><td>${esc(t.reason)}</td></tr>`).join('') +
      `</table><h3>test_transpiled.py</h3><pre>${esc(r.tests_py)}</pre>`;
  } else if (tab === 'verify') {
    const ok = (b) => b === null ? '<span class="muted">n/a</span>' : b ? '<span class="good">✓</span>' : '<span class="bad">✗</span>';
    p.innerHTML = `<p class="${v.all_passed ? 'good' : 'bad'}"><b>${v.all_passed ? 'All outputs identical' : 'Differences found'}</b> — optimized IR ${v.passed.optimized_ir}/${v.total}, Python ${v.passed.python}/${v.total}, JavaScript ${v.node_available ? v.passed.javascript + '/' + v.total : 'skipped (node not installed)'}.</p>
    <table><tr><th>#</th><th>stdin</th><th>Optimized IR</th><th>Python</th><th>JS</th><th></th></tr>` + v.rows.map(x =>
      `<tr><td>${x.i}</td><td><code>${esc(x.stdin)}</code></td><td>${ok(x.optimized_ir)}</td><td>${ok(x.python)}</td><td>${ok(x.javascript)}</td><td>${esc(x.detail || '')}</td></tr>`).join('') + '</table>';
  } else if (tab === 'ir') p.innerHTML = `<pre>${esc(r.ir)}</pre>`;
}
init();
