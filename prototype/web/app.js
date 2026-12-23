import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { runClientPipeline } from './client_engine.js';

const CAMERA_PRESETS = {
  front: { pos: new THREE.Vector3(0.0, 1.00, 3.65), target: new THREE.Vector3(0, 0.90, 0) },
  back: { pos: new THREE.Vector3(0.0, 1.00, -3.65), target: new THREE.Vector3(0, 0.90, 0) },
  'three-quarter': { pos: new THREE.Vector3(2.10, 1.48, 2.95), target: new THREE.Vector3(0, 0.90, 0) },
  reset: { pos: new THREE.Vector3(2.10, 1.48, 2.95), target: new THREE.Vector3(0, 0.90, 0) },
};

const state = {
  category: 't-shirt',
  resolution: 32,
  quantizeColors: 16,
  voxelDepth: 0.022,
  useMlRembg: false,
  useSample: true,
  frontFile: null,
  backFile: null,
  frontObjectUrl: null,
  backObjectUrl: null,
  garmentVisible: true,
  mannequinVisible: true,
  wireframe: false,
  busy: false,
  currentRoot: null,
  garmentNode: null,
  mannequinNode: null,
  mode: 'server', // 'server' (FastAPI + core-c) | 'static' (GitHub Pages js-client)
  clientSceneUrl: null,
  clientGarmentUrl: null,
};

const els = {
  badgeEngine: document.getElementById('badge-engine'),
  badgeEngineText: document.getElementById('badge-engine-text'),
  badgeSeg: document.getElementById('badge-seg'),
  badgeSegText: document.getElementById('badge-seg-text'),
  categoryBtns: Array.from(document.querySelectorAll('.seg-btn[data-category]')),
  quantBtns: Array.from(document.querySelectorAll('.quant-btn[data-colors]')),
  fileFront: document.getElementById('file-front'),
  fileBack: document.getElementById('file-back'),
  dropFront: document.getElementById('drop-front'),
  dropBack: document.getElementById('drop-back'),
  thumbFront: document.getElementById('thumb-front'),
  thumbBack: document.getElementById('thumb-back'),
  nameFront: document.getElementById('name-front'),
  nameBack: document.getElementById('name-back'),
  btnSample: document.getElementById('btn-sample'),
  sliderResolution: document.getElementById('slider-resolution'),
  valResolution: document.getElementById('val-resolution'),
  valQuantize: document.getElementById('val-quantize'),
  sliderDepth: document.getElementById('slider-depth'),
  valDepth: document.getElementById('val-depth'),
  chkMlRembg: document.getElementById('chk-ml-rembg'),
  btnGenerate: document.getElementById('btn-generate'),
  btnGenerateLabel: document.getElementById('btn-generate-label'),
  dlScene: document.getElementById('dl-scene'),
  dlGarment: document.getElementById('dl-garment'),
  statusMessage: document.getElementById('status-message'),
  inspectorDims: document.getElementById('inspector-dims'),
  previewGridFront: document.getElementById('preview-grid-front'),
  previewGridBack: document.getElementById('preview-grid-back'),
  inspectorLabelFront: document.getElementById('inspector-label-front'),
  inspectorLabelBack: document.getElementById('inspector-label-back'),
  canvasContainer: document.getElementById('canvas-container'),
  loadingOverlay: document.getElementById('loading-overlay'),
  loadingText: document.getElementById('loading-text'),
  toggleGarment: document.getElementById('toggle-garment'),
  toggleMannequin: document.getElementById('toggle-mannequin'),
  toggleWireframe: document.getElementById('toggle-wireframe'),
  camBtns: Array.from(document.querySelectorAll('.cam-btn[data-cam]')),
  statTris: document.getElementById('stat-tris'),
  statVerts: document.getElementById('stat-verts'),
  statGrid: document.getElementById('stat-grid'),
  statEngine: document.getElementById('stat-engine'),
  statSeg: document.getElementById('stat-seg'),
};

// --- Three.js Scene Setup ---
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
renderer.outputColorSpace = THREE.SRGBColorSpace;
els.canvasContainer.appendChild(renderer.domElement);

const scene = new THREE.Scene();

const camera = new THREE.PerspectiveCamera(36, 1, 0.05, 40);
camera.position.copy(CAMERA_PRESETS['three-quarter'].pos);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.target.copy(CAMERA_PRESETS['three-quarter'].target);
controls.minDistance = 0.85;
controls.maxDistance = 6.5;
controls.maxPolarAngle = Math.PI * 0.495;
controls.update();

// Lighting rig: hemisphere + shadow key + balanced fill & rim for dark fabrics
const hemiLight = new THREE.HemisphereLight(0xe4eeff, 0x323a48, 1.25);
hemiLight.position.set(0, 4, 0);
scene.add(hemiLight);

const keyLight = new THREE.DirectionalLight(0xfff6eb, 2.0);
keyLight.position.set(2.4, 3.6, 2.8);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(1024, 1024);
keyLight.shadow.camera.near = 0.5;
keyLight.shadow.camera.far = 12;
keyLight.shadow.camera.left = -1.6;
keyLight.shadow.camera.right = 1.6;
keyLight.shadow.camera.top = 2.4;
keyLight.shadow.camera.bottom = -0.4;
keyLight.shadow.bias = -0.0005;
scene.add(keyLight);

const fillLight = new THREE.DirectionalLight(0xc2d8ff, 0.85);
fillLight.position.set(-2.2, 1.8, 1.8);
scene.add(fillLight);

const rimLight = new THREE.DirectionalLight(0x9ac0ff, 1.15);
rimLight.position.set(-1.6, 2.4, -2.6);
scene.add(rimLight);

// Subtle studio floor grid & soft shadow receiver
const gridHelper = new THREE.GridHelper(6, 24, 0x354054, 0x202734);
gridHelper.position.y = 0;
scene.add(gridHelper);

const shadowFloor = new THREE.Mesh(
  new THREE.CircleGeometry(3.2, 64),
  new THREE.ShadowMaterial({ opacity: 0.34 })
);
shadowFloor.rotation.x = -Math.PI / 2;
shadowFloor.position.y = 0.001;
shadowFloor.receiveShadow = true;
scene.add(shadowFloor);

const gltfLoader = new GLTFLoader();

// Smooth camera animation state
let camAnim = null;

function setCameraPreset(presetName, instant = false) {
  const preset = CAMERA_PRESETS[presetName] || CAMERA_PRESETS['three-quarter'];
  els.camBtns.forEach((btn) => btn.classList.toggle('active', btn.dataset.cam === presetName));
  if (instant) {
    camera.position.copy(preset.pos);
    controls.target.copy(preset.target);
    controls.update();
    camAnim = null;
    return;
  }
  camAnim = {
    startPos: camera.position.clone(),
    endPos: preset.pos.clone(),
    startTarget: controls.target.clone(),
    endTarget: preset.target.clone(),
    startTime: performance.now(),
    duration: 380,
  };
}

function resizeRenderer() {
  const rect = els.canvasContainer.getBoundingClientRect();
  const width = Math.max(1, rect.width);
  const height = Math.max(1, rect.height);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setSize(width, height, false);
}

const resizeObserver = new ResizeObserver(resizeRenderer);
resizeObserver.observe(els.canvasContainer);
resizeRenderer();

function animate(now) {
  requestAnimationFrame(animate);
  if (camAnim) {
    const t = Math.min(1, (now - camAnim.startTime) / camAnim.duration);
    const ease = 1 - Math.pow(1 - t, 3);
    camera.position.lerpVectors(camAnim.startPos, camAnim.endPos, ease);
    controls.target.lerpVectors(camAnim.startTarget, camAnim.endTarget, ease);
    if (t >= 1) camAnim = null;
  }
  controls.update();
  renderer.render(scene, camera);
}
requestAnimationFrame(animate);

// --- Resource Disposal ---
function disposeObjectTree(root) {
  if (!root) return;
  root.traverse((obj) => {
    if (obj.geometry && typeof obj.geometry.dispose === 'function') {
      obj.geometry.dispose();
    }
    if (obj.material) {
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      mats.forEach((mat) => {
        if (!mat) return;
        ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'emissiveMap', 'aoMap'].forEach((k) => {
          if (mat[k] && typeof mat[k].dispose === 'function') {
            mat[k].dispose();
          }
        });
        if (typeof mat.dispose === 'function') {
          mat.dispose();
        }
      });
    }
  });
}

// --- Badge & UI Helpers ---
function updateEngineBadge(backendName) {
  const isC = backendName === 'core-c' || String(backendName).toLowerCase().includes('core-c');
  els.badgeEngine.className = `badge ${isC ? 'badge-c' : 'badge-py'}`;
  els.badgeEngineText.textContent = `engine: ${backendName}`;
  els.statEngine.textContent = backendName;
}

function updateSegBadge(segMethod) {
  const isRembg = String(segMethod).toLowerCase().includes('rembg');
  els.badgeSeg.className = `badge ${isRembg ? 'badge-rembg' : 'badge-algo'}`;
  els.badgeSegText.textContent = `seg: ${segMethod}`;
  els.statSeg.textContent = segMethod;
}

function setStatus(message, kind = '') {
  els.statusMessage.textContent = message;
  els.statusMessage.className = `status-message ${kind}`.trim();
}

function setBusy(busy, label = 'Building pixel mesh…') {
  state.busy = busy;
  els.btnGenerate.disabled = busy;
  els.btnGenerate.classList.toggle('loading', busy);
  els.btnGenerateLabel.textContent = busy ? 'Generating…' : 'Generate 3D Try-On';
  els.btnSample.disabled = busy;
  els.loadingText.textContent = label;
  els.loadingOverlay.classList.toggle('hidden', !busy);
  els.loadingOverlay.setAttribute('aria-hidden', busy ? 'false' : 'true');
}

function applySceneVisibilityAndWireframe() {
  if (state.garmentNode) {
    state.garmentNode.visible = state.garmentVisible;
  }
  if (state.mannequinNode) {
    state.mannequinNode.visible = state.mannequinVisible;
  }
  if (state.currentRoot) {
    state.currentRoot.traverse((obj) => {
      if (!obj.isMesh || !obj.material) return;
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      mats.forEach((m) => {
        if ('wireframe' in m) {
          m.wireframe = state.wireframe;
          m.needsUpdate = true;
        }
      });
    });
  }
  els.toggleGarment.classList.toggle('active', state.garmentVisible);
  els.toggleGarment.setAttribute('aria-pressed', String(state.garmentVisible));
  els.toggleMannequin.classList.toggle('active', state.mannequinVisible);
  els.toggleMannequin.setAttribute('aria-pressed', String(state.mannequinVisible));
  els.toggleWireframe.classList.toggle('active', state.wireframe);
  els.toggleWireframe.setAttribute('aria-pressed', String(state.wireframe));
}

function updateDownloadLinks(data) {
  els.dlScene.href = data.scene_glb_url;
  els.dlScene.download = `${data.category}-tryon.glb`;
  els.dlScene.classList.remove('disabled');
  els.dlScene.setAttribute('aria-disabled', 'false');

  els.dlGarment.href = data.garment_glb_url;
  els.dlGarment.download = `${data.category}-garment.glb`;
  els.dlGarment.classList.remove('disabled');
  els.dlGarment.setAttribute('aria-disabled', 'false');
}

function loadSampleThumbnails(category) {
  const stamp = Date.now();
  if (state.frontObjectUrl) {
    URL.revokeObjectURL(state.frontObjectUrl);
    state.frontObjectUrl = null;
  }
  if (state.backObjectUrl) {
    URL.revokeObjectURL(state.backObjectUrl);
    state.backObjectUrl = null;
  }
  state.frontFile = null;
  state.backFile = null;
  state.useSample = true;

  if (state.mode === 'static') {
    els.thumbFront.src = `./samples/${encodeURIComponent(category)}_front.png`;
    els.thumbBack.src = `./samples/${encodeURIComponent(category)}_back.png`;
  } else {
    els.thumbFront.src = `/api/samples/${encodeURIComponent(category)}/front?t=${stamp}`;
    els.thumbBack.src = `/api/samples/${encodeURIComponent(category)}/back?t=${stamp}`;
  }
  els.thumbFront.classList.add('loaded');
  els.nameFront.textContent = `${category}-front.png`;
  els.thumbBack.classList.add('loaded');
  els.nameBack.textContent = `${category}-back.png`;
}

function attachUserFile(side, file) {
  if (!file || !file.type.startsWith('image/')) {
    setStatus('Please choose a valid image file (PNG, JPG, or WEBP).', 'error');
    return;
  }
  const url = URL.createObjectURL(file);
  if (side === 'front') {
    if (state.frontObjectUrl) URL.revokeObjectURL(state.frontObjectUrl);
    state.frontObjectUrl = url;
    state.frontFile = file;
    els.thumbFront.src = url;
    els.thumbFront.classList.add('loaded');
    els.nameFront.textContent = file.name;
  } else {
    if (state.backObjectUrl) URL.revokeObjectURL(state.backObjectUrl);
    state.backObjectUrl = url;
    state.backFile = file;
    els.thumbBack.src = url;
    els.thumbBack.classList.add('loaded');
    els.nameBack.textContent = file.name;
  }
  state.useSample = false;
  setStatus(`Loaded ${file.name}. Click "Generate 3D Try-On" when both sides are ready.`);
}

// --- GLB Loading ---
function loadGlbScene(url) {
  return new Promise((resolve, reject) => {
    gltfLoader.load(
      url,
      (gltf) => {
        if (state.currentRoot) {
          scene.remove(state.currentRoot);
          disposeObjectTree(state.currentRoot);
          state.currentRoot = null;
          state.garmentNode = null;
          state.mannequinNode = null;
        }

        const root = gltf.scene;
        let triangles = 0;
        let vertices = 0;

        root.traverse((obj) => {
          if (obj.name === 'Garment') state.garmentNode = obj;
          if (obj.name === 'Mannequin') state.mannequinNode = obj;
          if (obj.isMesh) {
            obj.castShadow = true;
            obj.receiveShadow = true;
            const geo = obj.geometry;
            if (geo?.attributes?.position) {
              vertices += geo.attributes.position.count;
            }
            if (geo?.index) {
              triangles += geo.index.count / 3;
            } else if (geo?.attributes?.position) {
              triangles += geo.attributes.position.count / 3;
            }
          }
        });

        // Fallback lookup by getObjectByName in case hierarchy differs
        if (!state.garmentNode) state.garmentNode = root.getObjectByName('Garment') || null;
        if (!state.mannequinNode) state.mannequinNode = root.getObjectByName('Mannequin') || null;

        scene.add(root);
        state.currentRoot = root;
        applySceneVisibilityAndWireframe();

        resolve({ triangles: Math.round(triangles), vertices });
      },
      undefined,
      (err) => reject(err)
    );
  });
}

// --- API Calls & Static Fallback Detection ---
function revokeClientGlbUrls() {
  if (state.clientSceneUrl) {
    URL.revokeObjectURL(state.clientSceneUrl);
    state.clientSceneUrl = null;
  }
  if (state.clientGarmentUrl) {
    URL.revokeObjectURL(state.clientGarmentUrl);
    state.clientGarmentUrl = null;
  }
}

async function fetchHealth() {
  // Fast probe: if running behind FastAPI, stay in server mode (core-c / py_core_adapter).
  // On static hosts like GitHub Pages, switch cleanly to in-browser JS engine.
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 1500);
    const res = await fetch('/api/health', { signal: controller.signal });
    clearTimeout(timer);
    const contentType = res.headers.get('content-type') || '';
    if (!res.ok || !contentType.includes('application/json')) {
      throw new Error(`HTTP ${res.status}`);
    }
    const data = await res.json();
    state.mode = 'server';
    updateEngineBadge(data.engine_backend || 'unknown');
    updateSegBadge(data.segmentation_default || 'algorithmic');
  } catch {
    state.mode = 'static';
    updateEngineBadge('js-client');
    updateSegBadge('algorithmic');
    if (els.chkMlRembg) {
      els.chkMlRembg.checked = false;
      els.chkMlRembg.disabled = true;
      els.chkMlRembg.parentElement?.setAttribute(
        'title',
        'Optional ML rembg requires the local Python server; static GitHub Pages mode runs deterministic algorithmic masking in-browser.'
      );
    }
  }
}

async function generateTryOn({ forceSample = false } = {}) {
  if (state.busy) return;
  const usingSample = forceSample || state.useSample;

  if (!usingSample && (!state.frontFile || !state.backFile)) {
    setStatus('Upload both Front and Back images, or click "Use Sample Garments".', 'error');
    return;
  }

  setBusy(true, usingSample ? `Generating sample ${state.category}…` : 'Segmenting & meshing garment…');
  setStatus('');

  try {
    let data;
    if (state.mode === 'static') {
      const frontSource = usingSample
        ? `./samples/${encodeURIComponent(state.category)}_front.png`
        : state.frontFile;
      const backSource = usingSample
        ? `./samples/${encodeURIComponent(state.category)}_back.png`
        : state.backFile;
      revokeClientGlbUrls();
      data = await runClientPipeline({
        frontSource,
        backSource,
        category: state.category,
        resolution: state.resolution,
        quantizeColors: state.quantizeColors,
        voxelDepth: state.voxelDepth,
      });
      state.clientSceneUrl = data.scene_glb_url;
      state.clientGarmentUrl = data.garment_glb_url;
    } else {
      const form = new FormData();
      form.append('category', state.category);
      form.append('resolution', String(state.resolution));
      form.append('quantize_colors', String(state.quantizeColors));
      form.append('voxel_depth', String(state.voxelDepth));
      form.append('use_sample', String(usingSample));
      form.append('use_ml_rembg', String(state.useMlRembg));

      if (!usingSample) {
        form.append('front', state.frontFile, state.frontFile.name || 'front.png');
        form.append('back', state.backFile, state.backFile.name || 'back.png');
      }

      const res = await fetch('/api/generate', { method: 'POST', body: form });
      if (!res.ok) {
        let detail = `HTTP ${res.status}`;
        try {
          const errBody = await res.json();
          if (errBody?.detail) detail = errBody.detail;
        } catch {
          // Ignore JSON parse errors
        }
        throw new Error(detail);
      }
      data = await res.json();
    }
    updateEngineBadge(data.engine_backend || 'unknown');
    updateSegBadge(data.segmentation_method || 'algorithmic');
    updateDownloadLinks(data);

    // Update pixel grid inspector previews
    if (data.front_grid_preview) {
      els.previewGridFront.src = data.front_grid_preview;
    }
    if (data.back_grid_preview) {
      els.previewGridBack.src = data.back_grid_preview;
    }
    els.inspectorDims.textContent = `${data.resolution} × ${data.resolution}`;
    if (els.inspectorLabelFront) els.inspectorLabelFront.textContent = `Front ${data.resolution}×${data.resolution}`;
    if (els.inspectorLabelBack) els.inspectorLabelBack.textContent = `Back ${data.resolution}×${data.resolution}`;

    const loadedStats = await loadGlbScene(data.scene_glb_url);
    const gTris = data.stats?.triangle_count;
    const mTris = data.stats?.mannequin_triangles ?? 0;
    const gVerts = data.stats?.vertex_count;
    const mVerts = data.stats?.mannequin_vertices ?? 0;
    const tris = gTris != null ? gTris + mTris : loadedStats.triangles;
    const verts = gVerts != null ? gVerts + mVerts : loadedStats.vertices;

    els.statTris.textContent = Number(tris).toLocaleString();
    els.statVerts.textContent = Number(verts).toLocaleString();
    els.statGrid.textContent = `${data.resolution}×${data.resolution}`;

    const totalMs = data.stats?.timings_ms?.total;
    const ms = totalMs != null ? ` in ${Math.round(totalMs)} ms` : '';
    setStatus(`Ready — ${data.category} generated${ms}.`, 'ok');
  } catch (err) {
    setStatus(`Generation failed: ${err.message}`, 'error');
  } finally {
    setBusy(false);
  }
}

// --- Event Wiring ---
els.categoryBtns.forEach((btn) => {
  btn.addEventListener('click', () => {
    const nextCat = btn.dataset.category;
    state.category = nextCat;
    els.categoryBtns.forEach((b) => b.classList.toggle('active', b === btn));
    if (state.useSample) {
      loadSampleThumbnails(nextCat);
    }
  });
});

els.quantBtns.forEach((btn) => {
  btn.addEventListener('click', () => {
    const colors = Number(btn.dataset.colors);
    state.quantizeColors = colors;
    els.quantBtns.forEach((b) => b.classList.toggle('active', b === btn));
    els.valQuantize.textContent = colors === 0 ? 'Off' : `${colors} colors`;
  });
});

els.sliderResolution.addEventListener('input', () => {
  state.resolution = Number(els.sliderResolution.value);
  els.valResolution.textContent = `${state.resolution} × ${state.resolution}`;
});

els.sliderDepth.addEventListener('input', () => {
  state.voxelDepth = Number(els.sliderDepth.value);
  els.valDepth.textContent = `${state.voxelDepth.toFixed(3)} m`;
});

els.chkMlRembg.addEventListener('change', () => {
  state.useMlRembg = els.chkMlRembg.checked;
});

els.fileFront.addEventListener('change', (e) => attachUserFile('front', e.target.files?.[0]));
els.fileBack.addEventListener('change', (e) => attachUserFile('back', e.target.files?.[0]));

[
  { el: els.dropFront, side: 'front' },
  { el: els.dropBack, side: 'back' },
].forEach(({ el, side }) => {
  el.addEventListener('dragover', (e) => {
    e.preventDefault();
    el.classList.add('dragover');
  });
  el.addEventListener('dragleave', () => el.classList.remove('dragover'));
  el.addEventListener('drop', (e) => {
    e.preventDefault();
    el.classList.remove('dragover');
    const file = e.dataTransfer?.files?.[0];
    if (file) attachUserFile(side, file);
  });
});

els.btnSample.addEventListener('click', () => {
  loadSampleThumbnails(state.category);
  generateTryOn({ forceSample: true });
});

els.btnGenerate.addEventListener('click', () => generateTryOn({ forceSample: false }));

els.toggleGarment.addEventListener('click', () => {
  state.garmentVisible = !state.garmentVisible;
  applySceneVisibilityAndWireframe();
});

els.toggleMannequin.addEventListener('click', () => {
  state.mannequinVisible = !state.mannequinVisible;
  applySceneVisibilityAndWireframe();
});

els.toggleWireframe.addEventListener('click', () => {
  state.wireframe = !state.wireframe;
  applySceneVisibilityAndWireframe();
});

els.camBtns.forEach((btn) => {
  btn.addEventListener('click', () => setCameraPreset(btn.dataset.cam));
});

// --- Boot ---
(async function init() {
  await fetchHealth();
  loadSampleThumbnails(state.category);
  await generateTryOn({ forceSample: true });
})();
