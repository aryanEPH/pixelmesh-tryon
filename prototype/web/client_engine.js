// Pure-JavaScript client-side engine mirroring core-c/src/garment_core.c,
// prototype/garment_engine/{segmentation,quantize,glb_writer}.py so the viewer
// runs 100% statically on GitHub Pages with zero backend required.

export const ALPHA_THRESHOLD = 128;

// Exact anchor boxes matching core-c/src/garment_core.c (glTF +Y up, +Z front, meters).
export const ANCHOR_BOXES = {
  't-shirt': {
    min_x: -0.46,
    max_x: 0.46,
    min_y: 1.00,
    max_y: 1.44,
    min_z: -0.105,
    max_z: 0.105,
    shell_offset: 0.024,
  },
  hoodie: {
    min_x: -0.46,
    max_x: 0.46,
    min_y: 1.00,
    max_y: 1.78,
    min_z: -0.135,
    max_z: 0.135,
    shell_offset: 0.024,
  },
  pants: {
    min_x: -0.17,
    max_x: 0.17,
    min_y: 0.06,
    max_y: 1.02,
    min_z: -0.105,
    max_z: 0.105,
    shell_offset: 0.020,
  },
};

// Exact 13-box low-poly mannequin matching core-c/src/garment_core.c.
const MANNEQUIN_BOXES = [
  [-0.10, 0.10, 1.50, 1.75, -0.095, 0.095, 214, 218, 224],     // Head
  [-0.045, 0.045, 1.43, 1.50, -0.045, 0.045, 190, 196, 204],  // Neck
  [-0.17, 0.17, 1.01, 1.43, -0.095, 0.095, 198, 204, 212],    // Torso
  [-0.162, 0.162, 0.99, 1.015, -0.092, 0.092, 164, 172, 182], // Waistband cue
  [-0.155, 0.155, 0.83, 0.99, -0.090, 0.090, 186, 192, 202],  // Pelvis
  [-0.45, -0.17, 1.26, 1.38, -0.052, 0.052, 198, 204, 212],   // Left arm
  [-0.53, -0.45, 1.27, 1.37, -0.038, 0.038, 214, 218, 224],   // Left hand
  [0.17, 0.45, 1.26, 1.38, -0.052, 0.052, 198, 204, 212],     // Right arm
  [0.45, 0.53, 1.27, 1.37, -0.038, 0.038, 214, 218, 224],     // Right hand
  [-0.145, -0.025, 0.07, 0.83, -0.070, 0.070, 186, 192, 202], // Left leg
  [0.025, 0.145, 0.07, 0.83, -0.070, 0.070, 186, 192, 202],   // Right leg
  [-0.15, -0.02, 0.00, 0.07, -0.075, 0.125, 148, 156, 166],   // Left foot
  [0.02, 0.15, 0.00, 0.07, -0.075, 0.125, 148, 156, 166],     // Right foot
];

function clampf(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function medianOfSorted(arr) {
  const n = arr.length;
  if (n === 0) return 0;
  const mid = n >> 1;
  return n % 2 === 1 ? arr[mid] : 0.5 * (arr[mid - 1] + arr[mid]);
}

function loadImageElement(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`Failed loading image: ${src}`));
    img.src = src;
  });
}

async function sourceToRgba(source) {
  let img;
  let revoke = null;
  if (source instanceof File || source instanceof Blob) {
    revoke = URL.createObjectURL(source);
    img = await loadImageElement(revoke);
  } else if (typeof source === 'string') {
    img = await loadImageElement(source);
  } else {
    img = source;
  }
  try {
    const maxDim = 512;
    const natW = img.naturalWidth || img.width;
    const natH = img.naturalHeight || img.height;
    const scale = Math.min(1, maxDim / Math.max(natW, natH, 1));
    const w = Math.max(1, Math.round(natW * scale));
    const h = Math.max(1, Math.round(natH * scale));
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, w, h);
    const id = ctx.getImageData(0, 0, w, h);
    return { rgba: new Uint8ClampedArray(id.data), width: w, height: h };
  } finally {
    if (revoke) URL.revokeObjectURL(revoke);
  }
}

// Deterministic border-median + MAD flood-fill segmentation + largest component + hole fill.
export function removeBackgroundJS(srcRgba, width, height) {
  const rgba = new Uint8ClampedArray(srcRgba);
  const total = width * height;

  // Respect images that already carry meaningful alpha transparency.
  let transparentCount = 0;
  for (let i = 0; i < total; i++) {
    if (rgba[i * 4 + 3] < 245) transparentCount++;
  }
  let fgMask = new Uint8Array(total);
  if (transparentCount > total * 0.02) {
    for (let i = 0; i < total; i++) {
      fgMask[i] = rgba[i * 4 + 3] >= ALPHA_THRESHOLD ? 1 : 0;
    }
  } else {
    // Sample perimeter border strip for studio background RGB model.
    const strip = Math.max(2, Math.min(12, Math.floor(Math.min(width, height) * 0.04)));
    const rs = [];
    const gs = [];
    const bs = [];
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < width; x++) {
        if (y < strip || y >= height - strip || x < strip || x >= width - strip) {
          const p = (y * width + x) * 4;
          rs.push(rgba[p]);
          gs.push(rgba[p + 1]);
          bs.push(rgba[p + 2]);
        }
      }
    }
    rs.sort((a, b) => a - b);
    gs.sort((a, b) => a - b);
    bs.sort((a, b) => a - b);
    const medR = medianOfSorted(rs);
    const medG = medianOfSorted(gs);
    const medB = medianOfSorted(bs);

    const dists = [];
    for (let i = 0; i < rs.length; i++) {
      const dr = rs[i] - medR;
      const dg = gs[i] - medG;
      const db = bs[i] - medB;
      dists.push(Math.sqrt(dr * dr + dg * dg + db * db));
    }
    dists.sort((a, b) => a - b);
    const mad = medianOfSorted(dists);
    const thresh = clampf(Math.max(28, 22 + mad * 4.5), 24, 92);
    const threshSq = thresh * thresh;

    // 4-connected BFS flood-fill from image edges marking background.
    const bg = new Uint8Array(total);
    const queue = new Int32Array(total);
    let head = 0;
    let tail = 0;

    const trySeed = (idx) => {
      if (bg[idx]) return;
      const p = idx * 4;
      const dr = rgba[p] - medR;
      const dg = rgba[p + 1] - medG;
      const db = rgba[p + 2] - medB;
      if (dr * dr + dg * dg + db * db <= threshSq) {
        bg[idx] = 1;
        queue[tail++] = idx;
      }
    };

    for (let x = 0; x < width; x++) {
      trySeed(x);
      trySeed((height - 1) * width + x);
    }
    for (let y = 1; y < height - 1; y++) {
      trySeed(y * width);
      trySeed(y * width + (width - 1));
    }

    while (head < tail) {
      const idx = queue[head++];
      const x = idx % width;
      const y = (idx - x) / width;
      if (x > 0) trySeed(idx - 1);
      if (x + 1 < width) trySeed(idx + 1);
      if (y > 0) trySeed(idx - width);
      if (y + 1 < height) trySeed(idx + width);
    }

    for (let i = 0; i < total; i++) {
      fgMask[i] = bg[i] ? 0 : 1;
    }
  }

  // Keep largest foreground component + nearby detail components (>= 1.5% of max).
  const labels = new Int32Array(total);
  const compSizes = [0];
  const stack = new Int32Array(total);
  let nextLabel = 1;
  let maxSize = 0;

  for (let i = 0; i < total; i++) {
    if (!fgMask[i] || labels[i]) continue;
    let sp = 0;
    let size = 0;
    labels[i] = nextLabel;
    stack[sp++] = i;
    while (sp > 0) {
      const cur = stack[--sp];
      size++;
      const cx = cur % width;
      const cy = (cur - cx) / width;
      if (cx > 0 && fgMask[cur - 1] && !labels[cur - 1]) { labels[cur - 1] = nextLabel; stack[sp++] = cur - 1; }
      if (cx + 1 < width && fgMask[cur + 1] && !labels[cur + 1]) { labels[cur + 1] = nextLabel; stack[sp++] = cur + 1; }
      if (cy > 0 && fgMask[cur - width] && !labels[cur - width]) { labels[cur - width] = nextLabel; stack[sp++] = cur - width; }
      if (cy + 1 < height && fgMask[cur + width] && !labels[cur + width]) { labels[cur + width] = nextLabel; stack[sp++] = cur + width; }
    }
    compSizes.push(size);
    if (size > maxSize) maxSize = size;
    nextLabel++;
  }

  if (maxSize > 0) {
    const keepMin = maxSize * 0.015;
    for (let i = 0; i < total; i++) {
      const lbl = labels[i];
      fgMask[i] = lbl > 0 && compSizes[lbl] >= keepMin ? 1 : 0;
    }
  }

  // Fill interior holes (any background pocket not touching image border).
  const extBg = new Uint8Array(total);
  const q2 = new Int32Array(total);
  let h2 = 0;
  let t2 = 0;
  const seedExt = (idx) => {
    if (fgMask[idx] || extBg[idx]) return;
    extBg[idx] = 1;
    q2[t2++] = idx;
  };
  for (let x = 0; x < width; x++) {
    seedExt(x);
    seedExt((height - 1) * width + x);
  }
  for (let y = 1; y < height - 1; y++) {
    seedExt(y * width);
    seedExt(y * width + (width - 1));
  }
  while (h2 < t2) {
    const cur = q2[h2++];
    const cx = cur % width;
    const cy = (cur - cx) / width;
    if (cx > 0) seedExt(cur - 1);
    if (cx + 1 < width) seedExt(cur + 1);
    if (cy > 0) seedExt(cur - width);
    if (cy + 1 < height) seedExt(cur + width);
  }

  let fgCount = 0;
  for (let i = 0; i < total; i++) {
    const isFg = extBg[i] ? 0 : 1;
    const p = i * 4;
    if (isFg) {
      rgba[p + 3] = 255;
      fgCount++;
    } else {
      rgba[p] = 0;
      rgba[p + 1] = 0;
      rgba[p + 2] = 0;
      rgba[p + 3] = 0;
    }
  }
  return { rgba, width, height, fgRatio: fgCount / Math.max(total, 1) };
}

function quantizeOpaqueGrid(grid, res, numColors, alphaThreshold) {
  const k = Math.max(2, Math.min(64, Math.floor(numColors)));
  const pixels = [];
  for (let i = 0; i < res * res; i++) {
    const p = i * 4;
    if (grid[p + 3] >= alphaThreshold) {
      pixels.push([grid[p], grid[p + 1], grid[p + 2], i]);
    }
  }
  if (pixels.length <= k) return grid;

  // Deterministic median-cut quantization on opaque cells.
  let buckets = [pixels];
  while (buckets.length < k) {
    let bestIdx = -1;
    let bestRange = -1;
    let bestChan = 0;
    for (let bi = 0; bi < buckets.length; bi++) {
      const b = buckets[bi];
      if (b.length < 2) continue;
      for (let ch = 0; ch < 3; ch++) {
        let lo = 255;
        let hi = 0;
        for (let i = 0; i < b.length; i++) {
          const v = b[i][ch];
          if (v < lo) lo = v;
          if (v > hi) hi = v;
        }
        const range = hi - lo;
        if (range > bestRange) {
          bestRange = range;
          bestIdx = bi;
          bestChan = ch;
        }
      }
    }
    if (bestIdx < 0 || bestRange <= 0) break;
    const target = buckets[bestIdx];
    target.sort((a, b) => a[bestChan] - b[bestChan]);
    const mid = target.length >> 1;
    buckets.splice(bestIdx, 1, target.slice(0, mid), target.slice(mid));
  }

  const out = new Uint8Array(grid);
  for (const b of buckets) {
    let sr = 0;
    let sg = 0;
    let sb = 0;
    for (const px of b) {
      sr += px[0];
      sg += px[1];
      sb += px[2];
    }
    const r = Math.round(sr / b.length);
    const g = Math.round(sg / b.length);
    const bl = Math.round(sb / b.length);
    for (const px of b) {
      const p = px[3] * 4;
      out[p] = r;
      out[p + 1] = g;
      out[p + 2] = bl;
    }
  }
  return out;
}

export function preprocessToGridJS(
  rgba,
  width,
  height,
  resolution = 32,
  quantizeColors = 0,
  targetAspect = null,
  padFraction = null,
  alphaThreshold = ALPHA_THRESHOLD
) {
  const res = Math.max(8, Math.min(64, Math.floor(resolution)));
  let minX = width;
  let minY = height;
  let maxX = -1;
  let maxY = -1;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (rgba[(y * width + x) * 4 + 3] >= alphaThreshold) {
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }
  if (maxX < minX || maxY < minY) {
    return new Uint8Array(res * res * 4);
  }

  const cw = maxX - minX + 1;
  const ch = maxY - minY + 1;
  let canvasW;
  let canvasH;
  if (targetAspect !== null && targetAspect > 0) {
    const pf = padFraction === null ? 0.02 : Math.max(0, padFraction);
    const cwPad = cw * (1 + 2 * pf);
    const chPad = ch * (1 + 2 * pf);
    if (cwPad / Math.max(chPad, 1) > targetAspect) {
      canvasW = Math.max(cw, Math.ceil(cwPad));
      canvasH = Math.max(ch, Math.ceil(cwPad / targetAspect));
    } else {
      canvasH = Math.max(ch, Math.ceil(chPad));
      canvasW = Math.max(cw, Math.ceil(chPad * targetAspect));
    }
  } else {
    const pf = padFraction === null ? 0.06 : Math.max(0, padFraction);
    const side = Math.max(cw, ch);
    const pad = Math.max(1, Math.round(side * pf));
    canvasW = side + 2 * pad;
    canvasH = side + 2 * pad;
  }

  const ox = Math.floor((canvasW - cw) / 2);
  const oy = Math.floor((canvasH - ch) / 2);

  // Premultiplied area box downsampling directly into target res x res grid.
  const grid = new Uint8Array(res * res * 4);
  const cellW = canvasW / res;
  const cellH = canvasH / res;

  for (let gr = 0; gr < res; gr++) {
    const cy0 = gr * cellH;
    const cy1 = (gr + 1) * cellH;
    const sy0 = Math.max(0, Math.floor(cy0));
    const sy1 = Math.min(canvasH - 1, Math.ceil(cy1) - 1);

    for (let gc = 0; gc < res; gc++) {
      const cx0 = gc * cellW;
      const cx1 = (gc + 1) * cellW;
      const sx0 = Math.max(0, Math.floor(cx0));
      const sx1 = Math.min(canvasW - 1, Math.ceil(cx1) - 1);

      let sumA = 0;
      let sumR = 0;
      let sumG = 0;
      let sumB = 0;
      let sumW = 0;

      for (let sy = sy0; sy <= sy1; sy++) {
        const wy = Math.min(cy1, sy + 1) - Math.max(cy0, sy);
        if (wy <= 0) continue;
        const srcY = sy - oy + minY;
        const inY = sy >= oy && sy < oy + ch;

        for (let sx = sx0; sx <= sx1; sx++) {
          const wx = Math.min(cx1, sx + 1) - Math.max(cx0, sx);
          if (wx <= 0) continue;
          const wt = wx * wy;
          sumW += wt;
          if (inY && sx >= ox && sx < ox + cw) {
            const srcX = sx - ox + minX;
            const p = (srcY * width + srcX) * 4;
            const a = rgba[p + 3] / 255;
            sumA += wt * a;
            sumR += wt * rgba[p] * a;
            sumG += wt * rgba[p + 1] * a;
            sumB += wt * rgba[p + 2] * a;
          }
        }
      }

      const outIdx = (gr * res + gc) * 4;
      const avgA = sumW > 0 ? (sumA / sumW) * 255 : 0;
      if (avgA >= alphaThreshold && sumA > 1e-6) {
        grid[outIdx] = Math.min(255, Math.max(0, Math.round(sumR / sumA)));
        grid[outIdx + 1] = Math.min(255, Math.max(0, Math.round(sumG / sumA)));
        grid[outIdx + 2] = Math.min(255, Math.max(0, Math.round(sumB / sumA)));
        grid[outIdx + 3] = 255;
      }
    }
  }

  return quantizeColors > 0 ? quantizeOpaqueGrid(grid, res, quantizeColors, alphaThreshold) : grid;
}

function createMeshBuilder() {
  const positions = [];
  const normals = [];
  const colors = [];
  const indices = [];

  const pushQuad = (v0, v1, v2, v3, n, rgb) => {
    const base = positions.length / 3;
    for (const v of [v0, v1, v2, v3]) {
      positions.push(v[0], v[1], v[2]);
      normals.push(n[0], n[1], n[2]);
      colors.push(rgb[0], rgb[1], rgb[2], 255);
    }
    indices.push(base, base + 1, base + 2, base, base + 2, base + 3);
  };

  return {
    pushQuad,
    build: () => ({
      positions: new Float32Array(positions),
      normals: new Float32Array(normals),
      colors: new Uint8Array(colors),
      indices: new Uint32Array(indices),
      vertexCount: positions.length / 3,
      indexCount: indices.length,
    }),
  };
}

function cellZOut(category, box, cx, cy, voxelDepth) {
  const depth = clampf(voxelDepth, 0.004, 0.080);
  const spanHalf = Math.max((box.max_x - box.min_x) * 0.5, 1e-6);
  const u = clampf(cx / spanHalf, -1.0, 1.0);
  const arch = 0.72 + 0.28 * Math.sqrt(Math.max(0.0, 1.0 - u * u));
  let halfDepth;
  if (category === 't-shirt') {
    halfDepth = Math.abs(cx) <= 0.19 ? 0.105 : 0.068;
  } else if (category === 'hoodie') {
    halfDepth = cy >= 1.44 ? 0.125 : Math.abs(cx) <= 0.19 ? 0.112 : 0.072;
  } else {
    halfDepth = cy >= 0.80 ? 0.105 : 0.088;
  }
  return halfDepth * arch + box.shell_offset + depth;
}

export function buildGarmentMeshJS(frontGrid, backGrid, res, category, voxelDepth = 0.022, alphaThreshold = ALPHA_THRESHOLD) {
  const box = ANCHOR_BOXES[category] || ANCHOR_BOXES['t-shirt'];
  const dx = (box.max_x - box.min_x) / res;
  const dy = (box.max_y - box.min_y) / res;
  const n = res * res;

  const active = new Uint8Array(n);
  const zVals = new Float32Array(n);
  const fc = new Uint8Array(n * 3);
  const bc = new Uint8Array(n * 3);

  for (let r = 0; r < res; r++) {
    const y1 = box.max_y - r * dy;
    const cy = y1 - 0.5 * dy;
    for (let wc = 0; wc < res; wc++) {
      const fIdx = (r * res + wc) * 4;
      const bIdx = (r * res + (res - 1 - wc)) * 4;
      const fSolid = frontGrid[fIdx + 3] >= alphaThreshold;
      const bSolid = backGrid[bIdx + 3] >= alphaThreshold;
      if (!fSolid && !bSolid) continue;

      const idx = r * res + wc;
      active[idx] = 1;
      const cx = box.min_x + (wc + 0.5) * dx;
      zVals[idx] = cellZOut(category, box, cx, cy, voxelDepth);

      const fSrc = fSolid ? fIdx : bIdx;
      const bSrc = bSolid ? bIdx : fIdx;
      fc[idx * 3] = fSolid ? frontGrid[fSrc] : backGrid[fSrc];
      fc[idx * 3 + 1] = fSolid ? frontGrid[fSrc + 1] : backGrid[fSrc + 1];
      fc[idx * 3 + 2] = fSolid ? frontGrid[fSrc + 2] : backGrid[fSrc + 2];
      bc[idx * 3] = bSolid ? backGrid[bSrc] : frontGrid[bSrc];
      bc[idx * 3 + 1] = bSolid ? backGrid[bSrc + 1] : frontGrid[bSrc + 1];
      bc[idx * 3 + 2] = bSolid ? backGrid[bSrc + 2] : frontGrid[bSrc + 2];
    }
  }

  const mb = createMeshBuilder();
  let activeCells = 0;

  for (let r = 0; r < res; r++) {
    const y1 = box.max_y - r * dy;
    const y0 = y1 - dy;
    for (let wc = 0; wc < res; wc++) {
      const idx = r * res + wc;
      if (!active[idx]) continue;
      activeCells++;

      const x0 = box.min_x + wc * dx;
      const x1 = x0 + dx;
      const z = zVals[idx];
      const fRgb = [fc[idx * 3], fc[idx * 3 + 1], fc[idx * 3 + 2]];
      const bRgb = [bc[idx * 3], bc[idx * 3 + 1], bc[idx * 3 + 2]];

      // +Z front face & -Z back face
      mb.pushQuad([x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z], [0, 0, 1], fRgb);
      mb.pushQuad([x1, y0, -z], [x0, y0, -z], [x0, y1, -z], [x1, y1, -z], [0, 0, -1], bRgb);

      // -X left ridge
      const nzL = wc > 0 && active[idx - 1] ? zVals[idx - 1] : 0;
      if (z > nzL + 1e-6) {
        mb.pushQuad([x0, y0, nzL], [x0, y0, z], [x0, y1, z], [x0, y1, nzL], [-1, 0, 0], fRgb);
        mb.pushQuad([x0, y0, -z], [x0, y0, -nzL], [x0, y1, -nzL], [x0, y1, -z], [-1, 0, 0], bRgb);
      }
      // +X right ridge
      const nzR = wc + 1 < res && active[idx + 1] ? zVals[idx + 1] : 0;
      if (z > nzR + 1e-6) {
        mb.pushQuad([x1, y0, z], [x1, y0, nzR], [x1, y1, nzR], [x1, y1, z], [1, 0, 0], fRgb);
        mb.pushQuad([x1, y0, -nzR], [x1, y0, -z], [x1, y1, -z], [x1, y1, -nzR], [1, 0, 0], bRgb);
      }
      // +Y top ridge
      const nzT = r > 0 && active[idx - res] ? zVals[idx - res] : 0;
      if (z > nzT + 1e-6) {
        mb.pushQuad([x0, y1, z], [x1, y1, z], [x1, y1, nzT], [x0, y1, nzT], [0, 1, 0], fRgb);
        mb.pushQuad([x0, y1, -nzT], [x1, y1, -nzT], [x1, y1, -z], [x0, y1, -z], [0, 1, 0], bRgb);
      }
      // -Y bottom ridge
      const nzB = r + 1 < res && active[idx + res] ? zVals[idx + res] : 0;
      if (z > nzB + 1e-6) {
        mb.pushQuad([x0, y0, nzB], [x1, y0, nzB], [x1, y0, z], [x0, y0, z], [0, -1, 0], fRgb);
        mb.pushQuad([x0, y0, -z], [x1, y0, -z], [x1, y0, -nzB], [x0, y0, -nzB], [0, -1, 0], bRgb);
      }
    }
  }

  const mesh = mb.build();
  mesh.activeCells = activeCells;
  return mesh;
}

export function buildMannequinMeshJS() {
  const mb = createMeshBuilder();
  for (const [x0, x1, y0, y1, z0, z1, r, g, b] of MANNEQUIN_BOXES) {
    const rgb = [r, g, b];
    mb.pushQuad([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1], [0, 0, 1], rgb);
    mb.pushQuad([x1, y0, z0], [x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [0, 0, -1], rgb);
    mb.pushQuad([x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0], [-1, 0, 0], rgb);
    mb.pushQuad([x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [1, 0, 0], rgb);
    mb.pushQuad([x0, y1, z1], [x1, y1, z1], [x1, y1, z0], [x0, y1, z0], [0, 1, 0], rgb);
    mb.pushQuad([x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1], [0, -1, 0], rgb);
  }
  return mb.build();
}

function srgbToLinear(u8) {
  const c = u8 / 255;
  return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
}

function padBytes(chunks, align, padByte) {
  let len = 0;
  for (const c of chunks) len += c.byteLength;
  const rem = len % align;
  if (rem !== 0) {
    const p = new Uint8Array(align - rem);
    if (padByte) p.fill(padByte);
    chunks.push(p);
  }
}

export function exportGlbJS(items) {
  // items: [{ name, mesh, roughness }]
  const binChunks = [];
  const bufferViews = [];
  const accessors = [];
  const materials = [];
  const meshes = [];
  const nodes = [];
  const sceneNodes = [];
  let binOffset = 0;

  const appendView = (typedArray, target) => {
    const bytes = new Uint8Array(typedArray.buffer, typedArray.byteOffset, typedArray.byteLength);
    const padLen = (4 - (binOffset % 4)) % 4;
    if (padLen) {
      binChunks.push(new Uint8Array(padLen));
      binOffset += padLen;
    }
    const bvIdx = bufferViews.length;
    bufferViews.push({ buffer: 0, byteOffset: binOffset, byteLength: bytes.byteLength, target });
    binChunks.push(bytes);
    binOffset += bytes.byteLength;
    return bvIdx;
  };

  for (const { name, mesh, roughness } of items) {
    const nodeIdx = nodes.length;
    sceneNodes.push(nodeIdx);
    if (!mesh || mesh.vertexCount === 0 || mesh.indexCount === 0) {
      nodes.push({ name });
      continue;
    }

    const posMin = [Infinity, Infinity, Infinity];
    const posMax = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < mesh.vertexCount; i++) {
      const px = mesh.positions[i * 3];
      const py = mesh.positions[i * 3 + 1];
      const pz = mesh.positions[i * 3 + 2];
      if (px < posMin[0]) posMin[0] = px;
      if (py < posMin[1]) posMin[1] = py;
      if (pz < posMin[2]) posMin[2] = pz;
      if (px > posMax[0]) posMax[0] = px;
      if (py > posMax[1]) posMax[1] = py;
      if (pz > posMax[2]) posMax[2] = pz;
    }

    const linColors = new Float32Array(mesh.vertexCount * 3);
    for (let i = 0; i < mesh.vertexCount; i++) {
      linColors[i * 3] = srgbToLinear(mesh.colors[i * 4]);
      linColors[i * 3 + 1] = srgbToLinear(mesh.colors[i * 4 + 1]);
      linColors[i * 3 + 2] = srgbToLinear(mesh.colors[i * 4 + 2]);
    }

    const posView = appendView(mesh.positions, 34962);
    const posAcc = accessors.length;
    accessors.push({ bufferView: posView, componentType: 5126, count: mesh.vertexCount, type: 'VEC3', min: posMin, max: posMax });

    const normView = appendView(mesh.normals, 34962);
    const normAcc = accessors.length;
    accessors.push({ bufferView: normView, componentType: 5126, count: mesh.vertexCount, type: 'VEC3' });

    const colView = appendView(linColors, 34962);
    const colAcc = accessors.length;
    accessors.push({ bufferView: colView, componentType: 5126, count: mesh.vertexCount, type: 'VEC3' });

    const idxView = appendView(mesh.indices, 34963);
    const idxAcc = accessors.length;
    accessors.push({ bufferView: idxView, componentType: 5125, count: mesh.indexCount, type: 'SCALAR' });

    const matIdx = materials.length;
    materials.push({
      name: `${name}Mat`,
      doubleSided: false,
      pbrMetallicRoughness: { baseColorFactor: [1, 1, 1, 1], metallicFactor: 0.0, roughnessFactor: roughness },
    });

    const meshIdx = meshes.length;
    meshes.push({
      name,
      primitives: [{ attributes: { POSITION: posAcc, NORMAL: normAcc, COLOR_0: colAcc }, indices: idxAcc, material: matIdx }],
    });
    nodes.push({ name, mesh: meshIdx });
  }

  padBytes(binChunks, 4, 0x00);
  let binLength = 0;
  for (const c of binChunks) binLength += c.byteLength;

  const gltf = {
    asset: { version: '2.0', generator: 'pixelmesh-tryon-js-client' },
    scene: 0,
    scenes: [{ name: 'PixelMeshScene', nodes: sceneNodes }],
    nodes,
    meshes,
    materials,
    accessors,
    bufferViews,
    buffers: [{ byteLength: binLength }],
  };

  const jsonBytes = new TextEncoder().encode(JSON.stringify(gltf));
  const jsonChunks = [jsonBytes];
  padBytes(jsonChunks, 4, 0x20);
  let jsonLength = 0;
  for (const c of jsonChunks) jsonLength += c.byteLength;

  const totalLength = 12 + 8 + jsonLength + 8 + binLength;
  const out = new Uint8Array(totalLength);
  const dv = new DataView(out.buffer);
  dv.setUint32(0, 0x46546c67, true); // glTF
  dv.setUint32(4, 2, true);
  dv.setUint32(8, totalLength, true);

  let off = 12;
  dv.setUint32(off, jsonLength, true);
  dv.setUint32(off + 4, 0x4e4f534a, true); // JSON
  off += 8;
  for (const c of jsonChunks) {
    out.set(c, off);
    off += c.byteLength;
  }

  dv.setUint32(off, binLength, true);
  dv.setUint32(off + 4, 0x004e4942, true); // BIN
  off += 8;
  for (const c of binChunks) {
    out.set(c, off);
    off += c.byteLength;
  }

  return out;
}

export function gridToPreviewDataUriJS(grid, res) {
  const scale = Math.max(4, Math.min(10, Math.floor(256 / res)));
  const canvas = document.createElement('canvas');
  canvas.width = res * scale;
  canvas.height = res * scale;
  const ctx = canvas.getContext('2d');
  for (let r = 0; r < res; r++) {
    for (let c = 0; c < res; c++) {
      ctx.fillStyle = (r + c) % 2 === 0 ? '#e8ebf0' : '#d6dbe2';
      ctx.fillRect(c * scale, r * scale, scale, scale);
      const p = (r * res + c) * 4;
      if (grid[p + 3] >= ALPHA_THRESHOLD) {
        ctx.fillStyle = `rgb(${grid[p]},${grid[p + 1]},${grid[p + 2]})`;
        ctx.fillRect(c * scale, r * scale, scale, scale);
      }
    }
  }
  return canvas.toDataURL('image/png');
}

export async function runClientPipeline({ frontSource, backSource, category, resolution, quantizeColors, voxelDepth }) {
  const t0 = performance.now();
  const cat = ANCHOR_BOXES[category] ? category : 't-shirt';
  const anchor = ANCHOR_BOXES[cat];
  const targetAspect = (anchor.max_x - anchor.min_x) / Math.max(anchor.max_y - anchor.min_y, 1e-6);

  const [fRaw, bRaw] = await Promise.all([sourceToRgba(frontSource), sourceToRgba(backSource)]);
  const fSeg = removeBackgroundJS(fRaw.rgba, fRaw.width, fRaw.height);
  const bSeg = removeBackgroundJS(bRaw.rgba, bRaw.width, bRaw.height);

  const fGrid = preprocessToGridJS(fSeg.rgba, fSeg.width, fSeg.height, resolution, quantizeColors, targetAspect);
  const bGrid = preprocessToGridJS(bSeg.rgba, bSeg.width, bSeg.height, resolution, quantizeColors, targetAspect);

  const garmentMesh = buildGarmentMeshJS(fGrid, bGrid, resolution, cat, voxelDepth, ALPHA_THRESHOLD);
  const mannequinMesh = buildMannequinMeshJS();

  const sceneGlbBytes = exportGlbJS([
    { name: 'Mannequin', mesh: mannequinMesh, roughness: 0.85 },
    { name: 'Garment', mesh: garmentMesh, roughness: 0.78 },
  ]);
  const garmentGlbBytes = exportGlbJS([{ name: 'Garment', mesh: garmentMesh, roughness: 0.78 }]);

  const sceneUrl = URL.createObjectURL(new Blob([sceneGlbBytes], { type: 'model/gltf-binary' }));
  const garmentUrl = URL.createObjectURL(new Blob([garmentGlbBytes], { type: 'model/gltf-binary' }));

  const totalMs = performance.now() - t0;

  return {
    category: cat,
    resolution,
    quantize_colors: quantizeColors,
    voxel_depth: voxelDepth,
    engine_backend: 'js-client',
    segmentation_method: 'algorithmic',
    scene_glb_url: sceneUrl,
    garment_glb_url: garmentUrl,
    front_grid_preview: gridToPreviewDataUriJS(fGrid, resolution),
    back_grid_preview: gridToPreviewDataUriJS(bGrid, resolution),
    stats: {
      active_cells: garmentMesh.activeCells,
      vertex_count: garmentMesh.vertexCount,
      triangle_count: garmentMesh.indexCount / 3,
      mannequin_vertices: mannequinMesh.vertexCount,
      mannequin_triangles: mannequinMesh.indexCount / 3,
      scene_glb_bytes: sceneGlbBytes.byteLength,
      garment_glb_bytes: garmentGlbBytes.byteLength,
      timings_ms: { total: Math.round(totalMs) },
    },
  };
}
