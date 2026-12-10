import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const $ = (s) => document.querySelector(s);

/* ---------------- Viewer ---------------- */
const vp = $('#viewport');
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
vp.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
const camera = new THREE.PerspectiveCamera(40, 1, 0.05, 2000);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;

const sun = new THREE.DirectionalLight(0xffffff, 2.2);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
scene.add(sun, new THREE.HemisphereLight(0xbfd4ff, 0x3a3226, 0.6));

const grid = new THREE.GridHelper(40, 40, 0x56606e, 0x2d333c);
scene.add(grid);
const shadowGround = new THREE.Mesh(new THREE.PlaneGeometry(200, 200), new THREE.ShadowMaterial({ opacity: 0.28 }));
shadowGround.rotation.x = -Math.PI / 2; shadowGround.receiveShadow = true; scene.add(shadowGround);

let current = null, wire = false, home = null;
const BGS = [null, 0xf1f1ee, 0x0b0c0f, 0x7fa6d6];
let bgIdx = 0;

function resize() {
  const r = vp.getBoundingClientRect();
  renderer.setSize(r.width, r.height, false);
  camera.aspect = r.width / Math.max(r.height, 1); camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(vp); resize();
renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });

function frame(obj) {
  const box = new THREE.Box3().setFromObject(obj);
  const size = box.getSize(new THREE.Vector3()), c = box.getCenter(new THREE.Vector3());
  const r = Math.max(size.x, size.y, size.z) || 1;
  const d = r * 1.9;
  camera.near = r / 100; camera.far = r * 100; camera.updateProjectionMatrix();
  camera.position.set(c.x + d * 0.8, c.y + d * 0.55, c.z + d * 0.9);
  controls.target.copy(c); controls.update();
  sun.position.set(c.x + r * 1.5, c.y + r * 2.5, c.z + r * 1.2);
  sun.target.position.copy(c); scene.add(sun.target);
  const s = sun.shadow.camera; s.left = s.bottom = -r * 1.6; s.right = s.top = r * 1.6; s.near = 0.1; s.far = r * 8; s.updateProjectionMatrix();
  shadowGround.position.y = box.min.y - 0.002; grid.position.y = box.min.y;
  const gs = Math.ceil(r * 3); grid.scale.setScalar(gs / 40);
  home = { pos: camera.position.clone(), target: c.clone() };
}

function showScene(gltf) {
  if (current) { scene.remove(current); current.traverse(o => { o.geometry?.dispose(); }); }
  current = gltf.scene;
  current.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; if (wire) setWire(o, true); } });
  scene.add(current); frame(current);
  $('#empty').hidden = true;
  const list = $('#nodes'); list.innerHTML = '';
  const root = current.children[0] || current;
  (root.children.length ? root.children : [root]).forEach(n => {
    const li = document.createElement('li');
    li.innerHTML = `<input type="checkbox" checked><div>${n.name || 'node'}<small></small></div>`;
    li.querySelector('input').onchange = e => n.visible = e.target.checked;
    li.querySelector('small').textContent = nodeNotes[n.name] || '';
    list.appendChild(li);
  });
}
const setWire = (m, v) => (Array.isArray(m.material) ? m.material : [m.material]).forEach(x => x.wireframe = v);
const loader = new GLTFLoader();
let nodeNotes = {};

async function loadGlbUrl(url) {
  const gltf = await loader.loadAsync(url);
  showScene(gltf);
}

$('#toolbar').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  const a = b.dataset.act;
  if (a === 'wire') { wire = !wire; b.classList.toggle('on', wire); current?.traverse(o => o.isMesh && setWire(o, wire)); }
  if (a === 'grid') { grid.visible = !grid.visible; b.classList.toggle('on', grid.visible); }
  if (a === 'spin') { controls.autoRotate = !controls.autoRotate; controls.autoRotateSpeed = 2.5; b.classList.toggle('on', controls.autoRotate); }
  if (a === 'bg') { bgIdx = (bgIdx + 1) % BGS.length; scene.background = BGS[bgIdx] === null ? null : new THREE.Color(BGS[bgIdx]); vp.style.background = ''; $('#stage').style.background = BGS[bgIdx] === null ? '' : '#' + BGS[bgIdx].toString(16).padStart(6, '0'); }
  if (a === 'reset' && home) { camera.position.copy(home.pos); controls.target.copy(home.target); controls.update(); }
  if (a === 'shot') { renderer.render(scene, camera); const l = document.createElement('a'); l.download = (lastJob?.name || 'model') + '_view.png'; l.href = renderer.domElement.toDataURL('image/png'); l.click(); }
});

/* ---------------- Source image ---------------- */
let imageData = null; // data URL
const drop = $('#drop'), fileIn = $('#file');
function setImage(file) {
  if (!file || !file.type.startsWith('image/')) return;
  const rd = new FileReader();
  rd.onload = () => {
    imageData = rd.result;
    $('#thumb').src = imageData; $('#thumb').hidden = false; $('#dropHint').hidden = true; $('#clearImg').hidden = false;
    if (!MODE_USER_PICKED) setMode('inflate');
    renderModes();
  };
  rd.readAsDataURL(file);
}
drop.onclick = () => fileIn.click();
fileIn.onchange = () => setImage(fileIn.files[0]);
['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('over'); }));
['dragleave', 'drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove('over'); }));
drop.addEventListener('drop', e => setImage(e.dataTransfer.files[0]));
addEventListener('paste', e => { const f = [...(e.clipboardData?.files || [])].find(f => f.type.startsWith('image/')); if (f) setImage(f); });
$('#clearImg').onclick = () => { imageData = null; $('#thumb').hidden = true; $('#dropHint').hidden = false; $('#clearImg').hidden = true; fileIn.value = ''; if (IMG_MODES[mode]) { setMode('auto'); } renderModes(); };

/* ---------------- Modes & params ---------------- */
const IMG_MODES = {
  inflate: { label: '🫧 Siluet → Şişirilmiş', help: 'Arka planı ayıklar, silueti iki yüzlü yumuşak bir hacme şişirir. Görsel ön ve arka yüze kaplanır. Karakter, ikon, logo, sticker için ideal.',
    params: [['height', 'Yükseklik (m)', 0.5, 6, 0.1, 2], ['depth', 'Kalınlık (m)', 0.1, 3, 0.05, 0.8], ['resolution', 'Çözünürlük', 32, 160, 8, 96], ['threshold', 'Arka plan eşiği', 5, 120, 1, 40]] },
  relief: { label: '🏔 Kabartma (relief)', help: 'Görselin parlaklığını derinliğe çevirir (litofan / kabartma levha). Tuval fotoğraflar, desenler ve dokular için.',
    params: [['height', 'Yükseklik (m)', 0.5, 6, 0.1, 2], ['depth', 'Derinlik (m)', 0.02, 1.5, 0.02, 0.35], ['resolution', 'Çözünürlük', 32, 180, 8, 112], ['smooth', 'Yumuşatma', 0, 4, 1, 1], ['threshold', 'Arka plan eşiği', 5, 120, 1, 40]],
    checks: [['invert', 'Parlak = çukur (ters)', false], ['cutout', 'Arka planı kes (siluet)', true]] },
  lathe: { label: '🏺 Döndürme (vazo/kule)', help: 'Silüetin yarı profilini Y ekseni etrafında döndürür; görsel yüzeye sarılır. Vazo, şişe, kule, kadeh, minare gibi simetrik nesneler.',
    params: [['height', 'Yükseklik (m)', 0.5, 8, 0.1, 2.5], ['resolution', 'Profil çözünürlüğü', 24, 128, 4, 80], ['segments', 'Çevre dilimi', 12, 96, 4, 48], ['threshold', 'Arka plan eşiği', 5, 120, 1, 40]] },
};
let PRESETS = {}, mode = 'auto', MODE_USER_PICKED = false;

async function init() {
  PRESETS = await (await fetch('/api/presets')).json();
  renderModes(); setMode('auto');
  try { const h = JSON.parse(localStorage.getItem('glbStudioHistory') || '[]'); history = h; renderHistory(); } catch {}
}

function renderModes() {
  const box = $('#modes'); box.innerHTML = '<div class="grp">Görselden</div>';
  for (const [k, m] of Object.entries(IMG_MODES)) {
    const b = document.createElement('button'); b.textContent = m.label; b.dataset.mode = k;
    if (!imageData) { b.classList.add('dis'); b.title = 'Önce bir görsel yükle'; }
    box.appendChild(b);
  }
  box.insertAdjacentHTML('beforeend', '<div class="grp">Hazır şablon (görsel varsa renk paleti alınır)</div>');
  const a = document.createElement('button'); a.textContent = '✨ Otomatik (açıklamadan)'; a.dataset.mode = 'auto'; box.appendChild(a);
  for (const [k, p] of Object.entries(PRESETS)) { const b = document.createElement('button'); b.textContent = p.label; b.dataset.mode = k; box.appendChild(b); }
  box.querySelectorAll('button').forEach(b => { b.classList.toggle('on', b.dataset.mode === mode); b.onclick = () => { if (b.classList.contains('dis')) return; MODE_USER_PICKED = true; setMode(b.dataset.mode); }; });
}

function setMode(m) {
  mode = m; renderModes();
  const box = $('#params'); box.innerHTML = '';
  let defs = [], checks = [], help = '';
  if (IMG_MODES[m]) { defs = IMG_MODES[m].params; checks = IMG_MODES[m].checks || []; help = IMG_MODES[m].help; }
  else if (m === 'auto') { help = 'Açıklamadaki anahtar kelimelerden (değirmen, kulübe, fener, çam…) en uygun şablonu seçer.'; }
  else if (PRESETS[m]) { defs = PRESETS[m].params; help = 'Procedural, modüler ve animasyona hazır pivotlu şablon. Görsel yüklersen baskın renkler malzemelere uygulanır.'; }
  $('#modeHelp').textContent = help;
  defs.forEach(([key, label, min, max, step, val]) => {
    const d = document.createElement('div'); d.className = 'p';
    d.innerHTML = `<div class="l"><span>${label}</span><b>${val}</b></div><input type="range" data-k="${key}" min="${min}" max="${max}" step="${step}" value="${val}">`;
    d.querySelector('input').oninput = e => d.querySelector('b').textContent = e.target.value;
    box.appendChild(d);
  });
  checks.forEach(([key, label, val]) => {
    const l = document.createElement('label'); l.className = 'chk';
    l.innerHTML = `<input type="checkbox" data-c="${key}" ${val ? 'checked' : ''}> ${label}`; box.appendChild(l);
  });
  if (!IMG_MODES[m]) {
    const l = document.createElement('label'); l.className = 'chk';
    l.innerHTML = `<input type="checkbox" data-c="use_palette" checked> Görselin renk paletini uygula`; box.appendChild(l);
  }
}

function collect() {
  const params = {};
  $('#params').querySelectorAll('input[type=range]').forEach(i => params[i.dataset.k] = +i.value);
  $('#params').querySelectorAll('input[type=checkbox]').forEach(i => params[i.dataset.c] = i.checked);
  return params;
}

/* ---------------- Generate ---------------- */
let lastJob = null, history = [];
const status = (t, c = '') => { const s = $('#status'); s.textContent = t; s.className = c; };

$('#go').onclick = async () => {
  if (IMG_MODES[mode] && !imageData) return status('Bu yöntem için görsel gerekli.', 'err');
  const btn = $('#go'); btn.disabled = true; $('#busy').hidden = false;
  $('#busyText').textContent = $('#wantPreview').checked ? 'Model üretiliyor ve önizleme render ediliyor…' : 'Model üretiliyor…';
  status('');
  try {
    const res = await fetch('/api/generate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
      mode, params: collect(), prompt: $('#prompt').value, name: $('#name').value, image: imageData, preview: $('#wantPreview').checked }) });
    const j = await res.json();
    if (!res.ok) throw new Error(j.error || res.statusText);
    await show(j);
    history.unshift({ ...j, t: Date.now() }); history = history.slice(0, 12);
    localStorage.setItem('glbStudioHistory', JSON.stringify(history)); renderHistory();
    status(`Hazır — ${j.stats.triangles.toLocaleString('tr')} üçgen, ${j.stats.seconds} sn`, 'ok');
  } catch (e) { status(e.message, 'err'); }
  finally { btn.disabled = false; $('#busy').hidden = true; }
};

async function show(j) {
  lastJob = j; nodeNotes = j.notes || {};
  await loadGlbUrl(j.glb + '?v=' + j.id);
  const s = j.stats;
  $('#stats').innerHTML = [['Vertex', s.vertices.toLocaleString('tr')], ['Üçgen', s.triangles.toLocaleString('tr')], ['Malzeme', s.materials], ['Doku', s.textures], ['Düğüm', s.nodes], ['Boyut', (s.bytes / 1024).toFixed(0) + ' KB']]
    .map(([k, v]) => `<div><b>${v}</b><span>${k}</span></div>`).join('');
  $('#downloads').innerHTML = `<a href="${j.glb}" download>⬇ ${j.name}.glb</a><a href="${j.zip}">⬇ ${j.name}_asset.zip (README + GLB)</a>` + (j.preview ? `<a href="${j.preview}" download>⬇ 4 açılı önizleme PNG</a>` : '');
  if (j.preview) { $('#previewImg').src = j.preview; $('#previewLink').href = j.preview; $('#previewLink').hidden = false; $('#previewNone').hidden = true; }
  else { $('#previewLink').hidden = true; $('#previewNone').hidden = false; }
}

function renderHistory() {
  const ul = $('#history'); ul.innerHTML = '';
  if (!history.length) { ul.innerHTML = '<li class="muted">Bu oturumda üretim yok.</li>'; return; }
  history.forEach(j => {
    const li = document.createElement('li');
    li.innerHTML = `${j.name}<small>${j.mode} · ${j.stats.triangles.toLocaleString('tr')} üçgen</small>`;
    li.onclick = () => show(j).catch(() => status('Dosya sunucuda artık yok.', 'err'));
    ul.appendChild(li);
  });
}

/* Open any local .glb */
$('#openGlb').onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  const url = URL.createObjectURL(f); nodeNotes = {};
  try { await loadGlbUrl(url); status(`${f.name} açıldı.`, 'ok'); $('#downloads').innerHTML = ''; } catch (er) { status('GLB okunamadı: ' + er.message, 'err'); }
};

init();
