/**
 * NB3 Pixel Scene Craft V3 — Playable 2.5D Multi-Terrain Scene-Pack Engine with Live Drag & Drop (CC0)
 * ====================================================================================================
 * Features:
 *   - Supports 1-floor outdoor landscapes, 2-floor mezzanines/bridges, and 3-floor terraced terrains
 *   - Prop-free clean architectural/terrain base (`base_clean.png`) + independent transparent RGBA layers
 *   - Dynamic upper-floor overhangs (`overhangs[]` with V2 `mezzanine_f1` fallback; renders `ov.floor > playerFloor`)
 *   - LIVE MOUSE DRAG & DROP of any movable prop component (trees, bookshelves, tables, statues,
 *     crystals, consoles, barrels, stalls, tents, boats...) with pixel-alpha hit-testing & group dragging
 *   - LIVE dynamic depth sorting across any integer floor, dynamic ground shadow, and LIVE collision re-stamping!
 *   - Generalized multi-floor WASD + Click-to-Walk Dijkstra/A* pathfinding across `0 <-> 1 <-> 2` + ramps & bridges
 *   - Pixel-exact Translucent X-Ray Character Silhouette when occluded by fixed, upper-overhang, or dragged props
 *   - Reset Layout, Export Custom Layout JSON, Debug Overlay (`G`), Edit Drag Mode (`E`), Auto-Tour (`T`)
 */

export class PixelSceneEngine {
  constructor(canvas, opts = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d", { alpha: false });
    this.ctx.imageSmoothingEnabled = false;

    this.onHudUpdate = opts.onHudUpdate || null;
    this.onLayoutChange = opts.onLayoutChange || null;
    this.rt = null;
    this.baseUrl = "";
    this.images = {};
    this.alphaMasks = {}; // per-layer alpha Uint8Array for pixel-exact drag hit-testing!
    this.baseWalkGrids = {}; // prop-free architectural walkable masks keyed by fl.id
    this.walkGrids = {};     // live walkable masks (base + current dragged prop colliders) keyed by fl.id
    this.floorHeights = {};
    this.overhangs = [];     // normalized upper-floor overhang slabs sorted ascending by floor

    // Live movable component instances (mirroring rt.occluders)
    this.layers = [];

    // Offscreen native pixel compositing buffers
    this.bufCanvas = document.createElement("canvas");
    this.bufCtx = this.bufCanvas.getContext("2d");
    this.playerCanvas = document.createElement("canvas");
    this.playerCtx = this.playerCanvas.getContext("2d");
    this.occMaskCanvas = document.createElement("canvas");
    this.occMaskCtx = this.occMaskCanvas.getContext("2d");

    this.sprite = {
      img: null,
      cell: 64,
      footX: 32,
      footY: 58,
      cols: 8,
      rows: 4,
      mode: "topdown4",
      label: "Character",
    };

    this.player = {
      wx: 0, wy: 0, wz: 0,
      floor: 0,
      stairId: null,
      dirRow: 0,
      moving: false,
      animTime: 0,
      speed: 38.0,
      occluded: false,
      seated: null, // V6: active seat interactable object when sitting!
      seatBob: 0,
      stepDustTimer: 0,
      path: [],
    };

    // Camera & UI modes
    this.camera = { x: 0, y: 0, zoom: 2, fitMode: true, leadX: 0, leadY: 0 };
    this.showDebug = false;
    this.showDust = true;
    this.xrayEnabled = true;
    this.animPlaying = true; // V5 Living Scene looping animations (waterfalls, rivers, fire, foliage!)
    this.sceneTime = 0;
    this.sceneAnims = [];
    this.editMode = true; // Auto-switches to Play Mode on V6 scenes with interactables[]; toggle anytime with [E]!
    this.backdropMode = "auto"; // "auto" | "paper" | "dark" | "checker" (for V6 background-free cutaways!)
    this.tourActive = false;
    this.tourWaypoints = [];
    this.tourIndex = 0;
    this.tourPause = 0;
    this.dust = [];

    // V6 Pixel-Game Interaction State (Hotspots, Toggleable Lights, RPG Dialogue, Footstep/Brew FX, Click Ripple)
    this.interactables = [];
    this.nearInteractable = null;
    this.lightStates = {}; // { lightId: boolean }
    this.activeDialog = null; // { id, title, text, shown, timer }
    this.fxParticles = []; // { x, y, vx, vy, life, maxLife, color, size }
    this.walkRipple = null; // { sx, sy, age, maxAge }
    this.onInteractChange = opts.onInteractChange || null;

    // Drag & hover state
    this.hoverLayer = null;
    this.dragState = null; // { groupLayers: [...], primary, startWx, startWz, origPos: [{wx,wz}...] }

    this.keys = new Set();
    this._raf = null;
    this._lastTs = 0;
    this._hudTimer = 0;

    this._bindEvents();
  }

  _bindEvents() {
    this._onKeyDown = (e) => {
      if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA")) return;
      const k = e.key.toLowerCase();
      if (["w", "a", "s", "d", "arrowup", "arrowdown", "arrowleft", "arrowright"].includes(k)) {
        this.keys.add(k);
        this.player.path = [];
        this.player.seated = null;
        this.activeDialog = null;
        this.tourActive = false;
        e.preventDefault();
      } else if (k === "f" || k === " " || k === "enter") {
        if (this.activeDialog) {
          if (this.activeDialog.shown < this.activeDialog.text.length) {
            this.activeDialog.shown = this.activeDialog.text.length;
          } else {
            this.activeDialog = null;
          }
          e.preventDefault();
        } else if (this.nearInteractable) {
          this.triggerInteract(this.nearInteractable);
          e.preventDefault();
        }
      } else if (k === "escape") {
        this.activeDialog = null;
        this.player.seated = null;
      } else if (k === "g") {
        this.showDebug = !this.showDebug;
      } else if (k === "x") {
        this.xrayEnabled = !this.xrayEnabled;
      } else if (k === "p") {
        this.animPlaying = !this.animPlaying;
      } else if (k === "e") {
        this.editMode = !this.editMode;
        if (!this.editMode) this.hoverLayer = null;
      } else if (k === "t") {
        this.toggleAutoTour();
      } else if (k === "0") {
        this.camera.fitMode = true;
      } else if (k === "2" || k === "3" || k === "4") {
        this.camera.fitMode = false;
        this.camera.zoom = parseInt(k, 10);
      }
    };
    this._onKeyUp = (e) => this.keys.delete(e.key.toLowerCase());

    this._getVirtualPtr = (e) => {
      const rect = this.canvas.getBoundingClientRect();
      const cx = (e.clientX - rect.left) * (this.canvas.width / rect.width);
      const cy = (e.clientY - rect.top) * (this.canvas.height / rect.height);
      return this.canvasToVirtual(cx, cy);
    };

    this._onPointerDown = (e) => {
      if (!this.rt || e.button !== 0) return;
      const vpt = this._getVirtualPtr(e);
      if (!vpt) return;

      // Check if clicking on a draggable component (when editMode is on OR holding Shift!)
      if (this.editMode || e.shiftKey) {
        const hit = this.hitTestDraggable(vpt.sx, vpt.sy);
        if (hit) {
          this.tourActive = false;
          const groupLayers = hit.group_drag_id
            ? this.layers.filter((l) => l.draggable && l.group_drag_id === hit.group_drag_id)
            : [hit];
          const fy = this.floorHeights[hit.floor] || 0;
          const startW = this.unprojectGround(vpt.sx, vpt.sy, fy);
          this.dragState = {
            primary: hit,
            groupLayers,
            startWx: startW.wx,
            startWz: startW.wz,
            origPos: groupLayers.map((l) => ({ wx: l.curWx, wz: l.curWz })),
            moved: false,
          };
          this.canvas.setPointerCapture?.(e.pointerId);
          this.canvas.style.cursor = "grabbing";
          return;
        }
      }

      // In Play Mode (editMode off), clicking directly near an interactable triggers it (or walks over + interacts!)
      if (!this.editMode && !e.shiftKey) {
        if (this.activeDialog) {
          this.activeDialog = null;
          return;
        }
        const clickedIt = this.hitTestInteractable(vpt.sx, vpt.sy);
        if (clickedIt) {
          const sameF = this.player.floor === clickedIt.floor;
          const dist = Math.hypot(this.player.wx - clickedIt.wx, this.player.wz - clickedIt.wz);
          if (sameF && dist <= (clickedIt.radius || 22) * 1.15) {
            this.triggerInteract(clickedIt);
            return;
          }
          // Walk over to the interactable cleanly
          this.player.seated = null;
          this.tourActive = false;
          const fy = this.floorHeights[clickedIt.floor] ?? 0;
          const ip = this.project(clickedIt.wx, fy, clickedIt.wz);
          this.walkRipple = { sx: ip.sx, sy: ip.sy, age: 0, maxAge: 0.45 };
          this.walkToScreenPoint(ip.sx, ip.sy);
          this._pendingInteract = clickedIt;
          return;
        }
      }

      // Otherwise click empty floor -> Multi-floor A* walk!
      this.player.seated = null;
      this.activeDialog = null;
      this._pendingInteract = null;
      this.tourActive = false;
      this.walkRipple = { sx: vpt.sx, sy: vpt.sy, age: 0, maxAge: 0.45 };
      this.walkToScreenPoint(vpt.sx, vpt.sy);
    };

    this._onPointerMove = (e) => {
      if (!this.rt) return;
      const vpt = this._getVirtualPtr(e);
      if (!vpt) return;

      if (this.dragState) {
        const ds = this.dragState;
        const fy = this.floorHeights[ds.primary.floor] || 0;
        const curW = this.unprojectGround(vpt.sx, vpt.sy, fy);
        const dwx = curW.wx - ds.startWx;
        const dwz = curW.wz - ds.startWz;
        if (Math.hypot(dwx, dwz) > 0.35) ds.moved = true;

        const [minX, minZ, maxX, maxZ] = this.rt.world_bounds;
        for (let i = 0; i < ds.groupLayers.length; i++) {
          const lay = ds.groupLayers[i];
          const orig = ds.origPos[i];
          const nwx = Math.max(minX - 6, Math.min(maxX + 6, orig.wx + dwx));
          const nwz = Math.max(minZ - 6, Math.min(maxZ + 6, orig.wz + dwz));
          this._setLayerWorldPos(lay, nwx, nwz);
        }
        return;
      }

      if (this.editMode || e.shiftKey) {
        const hit = this.hitTestDraggable(vpt.sx, vpt.sy);
        this.hoverLayer = hit;
        this.canvas.style.cursor = hit ? "grab" : "crosshair";
      } else {
        this.hoverLayer = null;
        this.canvas.style.cursor = "crosshair";
      }
    };

    this._onPointerUp = (e) => {
      if (!this.dragState) return;
      const wasMoved = this.dragState.moved;
      this.dragState = null;
      this.canvas.releasePointerCapture?.(e.pointerId);
      this.canvas.style.cursor = this.hoverLayer ? "grab" : "crosshair";
      if (wasMoved) {
        this.rebuildDynamicWalkGrids();
        if (this.onLayoutChange) this.onLayoutChange(this.getLayoutSummary());
      }
    };

    window.addEventListener("keydown", this._onKeyDown);
    window.addEventListener("keyup", this._onKeyUp);
    this.canvas.addEventListener("pointerdown", this._onPointerDown);
    window.addEventListener("pointermove", this._onPointerMove);
    window.addEventListener("pointerup", this._onPointerUp);
  }

  destroy() {
    if (this._raf) cancelAnimationFrame(this._raf);
    window.removeEventListener("keydown", this._onKeyDown);
    window.removeEventListener("keyup", this._onKeyUp);
    this.canvas.removeEventListener("pointerdown", this._onPointerDown);
    window.removeEventListener("pointermove", this._onPointerMove);
    window.removeEventListener("pointerup", this._onPointerUp);
  }

  async _loadImage(url) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error("Failed to load image: " + url));
      img.src = url;
    });
  }

  _extractAlphaMask(img) {
    const c = document.createElement("canvas");
    c.width = img.width;
    c.height = img.height;
    const g = c.getContext("2d");
    g.drawImage(img, 0, 0);
    const data = g.getImageData(0, 0, img.width, img.height).data;
    const a = new Uint8Array(img.width * img.height);
    for (let i = 0; i < a.length; i++) a[i] = data[i * 4 + 3] > 100 ? 1 : 0;
    return { w: img.width, h: img.height, data: a };
  }

  async _loadWalkMask(url) {
    const img = await this._loadImage(url);
    const c = document.createElement("canvas");
    c.width = img.width;
    c.height = img.height;
    const g = c.getContext("2d");
    g.drawImage(img, 0, 0);
    const data = g.getImageData(0, 0, img.width, img.height).data;
    const mask = new Uint8Array(img.width * img.height);
    for (let i = 0; i < mask.length; i++) mask[i] = data[i * 4] > 127 ? 1 : 0;
    return { w: img.width, h: img.height, data: mask };
  }

  async loadScene(runtimeUrl) {
    const res = await fetch(runtimeUrl);
    if (!res.ok) throw new Error(`HTTP ${res.status} loading ${runtimeUrl}`);
    const rt = await res.json();
    rt.floors = rt.floors || [];
    rt.stairs = rt.stairs || [];
    rt.occluders = rt.occluders || [];
    const base = runtimeUrl.slice(0, runtimeUrl.lastIndexOf("/") + 1);
    this.rt = rt;
    this.baseUrl = base;
    this.images = {};
    this.alphaMasks = {};
    this.baseWalkGrids = {};
    this.walkGrids = {};
    this.floorHeights = {};
    this.overhangs = [];
    this.sceneAnims = [];
    this.sceneTime = 0;
    this.hoverLayer = null;
    this.dragState = null;

    const [gw, gh] = rt.grid;
    this.bufCanvas.width = gw;
    this.bufCanvas.height = gh;
    this.bufCtx.imageSmoothingEnabled = false;
    this.playerCanvas.width = gw;
    this.playerCanvas.height = gh;
    this.playerCtx.imageSmoothingEnabled = false;
    this.occMaskCanvas.width = gw;
    this.occMaskCanvas.height = gh;
    this.occMaskCtx.imageSmoothingEnabled = false;

    const loads = [];
    loads.push(this._loadImage(base + rt.master).then((im) => (this.images.master = im)));
    if (rt.base_clean) {
      loads.push(
        this._loadImage(base + rt.base_clean)
          .then((im) => (this.images.base_clean = im))
          .catch(() => (this.images.base_clean = null))
      );
    }

    // Dynamic upper-floor overhangs (`overhangs[]` with automatic V2 `mezzanine_f1` fallback!)
    const rawOverhangs = Array.isArray(rt.overhangs)
      ? rt.overhangs
      : (rt.mezzanine_f1 ? [{ floor: 1, ...rt.mezzanine_f1 }] : []);
    this.overhangs = rawOverhangs
      .filter((ov) => ov && ov.file)
      .map((ov) => {
        const fid = typeof ov.floor === "number" ? ov.floor : 1;
        return { ...ov, floor: fid, imgKey: `overhang_f${fid}` };
      })
      .sort((a, b) => a.floor - b.floor);

    for (const ov of this.overhangs) {
      loads.push(
        this._loadImage(base + ov.file)
          .then((im) => {
            this.images[ov.imgKey] = im;
            if (ov.floor === 1) this.images.mezzanine_f1 = im;
          })
          .catch(() => {
            this.images[ov.imgKey] = null;
          })
      );
    }

    for (const occ of rt.occluders) {
      const occFile = occ.file || occ.static_file;
      if (occFile) {
        loads.push(
          this._loadImage(base + occFile)
            .catch(() => (occ.static_file && occ.static_file !== occFile ? this._loadImage(base + occ.static_file) : null))
            .then((im) => {
              if (!im) {
                this.images["occ_" + occ.name] = null;
                return;
              }
              this.images["occ_" + occ.name] = im;
              if (occ.draggable) this.alphaMasks[occ.name] = this._extractAlphaMask(im);
            })
            .catch(() => {
              this.images["occ_" + occ.name] = null;
            })
        );
      }
      if (occ.anim_sheet && occ.anim_sheet.file) {
        loads.push(
          this._loadImage(base + occ.anim_sheet.file)
            .then((im) => {
              this.images["anim_prop_" + occ.name] = im;
            })
            .catch(() => {
              this.images["anim_prop_" + occ.name] = null;
            })
        );
      }
    }
    this.sceneAnims = Array.isArray(rt.animations) ? rt.animations.filter((a) => a && a.file) : [];
    for (const anim of this.sceneAnims) {
      loads.push(
        this._loadImage(base + anim.file)
          .then((im) => {
            this.images["anim_" + anim.id] = im;
          })
          .catch(() => {
            this.images["anim_" + anim.id] = null;
          })
      );
    }
    for (const fl of rt.floors) {
      this.floorHeights[fl.id] = fl.y;
      const baseMaskFile = fl.walkable_base_mask || fl.walkable_mask;
      loads.push(
        this._loadWalkMask(base + baseMaskFile)
          .catch(() => this._loadWalkMask(base + fl.walkable_mask))
          .then((m) => (this.baseWalkGrids[fl.id] = m))
      );
    }
    await Promise.all(loads);

    // Initialize live layer instances
    this.layers = rt.occluders.map((o) => {
      const aw = o.anchor_world ? [...o.anchor_world] : [0, 0];
      const ascr = o.anchor_screen ? [...o.anchor_screen] : [o.x + o.w * 0.5, o.y + o.h];
      return {
        ...o,
        origWx: aw[0],
        origWz: aw[1],
        origAnchorScreen: ascr,
        curWx: aw[0],
        curWz: aw[1],
        drawX: o.x,
        drawY: o.y,
        curBaselineWorld: (o.baseline_world || []).map((p) => [...p]),
        curBaselineScreen: (o.baseline_screen || []).map((p) => [...p]),
        moved: false,
      };
    });

    this.rebuildDynamicWalkGrids();

    const defaultFloor = rt.floors.length > 0 ? rt.floors[0].id : 0;
    const sp = rt.spawn || { floor: defaultFloor, wx: 40, wz: 40 };
    this.player.floor = this.floorHeights[sp.floor] !== undefined ? sp.floor : defaultFloor;
    this.player.wx = sp.wx;
    this.player.wz = sp.wz;
    this.player.wy = this.floorHeights[this.player.floor] ?? 0;
    this.player.stairId = null;
    this.player.path = [];
    this.player.dirRow = 0;
    this.player.seated = null;

    // V6: Load interactables, toggleable dynamic lights, default Play Mode & Follow Zoom!
    this.interactables = Array.isArray(rt.interactables) ? rt.interactables.map((it) => ({ ...it })) : [];
    this.nearInteractable = null;
    this._pendingInteract = null;
    this.activeDialog = null;
    this.fxParticles = [];
    this.walkRipple = null;
    this.lightStates = {};
    for (const lg of (rt.lights || [])) {
      this.lightStates[lg.id] = lg.on !== false;
    }
    if (this.interactables.length > 0) {
      this.editMode = false; // Immersive Play Mode first on V6 interactive scenes!
      this.hoverLayer = null;
    }
    if (rt.default_zoom && rt.default_zoom > 0) {
      this.camera.fitMode = false;
      this.camera.zoom = rt.default_zoom;
    } else {
      this.camera.fitMode = true;
    }
    this.camera.leadX = 0;
    this.camera.leadY = 0;

    this.dust = [];
    for (let i = 0; i < 24; i++) {
      this.dust.push({
        x: Math.random() * gw,
        y: Math.random() * gh,
        vx: 2.0 + Math.random() * 2.2,
        vy: 0.9 + Math.random() * 1.2,
        phase: Math.random() * Math.PI * 2,
      });
    }

    const p = this.project(this.player.wx, this.player.wy, this.player.wz);
    this.camera.x = p.sx;
    this.camera.y = p.sy - 14;
    this._buildAutoTourWaypoints();
    if (this.onLayoutChange) this.onLayoutChange(this.getLayoutSummary());

    if (!this._raf) {
      this._lastTs = performance.now();
      const loop = (ts) => {
        const dt = Math.min(0.05, (ts - this._lastTs) / 1000);
        this._lastTs = ts;
        this.update(dt);
        this.render();
        this._raf = requestAnimationFrame(loop);
      };
      this._raf = requestAnimationFrame(loop);
    }
  }

  // -------------------------------------------------------------------------
  // Draggable Component Positioning & Live Dynamic Collision Re-Stamping
  // -------------------------------------------------------------------------
  _setLayerWorldPos(lay, nwx, nwz) {
    lay.curWx = nwx;
    lay.curWz = nwz;
    lay.moved = Math.hypot(nwx - lay.origWx, nwz - lay.origWz) > 0.25;
    const fy = this.floorHeights[lay.floor] || 0;
    const proj = this.project(nwx, fy, nwz);
    const dxS = proj.sx - lay.origAnchorScreen[0];
    const dyS = proj.sy - lay.origAnchorScreen[1];
    lay.drawX = Math.round(lay.x + dxS);
    lay.drawY = Math.round(lay.y + dyS);

    if (lay.baseline_rel) {
      lay.curBaselineWorld = lay.baseline_rel.map(([rx, rz]) => [nwx + rx, nwz + rz]);
      lay.curBaselineScreen = lay.curBaselineWorld.map(([bx, bz]) => {
        const pt = this.project(bx, fy, bz);
        return [pt.sx, pt.sy];
      });
      const ds = lay.curBaselineWorld.map(([bx, bz]) => (this.rt.projection === "iso" ? bx + bz : bz));
      lay.sort_depth_avg = ds.reduce((a, b) => a + b, 0) / Math.max(1, ds.length);
    }
  }

  moveComponent(nameOrGroup, dwx, dwz) {
    const targets = this.layers.filter((l) => l.draggable && (l.name === nameOrGroup || l.group_drag_id === nameOrGroup));
    for (const l of targets) this._setLayerWorldPos(l, l.curWx + dwx, l.curWz + dwz);
    if (targets.length) {
      this.rebuildDynamicWalkGrids();
      if (this.onLayoutChange) this.onLayoutChange(this.getLayoutSummary());
    }
  }

  resetLayout() {
    for (const l of this.layers) {
      if (l.draggable) this._setLayerWorldPos(l, l.origWx, l.origWz);
    }
    this.rebuildDynamicWalkGrids();
    if (this.onLayoutChange) this.onLayoutChange(this.getLayoutSummary());
  }

  getLayoutSummary() {
    const groups = new Map();
    for (const l of this.layers) {
      if (!l.draggable) continue;
      const key = l.group_drag_id || l.name;
      if (!groups.has(key)) {
        groups.set(key, {
          id: key,
          label: l.label || key,
          kind: l.kind,
          floor: l.floor,
          wx: Math.round(l.curWx * 10) / 10,
          wz: Math.round(l.curWz * 10) / 10,
          moved: l.moved,
        });
      }
    }
    return [...groups.values()];
  }

  exportLayoutJson() {
    return JSON.stringify(
      {
        scene_id: this.rt?.id,
        schema: "nb3-pixel-scene-pack-layout/2.0",
        components: this.getLayoutSummary(),
      },
      null,
      2
    );
  }

  hitTestDraggable(sx, sy) {
    // Check front-most (highest sort depth, Floor 1 over Floor 0) pixel-alpha hit first!
    const candidates = this.layers
      .filter((l) => l.draggable)
      .sort((a, b) => {
        const fa = typeof a.floor === "number" ? a.floor : 0;
        const fb = typeof b.floor === "number" ? b.floor : 0;
        if (fa !== fb) return fb - fa;
        return (b.sort_depth_avg || 0) - (a.sort_depth_avg || 0);
      });

    for (const lay of candidates) {
      const lx = Math.floor(sx - lay.drawX);
      const ly = Math.floor(sy - lay.drawY);
      if (lx < 0 || ly < 0 || lx >= lay.w || ly >= lay.h) continue;
      const mask = this.alphaMasks[lay.name];
      if (!mask || mask.data[ly * mask.w + lx] === 1) {
        return lay;
      }
    }
    return null;
  }

  rebuildDynamicWalkGrids() {
    if (!this.rt) return;
    const [wMinX, wMinZ] = this.rt.world_bounds;
    const pr = this.rt.player_radius || 4.0;

    for (const fl of this.rt.floors) {
      const base = this.baseWalkGrids[fl.id];
      if (!base) continue;
      const data = new Uint8Array(base.data);
      const gw = base.w;
      const gh = base.h;

      // Stamp every draggable prop's live collider onto this floor!
      for (const lay of this.layers) {
        if (!lay.draggable || lay.floor !== fl.id || !lay.collider_rel) continue;
        const col = lay.collider_rel;
        if (col.type === "circle") {
          const rad = col.r + pr;
          const rad2 = rad * rad;
          const x0 = Math.max(0, Math.floor(lay.curWx - rad - wMinX));
          const x1 = Math.min(gw - 1, Math.ceil(lay.curWx + rad - wMinX));
          const z0 = Math.max(0, Math.floor(lay.curWz - rad - wMinZ));
          const z1 = Math.min(gh - 1, Math.ceil(lay.curWz + rad - wMinZ));
          for (let zi = z0; zi <= z1; zi++) {
            const wz = wMinZ + zi + 0.5;
            for (let xi = x0; xi <= x1; xi++) {
              const wx = wMinX + xi + 0.5;
              if ((wx - lay.curWx) ** 2 + (wz - lay.curWz) ** 2 <= rad2) data[zi * gw + xi] = 0;
            }
          }
        } else if (col.type === "rect") {
          const [rx0, rz0, rx1, rz1] = col.rect;
          const x0 = Math.max(0, Math.floor(lay.curWx + rx0 - pr - wMinX));
          const x1 = Math.min(gw - 1, Math.ceil(lay.curWx + rx1 + pr - wMinX));
          const z0 = Math.max(0, Math.floor(lay.curWz + rz0 - pr - wMinZ));
          const z1 = Math.min(gh - 1, Math.ceil(lay.curWz + rz1 + pr - wMinZ));
          for (let zi = z0; zi <= z1; zi++) {
            for (let xi = x0; xi <= x1; xi++) data[zi * gw + xi] = 0;
          }
        } else if (col.type === "quad") {
          const q = col.quad.map(([qx, qz]) => [lay.curWx + qx, lay.curWz + qz]);
          const qxs = q.map((p) => p[0]);
          const qzs = q.map((p) => p[1]);
          const x0 = Math.max(0, Math.floor(Math.min(...qxs) - pr - wMinX));
          const x1 = Math.min(gw - 1, Math.ceil(Math.max(...qxs) + pr - wMinX));
          const z0 = Math.max(0, Math.floor(Math.min(...qzs) - pr - wMinZ));
          const z1 = Math.min(gh - 1, Math.ceil(Math.max(...qzs) + pr - wMinZ));
          for (let zi = z0; zi <= z1; zi++) {
            const wz = wMinZ + zi + 0.5;
            for (let xi = x0; xi <= x1; xi++) {
              const wx = wMinX + xi + 0.5;
              if (this._pointNearQuad(wx, wz, q, pr)) data[zi * gw + xi] = 0;
            }
          }
        }
      }
      this.walkGrids[fl.id] = { w: gw, h: gh, data };
    }
  }

  _pointNearQuad(px, pz, q, pad) {
    let pos = 0, neg = 0;
    for (let i = 0; i < 4; i++) {
      const a = q[i], b = q[(i + 1) % 4];
      const c = (b[0] - a[0]) * (pz - a[1]) - (b[1] - a[1]) * (px - a[0]);
      if (c > 0) pos++; else if (c < 0) neg++;
      const vx = b[0] - a[0], vz = b[1] - a[1];
      const l2 = vx * vx + vz * vz;
      const t = l2 < 1e-6 ? 0 : Math.max(0, Math.min(1, ((px - a[0]) * vx + (pz - a[1]) * vz) / l2));
      if (Math.hypot(px - (a[0] + t * vx), pz - (a[1] + t * vz)) <= pad) return true;
    }
    return !(pos > 0 && neg > 0);
  }

  async loadCharacter({ url, cell = 64, footX = 32, footY = 58, cols = 8, rows = 4, mode = "topdown4", label = "Hero" }) {
    const img = await this._loadImage(url);
    this.sprite = { img, cell, footX, footY, cols, rows, mode, label };
  }

  // -------------------------------------------------------------------------
  // Projection Helpers
  // -------------------------------------------------------------------------
  project(wx, wy, wz) {
    const rt = this.rt;
    const [ox, oy] = rt.origin;
    const s = rt.scale;
    if (rt.projection === "iso") {
      return { sx: ox + (wx - wz) * s, sy: oy + (wx + wz) * 0.5 * s - wy * s };
    }
    return { sx: ox + wx * s, sy: oy + wz * rt.td_z * s - wy * rt.td_y * s };
  }

  unprojectGround(sx, sy, wy = 0) {
    const rt = this.rt;
    const [ox, oy] = rt.origin;
    const s = rt.scale;
    if (rt.projection === "iso") {
      const dx = (sx - ox) / s;
      const dy = (sy - oy + wy * s) / s;
      return { wx: 0.5 * (dx + 2 * dy), wz: 0.5 * (2 * dy - dx) };
    }
    return { wx: (sx - ox) / s, wz: (sy - oy + wy * rt.td_y * s) / (rt.td_z * s) };
  }

  getViewportTransform() {
    const [gw, gh] = this.rt.grid;
    const cw = this.canvas.width, ch = this.canvas.height;
    if (this.camera.fitMode) {
      const scale = Math.min(cw / gw, ch / gh);
      return { scale, dx: Math.floor((cw - gw * scale) * 0.5), dy: Math.floor((ch - gh * scale) * 0.5) };
    }
    const scale = this.camera.zoom;
    const vw = cw / scale, vh = ch / scale;
    const cx = Math.max(vw * 0.5, Math.min(gw - vw * 0.5, this.camera.x));
    const cy = Math.max(vh * 0.5, Math.min(gh - vh * 0.5, this.camera.y));
    return {
      scale,
      dx: Math.round(cw * 0.5 - (vw >= gw ? gw * 0.5 : cx) * scale),
      dy: Math.round(ch * 0.5 - (vh >= gh ? gh * 0.5 : cy) * scale),
    };
  }

  canvasToVirtual(cx, cy) {
    if (!this.rt) return null;
    const { scale, dx, dy } = this.getViewportTransform();
    const sx = (cx - dx) / scale, sy = (cy - dy) / scale;
    const [gw, gh] = this.rt.grid;
    if (sx < 0 || sy < 0 || sx >= gw || sy >= gh) return null;
    return { sx, sy };
  }

  // -------------------------------------------------------------------------
  // Walkability, Stairs & Multi-Floor A* Pathfinding
  // -------------------------------------------------------------------------
  isWalkable(floorId, wx, wz) {
    const grid = this.walkGrids[floorId];
    if (!grid) return false;
    const [wMinX, wMinZ] = this.rt.world_bounds;
    const xi = Math.floor(wx - wMinX), zi = Math.floor(wz - wMinZ);
    if (xi < 0 || zi < 0 || xi >= grid.w || zi >= grid.h) return false;
    return grid.data[zi * grid.w + xi] === 1;
  }

  stairHeightAt(st, wx, wz) {
    const [x0, z0, x1, z1] = st.rect;
    let u = 0;
    if (st.ascend_axis === "-z") u = (z1 - wz) / Math.max(1e-4, z1 - z0);
    else if (st.ascend_axis === "+z") u = (wz - z0) / Math.max(1e-4, z1 - z0);
    else if (st.ascend_axis === "-x") u = (x1 - wx) / Math.max(1e-4, x1 - x0);
    else u = (wx - x0) / Math.max(1e-4, x1 - x0);
    u = Math.max(0, Math.min(1, u));
    return { u, wy: st.y_from + u * (st.y_to - st.y_from) };
  }

  isInsideStair(st, wx, wz, padEnds = 0.0) {
    const [x0, z0, x1, z1] = st.rect;
    const isZ = st.ascend_axis === "-z" || st.ascend_axis === "+z";
    const span = isZ ? (x1 - x0) : (z1 - z0);
    const sm = Math.min(st.side_margin || 2.5, Math.max(0.5, span * 0.35));
    if (isZ) {
      return wx >= x0 + sm && wx <= x1 - sm && wz >= z0 - padEnds && wz <= z1 + padEnds;
    }
    return wz >= z0 + sm && wz <= z1 - sm && wx >= x0 - padEnds && wx <= x1 + padEnds;
  }

  findStairEntry(floorId, wx, wz) {
    for (const st of (this.rt.stairs || [])) {
      if (floorId !== st.from_floor && floorId !== st.to_floor) continue;
      if (this.isInsideStair(st, wx, wz, 2.5)) {
        const { u } = this.stairHeightAt(st, wx, wz);
        if (floorId === st.from_floor && u <= 0.35) return st;
        if (floorId === st.to_floor && u >= 0.65) return st;
      }
    }
    return null;
  }

  walkToScreenPoint(sx, sy) {
    const sortedFloors = [...(this.rt.floors || [])].sort((a, b) => b.y - a.y);
    // Pass 1: exact walkable hit (highest elevation first) so clicking adjacent lower tiers stays accurate
    for (const fl of sortedFloors) {
      const wpt = this.unprojectGround(sx, sy, fl.y);
      if (this.isWalkable(fl.id, wpt.wx, wpt.wz)) {
        const path = this.findMultiFloorPath(this.player.floor, this.player.wx, this.player.wz, fl.id, wpt.wx, wpt.wz);
        if (path && path.length > 0) {
          this.player.path = path;
          return true;
        }
      }
    }
    // Pass 2: forgiving radius-6 snap for clicks slightly near walls, props, or island rims
    for (const fl of sortedFloors) {
      const wpt = this.unprojectGround(sx, sy, fl.y);
      const snapped = this._snapToWalkable(fl.id, wpt.wx, wpt.wz, 6);
      if (snapped) {
        const path = this.findMultiFloorPath(this.player.floor, this.player.wx, this.player.wz, fl.id, snapped.wx, snapped.wz);
        if (path && path.length > 0) {
          this.player.path = path;
          return true;
        }
      }
    }
    return false;
  }

  _snapToWalkable(floorId, wx, wz, maxR = 6) {
    if (this.isWalkable(floorId, wx, wz)) return { wx, wz };
    for (let r = 1; r <= maxR; r++) {
      for (let dz = -r; dz <= r; dz++) {
        for (let dx = -r; dx <= r; dx++) {
          if (Math.abs(dx) !== r && Math.abs(dz) !== r) continue;
          if (this.isWalkable(floorId, wx + dx, wz + dz)) return { wx: wx + dx, wz: wz + dz };
        }
      }
    }
    return null;
  }

  _pathLength(startWx, startWz, seg) {
    let total = 0, px = startWx, pz = startWz;
    for (const wp of seg) {
      total += Math.hypot(wp.wx - px, wp.wz - pz);
      px = wp.wx; pz = wp.wz;
    }
    return total;
  }

  findMultiFloorPath(startFloor, startWx, startWz, goalFloor, goalWx, goalWz) {
    const stairs = this.rt.stairs || [];

    // Fast path: already on the target integer floor and directly reachable without crossing a bridge/stair
    if (typeof startFloor === "number" && startFloor === goalFloor) {
      const direct = this._bfsFloorPath(startFloor, startWx, startWz, goalWx, goalWz);
      if (direct) return direct;
      if (stairs.length === 0) return null;
    }

    // Generalized Dijkstra over the floor + stair/ramp/bridge macro-graph (supports 0 <-> 1 <-> 2 & same-floor bridges!)
    const queue = [];
    if (startFloor === "stairs") {
      const st0 = stairs.find((s) => s.id === this.player.stairId) || stairs[0];
      if (st0) {
        for (const exitEnd of ["from", "to"]) {
          const exitFloor = exitEnd === "to" ? st0.to_floor : st0.from_floor;
          const landing = this._stairEndPoint(st0, exitEnd);
          const dCost = Math.hypot(landing.wx - startWx, landing.wz - startWz);
          queue.push({
            key: `start_${exitEnd}`,
            floor: exitFloor,
            wx: landing.wx,
            wz: landing.wz,
            cost: dCost,
            path: [{ floor: "stairs", stairId: st0.id, wx: landing.wx, wz: landing.wz, exitFloor }],
          });
        }
      } else {
        const fb = this.rt.floors?.[0]?.id ?? 0;
        queue.push({ key: "start", floor: fb, wx: startWx, wz: startWz, cost: 0, path: [] });
      }
    } else {
      queue.push({ key: "start", floor: startFloor, wx: startWx, wz: startWz, cost: 0, path: [] });
    }

    const bestCost = new Map();
    const settled = new Set();
    let bestGoal = null;

    while (queue.length > 0) {
      let bestI = 0;
      for (let i = 1; i < queue.length; i++) {
        if (queue[i].cost < queue[bestI].cost) bestI = i;
      }
      const cur = queue[bestI];
      queue[bestI] = queue[queue.length - 1];
      queue.pop();

      if (bestGoal && cur.cost >= bestGoal.cost) break;
      if (settled.has(cur.key)) continue;
      settled.add(cur.key);

      // Try reaching the goal on cur.floor directly
      if (cur.floor === goalFloor) {
        const legGoal = this._bfsFloorPath(cur.floor, cur.wx, cur.wz, goalWx, goalWz);
        if (legGoal) {
          const totalCost = cur.cost + this._pathLength(cur.wx, cur.wz, legGoal);
          if (!bestGoal || totalCost < bestGoal.cost) {
            bestGoal = { cost: totalCost, path: [...cur.path, ...legGoal] };
          }
        }
      }

      // Expand every stair, ramp, or bridge accessible from cur.floor
      for (let si = 0; si < stairs.length; si++) {
        const st = stairs[si];
        for (const [enterEnd, exitEnd] of [["from", "to"], ["to", "from"]]) {
          const enterFloor = enterEnd === "to" ? st.to_floor : st.from_floor;
          const exitFloor = exitEnd === "to" ? st.to_floor : st.from_floor;
          if (enterFloor !== cur.floor) continue;

          const nextKey = `st_${si}_${exitEnd}`;
          if (settled.has(nextKey)) continue;

          const pEnter = this._stairEndPoint(st, enterEnd);
          const pExit = this._stairEndPoint(st, exitEnd);
          const leg = this._bfsFloorPath(cur.floor, cur.wx, cur.wz, pEnter.wx, pEnter.wz);
          if (!leg) continue;

          const legCost = this._pathLength(cur.wx, cur.wz, leg);
          const stairCost = Math.hypot(pExit.wx - pEnter.wx, pExit.wz - pEnter.wz) + Math.abs(st.y_to - st.y_from) * 0.5;
          const nCost = cur.cost + legCost + stairCost;
          if (bestCost.has(nextKey) && nCost >= bestCost.get(nextKey)) continue;
          bestCost.set(nextKey, nCost);

          const midStair = {
            floor: "stairs",
            stairId: st.id,
            wx: 0.5 * (st.rect[0] + st.rect[2]),
            wz: 0.5 * (st.rect[1] + st.rect[3]),
          };
          const exitStep = {
            floor: "stairs",
            stairId: st.id,
            wx: pExit.wx,
            wz: pExit.wz,
            exitFloor,
          };
          queue.push({
            key: nextKey,
            floor: exitFloor,
            wx: pExit.wx,
            wz: pExit.wz,
            cost: nCost,
            path: [...cur.path, ...leg, midStair, exitStep],
          });
        }
      }
    }

    return bestGoal ? bestGoal.path : null;
  }

  _stairEndPoint(st, end) {
    const [x0, z0, x1, z1] = st.rect;
    const cx = 0.5 * (x0 + x1), cz = 0.5 * (z0 + z1);
    const isTop = end === "to";
    const floorId = isTop ? st.to_floor : st.from_floor;
    let wx = cx, wz = cz;
    let lip = [x0, z0, x1, z1];
    if (st.ascend_axis === "-z") {
      wz = isTop ? z0 - 2.5 : z1 + 2.5;
      lip = isTop ? [x0, z0 - 5, x1, z0 + 3] : [x0, z1 - 3, x1, z1 + 5];
    } else if (st.ascend_axis === "+z") {
      wz = isTop ? z1 + 2.5 : z0 - 2.5;
      lip = isTop ? [x0, z1 - 3, x1, z1 + 5] : [x0, z0 - 5, x1, z0 + 3];
    } else if (st.ascend_axis === "-x") {
      wx = isTop ? x0 - 2.5 : x1 + 2.5;
      lip = isTop ? [x0 - 5, z0, x0 + 3, z1] : [x1 - 3, z0, x1 + 5, z1];
    } else {
      wx = isTop ? x1 + 2.5 : x0 - 2.5;
      lip = isTop ? [x1 - 3, z0, x1 + 5, z1] : [x0 - 5, z0, x0 + 3, z1];
    }
    const snapped = this._snapToWalkable(floorId, wx, wz, 8);
    if (snapped) return snapped;
    // Fallback: search inside the ramp/bridge landing lip for wide bridges or curved island rims
    let best = null, bestD = Infinity;
    for (let lz = Math.floor(lip[1]); lz <= Math.ceil(lip[3]); lz++) {
      for (let lx = Math.floor(lip[0]); lx <= Math.ceil(lip[2]); lx++) {
        if (this.isWalkable(floorId, lx + 0.5, lz + 0.5)) {
          const d = Math.hypot(lx + 0.5 - wx, lz + 0.5 - wz);
          if (d < bestD) { bestD = d; best = { wx: lx + 0.5, wz: lz + 0.5 }; }
        }
      }
    }
    return best || { wx, wz };
  }

  _stairLandingPoint(st, floorId) {
    return this._stairEndPoint(st, floorId === st.to_floor ? "to" : "from");
  }

  _bfsFloorPath(floorId, sx, sz, gx, gz) {
    const grid = this.walkGrids[floorId];
    if (!grid) return null;
    const [wMinX, wMinZ] = this.rt.world_bounds;
    const step = 2;
    const gw = Math.ceil(grid.w / step), gh = Math.ceil(grid.h / step);
    const startI = Math.max(0, Math.min(gw - 1, Math.floor((sx - wMinX) / step)));
    const startJ = Math.max(0, Math.min(gh - 1, Math.floor((sz - wMinZ) / step)));
    const goalI = Math.max(0, Math.min(gw - 1, Math.floor((gx - wMinX) / step)));
    const goalJ = Math.max(0, Math.min(gh - 1, Math.floor((gz - wMinZ) / step)));
    const cellWalk = (ci, cj) => grid.data[Math.min(grid.h - 1, cj * step + 1) * grid.w + Math.min(grid.w - 1, ci * step + 1)] === 1;
    const total = gw * gh;
    const gScore = new Float32Array(total).fill(1e9);
    const parent = new Int32Array(total).fill(-1);
    const closed = new Uint8Array(total);
    const startIdx = startJ * gw + startI, goalIdx = goalJ * gw + goalI;
    gScore[startIdx] = 0;
    const open = [startIdx];
    const dirs = [[1,0,1],[-1,0,1],[0,1,1],[0,-1,1],[1,1,1.414],[-1,1,1.414],[1,-1,1.414],[-1,-1,1.414]];
    let found = false;
    while (open.length > 0) {
      let bestK = 0, bestF = 1e9;
      for (let k = 0; k < open.length; k++) {
        const idx = open[k], ci = idx % gw, cj = (idx / gw) | 0;
        const f = gScore[idx] + Math.hypot(ci - goalI, cj - goalJ);
        if (f < bestF) { bestF = f; bestK = k; }
      }
      const cur = open[bestK];
      open[bestK] = open[open.length - 1];
      open.pop();
      if (closed[cur]) continue;
      closed[cur] = 1;
      if (cur === goalIdx) { found = true; break; }
      const ci = cur % gw, cj = (cur / gw) | 0;
      for (const [di, dj, cost] of dirs) {
        const ni = ci + di, nj = cj + dj;
        if (ni < 0 || nj < 0 || ni >= gw || nj >= gh) continue;
        const nIdx = nj * gw + ni;
        if (closed[nIdx] || (nIdx !== goalIdx && !cellWalk(ni, nj))) continue;
        if (di !== 0 && dj !== 0 && (!cellWalk(ci + di, cj) || !cellWalk(ci, cj + dj))) continue;
        const ng = gScore[cur] + cost;
        if (ng < gScore[nIdx]) { gScore[nIdx] = ng; parent[nIdx] = cur; open.push(nIdx); }
      }
    }
    if (!found) return null;
    const rev = [];
    let cur = goalIdx;
    while (cur !== -1 && cur !== startIdx) {
      rev.push({ floor: floorId, wx: wMinX + (cur % gw) * step + 1, wz: wMinZ + ((cur / gw) | 0) * step + 1 });
      cur = parent[cur];
    }
    rev.reverse();
    const smooth = [];
    for (let i = 0; i < rev.length; i += 2) smooth.push(rev[i]);
    smooth.push({ floor: floorId, wx: gx, wz: gz });
    return smooth;
  }

  _buildAutoTourWaypoints() {
    const rt = this.rt;
    const floors = rt.floors || [];
    const defaultFloor = floors.length > 0 ? floors[0].id : 0;
    const sp = rt.spawn || { floor: defaultFloor, wx: 40, wz: 40 };
    const spFloor = this.floorHeights[sp.floor] !== undefined ? sp.floor : defaultFloor;
    const spSnapped = this._snapToWalkable(spFloor, sp.wx, sp.wz, 6) || { wx: sp.wx, wz: sp.wz };
    const pts = [{ floor: spFloor, wx: spSnapped.wx, wz: spSnapped.wz }];
    const [wMinX, wMinZ] = rt.world_bounds;

    const sampleFloorCandidates = (fid) => {
      const g = this.walkGrids[fid];
      if (!g) return [];
      const out = [];
      for (let zi = 0; zi < g.h; zi += 5) {
        for (let xi = 0; xi < g.w; xi += 5) {
          if (g.data[zi * g.w + xi]) out.push({ floor: fid, wx: wMinX + xi + 0.5, wz: wMinZ + zi + 0.5 });
        }
      }
      return out;
    };

    const pickFarthestFrom = (cands, refs) => {
      let best = null, bestD = -1;
      for (const c of cands) {
        let minD = Infinity;
        for (const r of refs) {
          const d = Math.hypot(c.wx - r.wx, c.wz - r.wz);
          if (d < minD) minD = d;
        }
        if (minD > bestD) { bestD = minD; best = c; }
      }
      return best;
    };

    if (floors.length <= 1) {
      // 1-floor outdoor terrain: greedy farthest-point sampling across up to 4 scenic spots!
      const cands = sampleFloorCandidates(spFloor);
      for (let k = 0; k < 3 && cands.length > 0; k++) {
        const nextPt = pickFarthestFrom(cands, pts);
        if (!nextPt) break;
        const minSep = Math.min(...pts.map((p) => Math.hypot(nextPt.wx - p.wx, nextPt.wz - p.wz)));
        if (minSep < 12) break;
        pts.push(nextPt);
      }
    } else {
      // 2-floor or 3-floor terrain: tour across every floor in clean order (starting from spawn floor)
      const orderedFloors = [...floors].sort((a, b) => a.id - b.id);
      const startIdx = orderedFloors.findIndex((f) => f.id === spFloor);
      const visitOrder = startIdx >= 0
        ? [...orderedFloors.slice(startIdx), ...orderedFloors.slice(0, startIdx).reverse()]
        : orderedFloors;

      for (const fl of visitOrder) {
        const cands = sampleFloorCandidates(fl.id);
        if (cands.length === 0) continue;
        const sameFloorRefs = pts.filter((p) => p.floor === fl.id);
        const refList = sameFloorRefs.length > 0 ? sameFloorRefs : [pts[pts.length - 1]];
        const best = pickFarthestFrom(cands, refList);
        if (best) pts.push(best);
      }
    }
    this.tourWaypoints = pts;
  }

  _advanceAutoTour() {
    const n = this.tourWaypoints.length;
    if (n <= 1) return false;
    for (let attempt = 0; attempt < n; attempt++) {
      this.tourIndex = (this.tourIndex + 1) % n;
      const rawWp = this.tourWaypoints[this.tourIndex];
      const snapped = this._snapToWalkable(rawWp.floor, rawWp.wx, rawWp.wz, 6);
      if (!snapped) continue;
      const path = this.findMultiFloorPath(this.player.floor, this.player.wx, this.player.wz, rawWp.floor, snapped.wx, snapped.wz);
      if (path && path.length > 0) {
        this.player.path = path;
        return true;
      }
    }
    return false;
  }

  toggleAutoTour() {
    this.tourActive = !this.tourActive;
    if (this.tourActive && this.tourWaypoints.length > 1) {
      this.tourIndex = 0;
      this.tourPause = 0;
      this._advanceAutoTour();
    } else {
      this.player.path = [];
    }
  }

  update(dt) {
    if (!this.rt) return;
    let inX = 0, inY = 0;
    if (this.keys.has("a") || this.keys.has("arrowleft")) inX -= 1;
    if (this.keys.has("d") || this.keys.has("arrowright")) inX += 1;
    if (this.keys.has("w") || this.keys.has("arrowup")) inY -= 1;
    if (this.keys.has("s") || this.keys.has("arrowdown")) inY += 1;

    let moving = false, moveScreenDx = 0, moveScreenDy = 0;
    if (inX !== 0 || inY !== 0) {
      const len = Math.hypot(inX, inY);
      inX /= len; inY /= len;
      let dwx = this.rt.projection === "iso" ? inX * 0.707 + inY * 0.95 : inX;
      let dwz = this.rt.projection === "iso" ? -inX * 0.707 + inY * 0.95 : inY * 1.25;
      const wlen = Math.hypot(dwx, dwz) || 1;
      this._stepPlayer((dwx / wlen) * this.player.speed * dt, (dwz / wlen) * this.player.speed * dt);
      moving = true; moveScreenDx = inX; moveScreenDy = inY;
    } else if (this.player.path.length > 0) {
      const tgt = this.player.path[0];
      const dx = tgt.wx - this.player.wx, dz = tgt.wz - this.player.wz;
      const dist = Math.hypot(dx, dz), stepDist = this.player.speed * dt;
      const pNow = this.project(this.player.wx, this.player.wy, this.player.wz);
      const pTgt = this.project(tgt.wx, this.player.wy, tgt.wz);
      moveScreenDx = pTgt.sx - pNow.sx; moveScreenDy = pTgt.sy - pNow.sy;
      if (dist <= stepDist + 0.6) {
        this.player.wx = tgt.wx; this.player.wz = tgt.wz;
        if (tgt.floor === "stairs") {
          this.player.floor = "stairs"; this.player.stairId = tgt.stairId;
          const st = (this.rt.stairs || []).find((s) => s.id === tgt.stairId);
          if (st) this.player.wy = this.stairHeightAt(st, this.player.wx, this.player.wz).wy;
          if (tgt.exitFloor !== undefined) {
            this.player.floor = tgt.exitFloor; this.player.stairId = null; this.player.wy = this.floorHeights[tgt.exitFloor] ?? 0;
          }
        } else {
          this.player.floor = tgt.floor; this.player.stairId = null; this.player.wy = this.floorHeights[tgt.floor] ?? 0;
        }
        this.player.path.shift();
      } else {
        this.player.wx += (dx / dist) * stepDist;
        this.player.wz += (dz / dist) * stepDist;
        if (tgt.floor === "stairs") {
          this.player.floor = "stairs"; this.player.stairId = tgt.stairId;
          const st = (this.rt.stairs || []).find((s) => s.id === tgt.stairId);
          if (st) this.player.wy = this.stairHeightAt(st, this.player.wx, this.player.wz).wy;
        } else {
          this.player.wy = this.floorHeights[this.player.floor] ?? 0;
        }
      }
      moving = true;
    } else if (this.tourActive && this.tourWaypoints.length > 1) {
      this.tourPause += dt;
      if (this.tourPause > 1.0) {
        this.tourPause = 0;
        this._advanceAutoTour();
      }
    }

    this.player.moving = moving;
    if (moving) {
      this.player.seated = null;
      this.player.animTime += dt * 9.5;
      if (Math.hypot(moveScreenDx, moveScreenDy) > 0.05) {
        this.player.dirRow = Math.abs(moveScreenDx) > Math.abs(moveScreenDy) * 1.15
          ? (moveScreenDx >= 0 ? 1 : 3)
          : (moveScreenDy >= 0 ? 0 : 2);
      }
      // Subtle pixel footstep dust motes
      this.player.stepDustTimer += dt;
      if (this.player.stepDustTimer >= 0.22) {
        this.player.stepDustTimer = 0;
        const fp = this.project(this.player.wx, this.player.wy, this.player.wz);
        this.fxParticles.push({
          x: fp.sx + (Math.random() - 0.5) * 4,
          y: fp.sy + (Math.random() - 0.5) * 2,
          vx: (Math.random() - 0.5) * 8,
          vy: -4 - Math.random() * 5,
          life: 0.38,
          maxLife: 0.38,
          color: "225, 210, 185",
          size: 1,
        });
      }
    } else {
      this.player.animTime = 0;
      this.player.stepDustTimer = 0;
      if (this._pendingInteract) {
        const pi = this._pendingInteract;
        const distP = Math.hypot(this.player.wx - pi.wx, this.player.wz - pi.wz);
        if (this.player.floor === pi.floor && distP <= (pi.radius || 22) * 1.35) {
          this._pendingInteract = null;
          this.triggerInteract(pi);
        }
      }
    }

    if (this.player.seated) {
      this.player.seatBob += dt * 2.4;
    }

    // Update proximity interactable, active dialogue typewriter, click ripple & FX particles
    this._updateV6Interactions(dt);

    const sp = this.project(this.player.wx, this.player.wy, this.player.wz);
    const tgtLeadX = moving ? Math.max(-18, Math.min(18, moveScreenDx * 0.55)) : 0;
    const tgtLeadY = moving ? Math.max(-12, Math.min(12, moveScreenDy * 0.45)) : 0;
    const leadLerp = 1 - Math.exp(-3.5 * dt);
    this.camera.leadX += (tgtLeadX - this.camera.leadX) * leadLerp;
    this.camera.leadY += (tgtLeadY - this.camera.leadY) * leadLerp;
    const lerp = 1 - Math.exp(-6.5 * dt);
    this.camera.x += (sp.sx + this.camera.leadX - this.camera.x) * lerp;
    this.camera.y += (sp.sy - 12 + this.camera.leadY - this.camera.y) * lerp;

    if (this.animPlaying) {
      this.sceneTime += dt;
    }

    const [gw, gh] = this.rt.grid;
    for (const d of this.dust) {
      d.x = (d.x + d.vx * dt + gw) % gw;
      d.y = (d.y + d.vy * dt + gh) % gh;
      d.phase += dt * 1.8;
    }

    this._hudTimer += dt;
    if (this.onHudUpdate && this._hudTimer > 0.08) {
      this._hudTimer = 0;
      this.onHudUpdate({
        wx: Math.round(this.player.wx),
        wy: Math.round(this.player.wy),
        wz: Math.round(this.player.wz),
        floor: this.player.floor,
        occluded: this.player.occluded,
        tour: this.tourActive,
        debug: this.showDebug,
        xray: this.xrayEnabled,
        animPlaying: this.animPlaying,
        animated: Boolean(this.rt && this.rt.animated),
        editMode: this.editMode,
        dragging: this.dragState ? this.dragState.primary.label : null,
        nearInteract: this.nearInteractable ? { id: this.nearInteractable.id, label: this.nearInteractable.label, action: this.nearInteractable.action } : null,
        seated: this.player.seated ? this.player.seated.label : null,
        zoom: this.camera.fitMode ? 0 : this.camera.zoom,
      });
    }
  }

  _stepPlayer(dwx, dwz) {
    const p = this.player;
    const nx = p.wx + dwx, nz = p.wz + dwz;
    if (p.floor === "stairs") {
      const st = (this.rt.stairs || []).find((s) => s.id === p.stairId);
      if (!st) { p.floor = this.rt.floors?.[0]?.id ?? 0; p.wy = this.floorHeights[p.floor] ?? 0; return; }
      const [x0, z0, x1, z1] = st.rect;
      const isZ = st.ascend_axis === "-z" || st.ascend_axis === "+z";
      const span = isZ ? (x1 - x0) : (z1 - z0);
      const sm = Math.min(st.side_margin || 2.5, Math.max(0.5, span * 0.35));
      let cx = isZ ? Math.max(x0 + sm, Math.min(x1 - sm, nx)) : nx;
      let cz = !isZ ? Math.max(z0 + sm, Math.min(z1 - sm, nz)) : nz;
      const { u, wy } = this.stairHeightAt(st, cx, cz);
      const pastBot = (st.ascend_axis === "-z" && cz > z1 + 0.5) || (st.ascend_axis === "+z" && cz < z0 - 0.5) || (st.ascend_axis === "-x" && cx > x1 + 0.5) || (st.ascend_axis === "+x" && cx < x0 - 0.5);
      const pastTop = (st.ascend_axis === "-z" && cz < z0 - 0.5) || (st.ascend_axis === "+z" && cz > z1 + 0.5) || (st.ascend_axis === "-x" && cx < x0 - 0.5) || (st.ascend_axis === "+x" && cx > x1 + 0.5);
      if (pastBot) {
        const land = this.isWalkable(st.from_floor, cx, cz) ? { wx: cx, wz: cz } : this._snapToWalkable(st.from_floor, cx, cz, 5);
        if (land) {
          p.floor = st.from_floor; p.stairId = null; p.wx = land.wx; p.wz = land.wz; p.wy = this.floorHeights[st.from_floor] ?? 0;
          return;
        }
      } else if (pastTop) {
        const land = this.isWalkable(st.to_floor, cx, cz) ? { wx: cx, wz: cz } : this._snapToWalkable(st.to_floor, cx, cz, 5);
        if (land) {
          p.floor = st.to_floor; p.stairId = null; p.wx = land.wx; p.wz = land.wz; p.wy = this.floorHeights[st.to_floor] ?? 0;
          return;
        }
      }
      if (u >= 0 && u <= 1) {
        p.wx = Math.max(x0 + 1, Math.min(x1 - 1, cx)); p.wz = Math.max(z0 + 1, Math.min(z1 - 1, cz)); p.wy = wy;
      }
      return;
    }
    const st = this.findStairEntry(p.floor, nx, nz);
    if (st) {
      p.floor = "stairs"; p.stairId = st.id; p.wx = nx; p.wz = nz; p.wy = this.stairHeightAt(st, nx, nz).wy;
      return;
    }
    if (this.isWalkable(p.floor, nx, nz)) { p.wx = nx; p.wz = nz; }
    else if (this.isWalkable(p.floor, nx, p.wz)) { p.wx = nx; }
    else if (this.isWalkable(p.floor, p.wx, nz)) { p.wz = nz; }
    p.wy = this.floorHeights[p.floor] ?? 0;
  }

  // -------------------------------------------------------------------------
  // Exact Dynamic Multi-Floor Depth Sorting (Fixed & Dragged Props Across 1F/2F/3F+)
  // -------------------------------------------------------------------------
  _getStairForRail(lay) {
    const stairs = this.rt?.stairs || [];
    if (stairs.length === 0) return null;
    if (lay.stair_id) {
      const m = stairs.find((s) => s.id === lay.stair_id);
      if (m) return m;
    }
    if (stairs.length === 1) return stairs[0];
    const byName = stairs.find((s) => lay.name && s.id && lay.name.includes(s.id));
    if (byName) return byName;
    const pts = lay.curBaselineWorld;
    if (pts && pts.length > 0) {
      const mx = pts.reduce((a, q) => a + q[0], 0) / pts.length;
      const mz = pts.reduce((a, q) => a + q[1], 0) / pts.length;
      let best = stairs[0], bestD = Infinity;
      for (const s of stairs) {
        const scx = 0.5 * (s.rect[0] + s.rect[2]), scz = 0.5 * (s.rect[1] + s.rect[3]);
        const d = Math.hypot(mx - scx, mz - scz);
        if (d < bestD) { bestD = d; best = s; }
      }
      return best;
    }
    return stairs[0];
  }

  isLayerInFront(lay, pWx, pWz, pFloor) {
    const oFloor = lay.floor;
    if (typeof pFloor === "number" && typeof oFloor === "number") {
      if (oFloor > pFloor) return true;
      if (oFloor < pFloor) return false;
    }
    if (oFloor === "stairs") {
      const srStair = this._getStairForRail(lay);
      const lo = srStair ? Math.min(srStair.from_floor, srStair.to_floor) : 0;
      const hi = srStair ? Math.max(srStair.from_floor, srStair.to_floor) : 1;
      if (pFloor === "stairs") {
        if (!srStair || !this.player.stairId || srStair.id === this.player.stairId) return true;
        const pSt = (this.rt?.stairs || []).find((s) => s.id === this.player.stairId);
        if (pSt) {
          const pLo = Math.min(pSt.from_floor, pSt.to_floor);
          const pHi = Math.max(pSt.from_floor, pSt.to_floor);
          if (lo >= pHi) return true;
          if (hi <= pLo) return false;
        }
        return true;
      }
      if (typeof pFloor === "number") {
        if (pFloor >= hi && hi > lo) return false;
        if (pFloor < lo) return true;
      }
    }
    const pts = lay.curBaselineWorld;
    if (!pts || pts.length === 0) return false;
    const bias = lay.sort_bias || 0;

    if (this.rt.projection === "iso") {
      const pU = pWx - pWz, pD = pWx + pWz;
      if (pts.length === 1) return pts[0][0] + pts[0][1] + bias > pD;
      let bestD = null;
      for (let i = 0; i < pts.length - 1; i++) {
        const u0 = pts[i][0] - pts[i][1], d0 = pts[i][0] + pts[i][1];
        const u1 = pts[i + 1][0] - pts[i + 1][1], d1 = pts[i + 1][0] + pts[i + 1][1];
        if (pU >= Math.min(u0, u1) - 0.5 && pU <= Math.max(u0, u1) + 0.5) {
          const t = Math.abs(u1 - u0) < 1e-5 ? 0.5 : Math.max(0, Math.min(1, (pU - u0) / (u1 - u0)));
          const segD = d0 + t * (d1 - d0);
          if (bestD === null || segD > bestD) bestD = segD;
        }
      }
      if (bestD !== null) return bestD + bias > pD;
      let near = pts[0], nd = Infinity;
      for (const q of pts) { const d = Math.abs(q[0] - q[1] - pU); if (d < nd) { nd = d; near = q; } }
      return near[0] + near[1] + bias > pD;
    }
    let bestZ = null;
    for (let i = 0; i < pts.length - 1; i++) {
      const [x0, z0] = pts[i], [x1, z1] = pts[i + 1];
      if (pWx >= Math.min(x0, x1) - 0.5 && pWx <= Math.max(x0, x1) + 0.5) {
        const t = Math.abs(x1 - x0) < 1e-5 ? 0.5 : Math.max(0, Math.min(1, (pWx - x0) / (x1 - x0)));
        const segZ = z0 + t * (z1 - z0);
        if (bestZ === null || segZ > bestZ) bestZ = segZ;
      }
    }
    if (bestZ !== null) return bestZ + bias > pWz;
    let near = pts[0], nd = Infinity;
    for (const q of pts) { const d = Math.abs(q[0] - pWx); if (d < nd) { nd = d; near = q; } }
    return near[1] + bias > pWz;
  }

  _drawLayer(bctx, lay, addToXray = false) {
    const img = this.images["occ_" + lay.name];
    const ash = lay.anim_sheet;
    const animImg = ash ? this.images["anim_prop_" + lay.name] : null;
    if (!img && !animImg) return false;
    // Soft dynamic contact shadow underneath moved draggable components!
    if (lay.draggable && lay.moved) {
      const fy = this.floorHeights[lay.floor] || 0;
      const p = this.project(lay.curWx, fy, lay.curWz);
      bctx.fillStyle = "rgba(12, 10, 18, 0.28)";
      bctx.beginPath();
      bctx.ellipse(Math.round(p.sx), Math.round(p.sy), Math.max(8, lay.w * 0.32), Math.max(4, lay.w * 0.14), 0, 0, Math.PI * 2);
      bctx.fill();
    }
    if (animImg && ash && ash.frames > 0) {
      const fi = Math.floor(this.sceneTime * (ash.fps || 8)) % ash.frames;
      const dx = lay.drawX + (ash.dx || 0);
      const dy = lay.drawY + (ash.dy || 0);
      bctx.drawImage(animImg, fi * ash.w, 0, ash.w, ash.h, dx, dy, ash.w, ash.h);
      if (addToXray && lay.xray) {
        this.occMaskCtx.drawImage(animImg, fi * ash.w, 0, ash.w, ash.h, dx, dy, ash.w, ash.h);
        return true;
      }
      return false;
    }
    if (!img) return false;
    bctx.drawImage(img, lay.drawX, lay.drawY);
    if (addToXray && lay.xray) {
      this.occMaskCtx.drawImage(img, lay.drawX, lay.drawY);
      return true;
    }
    return false;
  }

  _drawAmbientEffects(bctx, gw, gh) {
    const amb = this.rt && this.rt.ambient;
    if (!amb) return;
    const t = (this.sceneTime * 0.72) % 1.0;

    // 1) Crisp 1px/2px pixel-aligned rising waterfall mist sparkles
    for (const wfb of (amb.waterfall_mist_zones || [])) {
      const [x0, , x1, y1] = wfb;
      const bw = Math.max(8, x1 - x0);
      for (let k = 0; k < 8; k++) {
        const ph = (t + k / 8.0) % 1.0;
        const px = Math.round(x0 + ((k * 17 + 5) % bw) + Math.sin(ph * Math.PI * 2 + k) * 2.0);
        const py = Math.round(y1 - 2 - ph * 14.0);
        if (px >= 0 && px < gw && py >= 0 && py < gh) {
          const alpha = (ph > 0.15 && ph < 0.75) ? 0.72 : 0.36;
          bctx.fillStyle = `rgba(232, 248, 255, ${alpha.toFixed(2)})`;
          bctx.fillRect(px, py, ph < 0.45 ? 2 : 1, 1);
        }
      }
    }

    // 2) Gentle drifting cherry blossom petals (only on scenes with sakura emitters!)
    const fi = Math.floor(this.sceneTime * 6);
    for (const src of (amb.petal_emitters || [])) {
      const [ex, ey] = src;
      for (let k = 0; k < 5; k++) {
        const ph = (t + k * 0.2) % 1.0;
        const px = Math.round(ex + (k - 2) * 14 + ph * 26.0 + Math.sin(ph * Math.PI * 2 + k) * 4.0);
        const py = Math.round(ey + ph * 34.0);
        if (px >= 0 && px < gw - 1 && py >= 0 && py < gh - 1) {
          bctx.fillStyle = (k % 2 === 0) ? "rgb(250, 212, 220)" : "rgb(255, 232, 236)";
          bctx.fillRect(px, py, ((fi + k) % 2 === 0) ? 2 : 1, 1);
        }
      }
    }

    // 3) Subtle sunlit dust motes in cutaway window shafts (scale pixel size cleanly for V7 native 1344px!)
    const moteSz = gw > 900 ? 2 : 1;
    for (const mbox of (amb.sunbeam_dust_zones || [])) {
      const [x0, y0, x1, y1] = mbox;
      const bw = Math.max(12, x1 - x0), bh = Math.max(12, y1 - y0);
      for (let k = 0; k < 14; k++) {
        const ph = (t * 0.65 + k / 14.0) % 1.0;
        const px = Math.round(x0 + ((k * 37 + 11) % bw) + ph * 18.0);
        const py = Math.round(y0 + ((k * 23 + 5) % bh) + ph * 11.0);
        const a = 0.62 * Math.sin(ph * Math.PI);
        if (a > 0.08 && px >= 0 && px < gw - moteSz && py >= 0 && py < gh - moteSz) {
          bctx.fillStyle = `rgba(255, 248, 214, ${a.toFixed(2)})`;
          bctx.fillRect(px, py, moteSz, moteSz);
        }
      }
    }

    // 4) V6.2 Multi-Biome Silky Periodic Weather
    const weather = amb.weather;
    if (weather === "neon_rain") {
      for (let k = 0; k < 34; k++) {
        const ph = (this.sceneTime * 1.15 + k * 0.137) % 1.0;
        const sx = Math.round((((k * 53 + 17) % (gw + 40)) - ph * 34.0));
        const sy = Math.round((((k * 31 + 11) % (gh + 20)) - 20 + ph * 130.0)) % gh;
        const rgb = (k % 3 !== 0) ? "150, 224, 255" : "245, 168, 240";
        for (let seg = 0; seg < 4; seg++) {
          const rx = sx + seg, ry = sy - seg * 2;
          if (rx >= 0 && rx < gw && ry >= 0 && ry < gh) {
            bctx.fillStyle = `rgba(${rgb}, ${(0.34 * (1 - seg * 0.18)).toFixed(2)})`;
            bctx.fillRect(rx, ry, 1, 1);
          }
        }
      }
    } else if (weather === "snowfall") {
      for (let k = 0; k < 32; k++) {
        const ph = (t * 0.55 + k / 32.0) % 1.0;
        const px = (Math.round(((k * 47 + 13) % gw) + Math.sin(ph * Math.PI * 2 + k) * 5.0 - ph * 14.0) + gw) % gw;
        const py = Math.round(((k * 29 + 7) % gh) + ph * 56.0) % gh;
        bctx.fillStyle = `rgba(242, 248, 255, ${(0.70 * (0.5 + 0.5 * Math.sin(ph * Math.PI))).toFixed(2)})`;
        bctx.fillRect(px, py, 1, 1);
      }
    } else if (weather === "fireflies") {
      for (let k = 0; k < 14; k++) {
        const ph = (t * 0.5 + k / 14.0) % 1.0;
        const px = Math.round(gw * 0.14 + ((k * 59 + 19) % Math.floor(gw * 0.72)) + Math.sin(ph * Math.PI * 2 + k) * 6.0);
        const py = Math.round(gh * 0.18 + ((k * 41 + 13) % Math.floor(gh * 0.64)) + Math.cos(ph * Math.PI * 2 + k * 1.3) * 4.0);
        const a = 0.80 * Math.pow(Math.sin(ph * Math.PI), 1.6);
        if (a > 0.10) {
          bctx.fillStyle = `rgba(224, 255, 152, ${a.toFixed(2)})`;
          bctx.fillRect(px, py, 1, 1);
        }
      }
    } else if (weather === "embers") {
      for (let k = 0; k < 16; k++) {
        const ph = (t * 0.65 + k / 16.0) % 1.0;
        const px = Math.round(gw * 0.15 + ((k * 43 + 17) % Math.floor(gw * 0.70)) + Math.sin(ph * Math.PI * 2 + k) * 5.0);
        const py = Math.round(gh * 0.85 - ph * (gh * 0.52));
        const a = 0.78 * Math.sin(ph * Math.PI);
        if (a > 0.10) {
          bctx.fillStyle = `rgba(255, 198, 96, ${a.toFixed(2)})`;
          bctx.fillRect(px, py, 1, 1);
        }
      }
    } else if (weather === "onsen_steam") {
      for (const lbox of (amb.onsen_steam_zones || [])) {
        const [x0, y0, x1, y1] = lbox;
        const bw = Math.max(12, x1 - x0), bh = Math.max(8, y1 - y0);
        for (let k = 0; k < 12; k++) {
          const ph = (t * 0.55 + k / 12.0) % 1.0;
          const px = Math.round(x0 + ((k * 29 + 7) % bw) + Math.sin(ph * Math.PI * 2 + k) * 2.2);
          const py = Math.round(y0 + bh * 0.65 - ph * 18.0);
          const a = 0.45 * Math.sin(ph * Math.PI);
          if (a > 0.08 && px >= 0 && px < gw && py >= 0 && py < gh) {
            bctx.fillStyle = `rgba(244, 248, 252, ${a.toFixed(2)})`;
            bctx.fillRect(px, py, 2, 1);
          }
        }
      }
    }
  }

  // -------------------------------------------------------------------------
  // Native Pixel Rendering (Clean Base + Animated Overlays + Live Sorted Draggable Layers + X-Ray!)
  // -------------------------------------------------------------------------
  render() {
    if (!this.rt || (!this.images.base_clean && !this.images.master)) return;
    const [gw, gh] = this.rt.grid;
    const bctx = this.bufCtx;

    // 1) Draw Prop-Free Clean/Static Architectural Backdrop + V7.3 Looping Base Water/Lava/Foliage Strips!
    bctx.clearRect(0, 0, gw, gh);
    bctx.drawImage(this.images.base_clean || this.images.master, 0, 0);
    for (const anim of this.sceneAnims) {
      const alay = anim.layer || "base";
      if (alay !== "base" && alay !== "bg" && alay !== "playplane") continue;
      const aImg = this.images["anim_" + anim.id];
      if (!aImg || !anim.frames) continue;
      const fi = Math.floor(this.sceneTime * (anim.fps || 8)) % anim.frames;
      const ax = (anim.x || 0) + (anim.dx || 0);
      const ay = (anim.y || 0) + (anim.dy || 0);
      bctx.drawImage(aImg, fi * anim.w, 0, anim.w, anim.h, ax, ay, anim.w, anim.h);
    }

    // Prepare player sprite on isolated offscreen canvas (reused for warm natural X-ray!)
    const pPos = this.project(this.player.wx, this.player.wy, this.player.wz);
    const cScale = (this.rt && this.rt.character_scale) ? this.rt.character_scale : 1.0;
    const seatDrop = this.player.seated ? Math.round(3 * cScale) : 0;
    const psx = Math.round(pPos.sx), psy = Math.round(pPos.sy) + seatDrop;
    this.playerCtx.clearRect(0, 0, gw, gh);
    this.playerCtx.imageSmoothingEnabled = false;
    if (this.sprite.img) {
      const col = this.player.moving ? Math.floor(this.player.animTime) % this.sprite.cols : 0;
      const row = Math.min(this.sprite.rows - 1, this.player.dirRow);
      const cell = this.sprite.cell;
      const dw = Math.round(cell * cScale);
      const dh = Math.round(cell * cScale);
      const dfx = Math.round(this.sprite.footX * cScale);
      const dfy = Math.round(this.sprite.footY * cScale);
      this.playerCtx.drawImage(this.sprite.img, col * cell, row * cell, cell, cell, psx - dfx, psy - dfy, dw, dh);
    }

    const drawPlayerNow = () => {
      bctx.fillStyle = "rgba(24, 18, 16, 0.30)";
      bctx.beginPath();
      bctx.ellipse(psx, Math.round(pPos.sy), Math.max(4, Math.round(7 * cScale)), Math.max(2, Math.round(3.3 * cScale)), 0, 0, Math.PI * 2);
      bctx.fill();
      if (this.sprite.img) bctx.drawImage(this.playerCanvas, 0, 0);
    };

    // Group and sort all layers cleanly by integer floor & live ground depth (supports 1F, 2F, 3F+!)
    const floorSet = new Set((this.rt.floors || []).map((fl) => fl.id));
    const layersByFloor = new Map();
    const stairRails = [];
    for (const l of this.layers) {
      if (l.floor === "stairs") {
        stairRails.push(l);
      } else {
        const fid = typeof l.floor === "number" ? l.floor : 0;
        floorSet.add(fid);
        if (!layersByFloor.has(fid)) layersByFloor.set(fid, []);
        layersByFloor.get(fid).push(l);
      }
    }
    for (const arr of layersByFloor.values()) {
      arr.sort((a, b) => (a.sort_depth_avg || 0) - (b.sort_depth_avg || 0));
    }
    const overhangByFloor = new Map();
    for (const ov of this.overhangs) {
      floorSet.add(ov.floor);
      overhangByFloor.set(ov.floor, ov);
    }
    const sortedFloorIds = [...floorSet].sort((a, b) => a - b);

    this.occMaskCtx.clearRect(0, 0, gw, gh);
    let anyXray = false;

    const drawUpperFloorOver = (fid) => {
      const ov = overhangByFloor.get(fid);
      const ovImg = ov ? this.images[ov.imgKey] : null;
      const fLayers = layersByFloor.get(fid) || [];
      if (ov && ovImg) {
        bctx.drawImage(ovImg, ov.x, ov.y);
        this.occMaskCtx.drawImage(ovImg, ov.x, ov.y);
        anyXray = true;
        for (const l of fLayers) {
          if (l.draggable || l.anim_sheet) {
            if (this._drawLayer(bctx, l, true)) anyXray = true;
          }
        }
      } else {
        for (const l of fLayers) {
          if (this._drawLayer(bctx, l, true)) anyXray = true;
        }
      }
      for (const sr of stairRails) {
        const st = this._getStairForRail(sr);
        const srLo = st ? Math.min(st.from_floor, st.to_floor) : 0;
        if (srLo === fid) {
          if (this._drawLayer(bctx, sr, true)) anyXray = true;
        }
      }
    };

    if (typeof this.player.floor === "number") {
      const pf = this.player.floor;
      // 1) All floors strictly below player: draw draggable or animated props behind player
      for (const fid of sortedFloorIds) {
        if (fid >= pf) break;
        for (const l of (layersByFloor.get(fid) || [])) {
          if (l.draggable || l.anim_sheet) this._drawLayer(bctx, l, false);
        }
      }
      // 2) Same-floor draggable or animated props behind player
      const curLayers = layersByFloor.get(pf) || [];
      for (const l of curLayers) {
        if (!this.isLayerInFront(l, this.player.wx, this.player.wz, pf)) {
          if (l.draggable || l.anim_sheet) this._drawLayer(bctx, l, false);
        }
      }
      // 3) Player sprite
      drawPlayerNow();
      // 4) Same-floor occluders & draggables in front of player + stair near rails starting on this floor
      for (const l of curLayers) {
        if (this.isLayerInFront(l, this.player.wx, this.player.wz, pf)) {
          if (this._drawLayer(bctx, l, true)) anyXray = true;
        }
      }
      for (const sr of stairRails) {
        const st = this._getStairForRail(sr);
        const srLo = st ? Math.min(st.from_floor, st.to_floor) : 0;
        if (srLo === pf && this.isLayerInFront(sr, this.player.wx, this.player.wz, pf)) {
          if (this._drawLayer(bctx, sr, true)) anyXray = true;
        }
      }
      // 5) All upper floors strictly above player (`ov.floor > playerFloor`): overhangs + upper props!
      for (const fid of sortedFloorIds) {
        if (fid > pf) drawUpperFloorOver(fid);
      }
    } else if (this.player.floor === "stairs") {
      const activeSt = (this.rt.stairs || []).find((s) => s.id === this.player.stairId) || (this.rt.stairs || [])[0];
      const lo = activeSt ? Math.min(activeSt.from_floor, activeSt.to_floor) : 0;
      const hi = activeSt ? Math.max(activeSt.from_floor, activeSt.to_floor) : 1;

      // 1) Floors strictly below stair + upper landing floor draggables/animated props behind stairs
      for (const fid of sortedFloorIds) {
        if (fid < lo) {
          for (const l of (layersByFloor.get(fid) || [])) {
            if (l.draggable || l.anim_sheet) this._drawLayer(bctx, l, false);
          }
        }
      }
      if (hi > lo) {
        for (const l of (layersByFloor.get(hi) || [])) {
          if (l.draggable || l.anim_sheet) this._drawLayer(bctx, l, false);
        }
      }
      for (const l of (layersByFloor.get(lo) || [])) {
        if (!this.isLayerInFront(l, this.player.wx, this.player.wz, lo)) {
          if (l.draggable || l.anim_sheet) this._drawLayer(bctx, l, false);
        }
      }
      // 2) Player on stairs
      drawPlayerNow();
      // 3) Active stair near handrail(s) & foreground lower-floor occluders/draggables
      for (const sr of stairRails) {
        const st = this._getStairForRail(sr);
        if (!activeSt || !st || st.id === activeSt.id) {
          if (this._drawLayer(bctx, sr, true)) anyXray = true;
        }
      }
      for (const l of (layersByFloor.get(lo) || [])) {
        if (this.isLayerInFront(l, this.player.wx, this.player.wz, lo)) {
          if (this._drawLayer(bctx, l, true)) anyXray = true;
        }
      }
      // 4) Floors strictly above stair upper landing (e.g. 3F overhang over 0->1 stair!)
      for (const fid of sortedFloorIds) {
        if (fid > hi) drawUpperFloorOver(fid);
      }
    }

    // Pixel-Exact Natural Warm Translucent Silhouette (Cayden / Witchbrook style — zero harsh cyan!)
    let isOccluded = false;
    if (this.xrayEnabled && anyXray && this.sprite.img) {
      const cScale = (this.rt && this.rt.character_scale) ? this.rt.character_scale : 1.0;
      const dw = Math.round(this.sprite.cell * cScale);
      const dh = Math.round(this.sprite.cell * cScale);
      const px0 = Math.max(0, psx - Math.round(this.sprite.footX * cScale));
      const py0 = Math.max(0, psy - Math.round(this.sprite.footY * cScale));
      const pw = Math.min(gw - px0, dw), ph = Math.min(gh - py0, dh);
      if (pw > 0 && ph > 0) {
        this.occMaskCtx.globalCompositeOperation = "source-in";
        this.occMaskCtx.drawImage(this.playerCanvas, 0, 0);
        this.occMaskCtx.globalCompositeOperation = "source-atop";
        this.occMaskCtx.fillStyle = "rgba(255, 242, 214, 0.14)";
        this.occMaskCtx.fillRect(px0, py0, pw, ph);
        this.occMaskCtx.globalCompositeOperation = "source-over";
        bctx.save();
        bctx.globalAlpha = 0.40;
        bctx.drawImage(this.occMaskCanvas, 0, 0);
        bctx.restore();
        const sample = this.occMaskCtx.getImageData(Math.max(0, psx - 4), Math.max(0, psy - Math.round(16 * cScale)), 8, Math.max(6, Math.round(12 * cScale))).data;
        for (let i = 3; i < sample.length; i += 16) {
          if (sample[i] > 40) { isOccluded = true; break; }
        }
      }
    }
    this.player.occluded = isOccluded;

    // V6: Warm toggleable dynamic lamp glows & tabletop light pools
    this._drawV6DynamicLights(bctx);

    // V7.3: Foreground ambient animation strips (lamps, fires, steam, sunbeam shimmer, petals, weather!)
    for (const anim of this.sceneAnims) {
      if (anim.layer !== "fg" && anim.layer !== "overlay") continue;
      const aImg = this.images["anim_" + anim.id];
      if (!aImg || !anim.frames) continue;
      const fi = Math.floor(this.sceneTime * (anim.fps || 8)) % anim.frames;
      const ax = (anim.x || 0) + (anim.dx || 0);
      const ay = (anim.y || 0) + (anim.dy || 0);
      bctx.drawImage(aImg, fi * anim.w, 0, anim.w, anim.h, ax, ay, anim.w, anim.h);
    }

    // V6: Click-to-walk contracting pixel diamond ring & footstep/brew particles
    if (this.walkRipple) {
      const prog = this.walkRipple.age / this.walkRipple.maxAge;
      const rad = Math.max(2, Math.round((1.0 - prog) * 8 + 2));
      const alpha = Math.max(0, (1.0 - prog) * 0.85);
      bctx.save();
      bctx.strokeStyle = `rgba(255, 232, 165, ${alpha.toFixed(2)})`;
      bctx.lineWidth = 1;
      bctx.beginPath();
      bctx.moveTo(this.walkRipple.sx, this.walkRipple.sy - rad * 0.5);
      bctx.lineTo(this.walkRipple.sx + rad, this.walkRipple.sy);
      bctx.lineTo(this.walkRipple.sx, this.walkRipple.sy + rad * 0.5);
      bctx.lineTo(this.walkRipple.sx - rad, this.walkRipple.sy);
      bctx.closePath();
      bctx.stroke();
      bctx.restore();
    }
    for (const pt of this.fxParticles) {
      const a = Math.max(0, Math.min(1, pt.life / pt.maxLife)) * 0.85;
      bctx.fillStyle = `rgba(${pt.color}, ${a.toFixed(2)})`;
      bctx.fillRect(Math.round(pt.x), Math.round(pt.y), pt.size, pt.size);
    }

    // Crisp pixel-art V5 ambient mist & cherry blossom petals
    if (this.rt && this.rt.ambient) {
      this._drawAmbientEffects(bctx, gw, gh);
    }

    // Subtle floating dust motes
    if (this.showDust) {
      for (const d of this.dust) {
        const a = 0.14 + 0.18 * (0.5 + 0.5 * Math.sin(d.phase));
        bctx.fillStyle = `rgba(255, 244, 198, ${a.toFixed(2)})`;
        bctx.fillRect(Math.round(d.x), Math.round(d.y), 1, 1);
      }
    }

    // Highlight hovered or actively dragged component in Edit Mode!
    const activeHighlight = this.dragState ? this.dragState.primary : this.hoverLayer;
    if (activeHighlight) {
      const group = activeHighlight.group_drag_id
        ? this.layers.filter((l) => l.draggable && l.group_drag_id === activeHighlight.group_drag_id)
        : [activeHighlight];
      const bx0 = Math.min(...group.map((l) => l.drawX));
      const by0 = Math.min(...group.map((l) => l.drawY));
      const bx1 = Math.max(...group.map((l) => l.drawX + l.w));
      const by1 = Math.max(...group.map((l) => l.drawY + l.h));
      bctx.save();
      bctx.strokeStyle = this.dragState ? "#4ec4b2" : "#e6b44c";
      bctx.lineWidth = 1;
      bctx.setLineDash([3, 2]);
      bctx.strokeRect(bx0 - 1.5, by0 - 1.5, bx1 - bx0 + 3, by1 - by0 + 3);
      bctx.restore();
    }

    if (this.showDebug) this._renderDebugOverlay(bctx);

    const cw = this.canvas.width, ch = this.canvas.height;
    this.ctx.imageSmoothingEnabled = false;
    this._drawV6Backdrop(cw, ch);
    const { scale, dx, dy } = this.getViewportTransform();
    this.ctx.drawImage(this.bufCanvas, 0, 0, gw, gh, dx, dy, Math.round(gw * scale), Math.round(gh * scale));
    // Crisp high-DPI pixel-game HUD overlays: floating [F] interact pill, seated emote & RPG dialogue box!
    this._drawV6CanvasOverlay(scale, dx, dy, cw, ch);
  }

  // -------------------------------------------------------------------------
  // V6.0 Real-World Pixel-Game Interaction Engine (Hotspots, Sit, Lights, RPG Dialog, Clean Backdrop)
  // -------------------------------------------------------------------------
  setBackdropMode(mode) {
    this.backdropMode = mode || "auto";
  }

  hitTestInteractable(sx, sy) {
    let best = null, bestD = 20;
    for (const it of this.interactables) {
      const fy = this.floorHeights[it.floor] ?? 0;
      const p = this.project(it.wx, fy + (it.y_off || 8), it.wz);
      const d = Math.hypot(sx - p.sx, sy - p.sy);
      if (d < bestD) { bestD = d; best = it; }
    }
    return best;
  }

  triggerInteractById(id, instant = false) {
    const it = this.interactables.find((x) => x.id === id);
    if (it) {
      this.player.floor = it.floor;
      this.player.wy = this.floorHeights[it.floor] ?? 0;
      this.player.wx = it.wx;
      this.player.wz = it.wz;
      this.triggerInteract(it);
      if (instant && this.activeDialog) {
        this.activeDialog.shown = this.activeDialog.text.length;
        this.activeDialog.timer = 9.0;
      }
      const p = this.project(this.player.wx, this.player.wy, this.player.wz);
      this.camera.x = p.sx;
      this.camera.y = p.sy - 12;
      return true;
    }
    return false;
  }

  interactNearest() {
    if (this.nearInteractable) {
      this.triggerInteract(this.nearInteractable);
      return true;
    }
    return false;
  }

  spawnFxBurst(wx, wy, wz, kind = "steam", count = 12) {
    const p = this.project(wx, wy, wz);
    for (let i = 0; i < count; i++) {
      const isWarm = kind === "sparkle" || (kind === "brew" && i % 3 === 0);
      this.fxParticles.push({
        x: p.sx + (Math.random() - 0.5) * 14,
        y: p.sy - Math.random() * 8,
        vx: (Math.random() - 0.5) * 10,
        vy: -10 - Math.random() * 14,
        life: 0.7 + Math.random() * 0.5,
        maxLife: 1.2,
        color: isWarm ? "255, 224, 130" : "242, 246, 250",
        size: Math.random() < 0.45 ? 2 : 1,
      });
    }
  }

  triggerInteract(it) {
    if (!it) return;
    const fy = this.floorHeights[it.floor] ?? 0;
    if (it.kind === "seat") {
      if (this.player.seated && this.player.seated.id === it.id) {
        this.player.seated = null;
        return;
      }
      this.player.path = [];
      this.player.floor = it.floor;
      this.player.wy = fy + (it.seat_y_off || 0);
      this.player.wx = it.seat_wx ?? it.wx;
      this.player.wz = it.seat_wz ?? it.wz;
      this.player.dirRow = it.dir_row ?? 0;
      this.player.seated = it;
      this.player.seatBob = 0;
      this.activeDialog = it.dialog ? { id: it.id, title: it.label, text: it.dialog, shown: 0, timer: 0 } : null;
      this.spawnFxBurst(this.player.wx, this.player.wy + 12, this.player.wz, "sparkle", 6);
    } else if (it.kind === "light_toggle") {
      const lid = it.light_id || "all";
      if (lid === "all") {
        const anyOn = Object.values(this.lightStates).some(Boolean);
        for (const k of Object.keys(this.lightStates)) this.lightStates[k] = !anyOn;
      } else {
        this.lightStates[lid] = !this.lightStates[lid];
      }
      const isNowOn = lid === "all" ? Object.values(this.lightStates).some(Boolean) : !!this.lightStates[lid];
      this.activeDialog = {
        id: it.id,
        title: it.label,
        text: isNowOn ? (it.dialog_on || "暖黄灯光缓缓亮起，木桌与杯碟染上一层温柔的微光。") : (it.dialog_off || "灯盏轻声熄灭，窗外的自然日光重新铺满角落。"),
        shown: 0,
        timer: 0,
      };
      this.spawnFxBurst(it.wx, fy + 14, it.wz, "sparkle", 8);
    } else {
      // "brew" | "inspect"
      if (it.kind === "brew") {
        this.spawnFxBurst(it.wx, fy + 14, it.wz, "brew", 16);
      } else {
        this.spawnFxBurst(it.wx, fy + 12, it.wz, "sparkle", 7);
      }
      this.activeDialog = {
        id: it.id,
        title: it.label,
        text: it.dialog || "这里弥漫着细致的像素生活气息。",
        shown: 0,
        timer: 0,
      };
    }
    if (this.onInteractChange) this.onInteractChange(it);
  }

  _updateV6Interactions(dt) {
    if (this.walkRipple) {
      this.walkRipple.age += dt;
      if (this.walkRipple.age >= this.walkRipple.maxAge) this.walkRipple = null;
    }
    for (let i = this.fxParticles.length - 1; i >= 0; i--) {
      const pt = this.fxParticles[i];
      pt.x += pt.vx * dt;
      pt.y += pt.vy * dt;
      pt.life -= dt;
      if (pt.life <= 0) this.fxParticles.splice(i, 1);
    }
    if (this.activeDialog) {
      this.activeDialog.timer += dt;
      this.activeDialog.shown = Math.min(this.activeDialog.text.length, Math.floor(this.activeDialog.timer * 34));
    }
    // Find nearest interactable on current floor
    let best = null, bestD = Infinity;
    if (typeof this.player.floor === "number") {
      for (const it of this.interactables) {
        if (it.floor !== this.player.floor) continue;
        const d = Math.hypot(this.player.wx - it.wx, this.player.wz - it.wz);
        if (d <= (it.radius || 22) && d < bestD) {
          bestD = d;
          best = it;
        }
      }
    }
    this.nearInteractable = best;
  }

  _drawV6DynamicLights(bctx) {
    const lights = this.rt && this.rt.lights;
    if (!lights || !lights.length) return;
    bctx.save();
    bctx.globalCompositeOperation = "lighter";
    for (const lg of lights) {
      if (!this.lightStates[lg.id]) continue;
      const fy = this.floorHeights[lg.floor] ?? 0;
      const p = this.project(lg.wx, fy + (lg.y_off || 12), lg.wz);
      const pulse = 0.92 + 0.08 * Math.sin(this.sceneTime * 4.2 + lg.wx * 0.13);
      const r = (lg.radius || 28) * pulse;
      const grad = bctx.createRadialGradient(p.sx, p.sy, 1, p.sx, p.sy, r);
      const col = lg.color || "255, 206, 128";
      const intensity = (lg.intensity || 0.24) * pulse;
      grad.addColorStop(0, `rgba(${col}, ${(intensity * 1.45).toFixed(3)})`);
      grad.addColorStop(0.45, `rgba(${col}, ${(intensity * 0.55).toFixed(3)})`);
      grad.addColorStop(1, `rgba(${col}, 0)`);
      bctx.fillStyle = grad;
      bctx.beginPath();
      bctx.arc(Math.round(p.sx), Math.round(p.sy), Math.round(r), 0, Math.PI * 2);
      bctx.fill();
    }
    bctx.restore();
  }

  _drawV6Backdrop(cw, ch) {
    const mode = this.backdropMode === "auto"
      ? (this.rt && this.rt.transparent_exterior ? "paper" : "dark")
      : this.backdropMode;
    if (mode === "checker") {
      const sz = 16;
      for (let y = 0; y < ch; y += sz) {
        for (let x = 0; x < cw; x += sz) {
          this.ctx.fillStyle = (((x / sz) + (y / sz)) % 2 === 0) ? "#232630" : "#1a1d25";
          this.ctx.fillRect(x, y, sz, sz);
        }
      }
      return;
    }
    if (mode === "paper") {
      this.ctx.fillStyle = (this.rt && this.rt.backdrop_color) || "#f2ebdc";
      this.ctx.fillRect(0, 0, cw, ch);
      return;
    }
    this.ctx.fillStyle = "#12141b";
    this.ctx.fillRect(0, 0, cw, ch);
  }

  _drawV6CanvasOverlay(scale, dx, dy, cw, ch) {
    const ctx = this.ctx;
    const toScreen = (vx, vy) => [Math.round(dx + vx * scale), Math.round(dy + vy * scale)];

    // 1) Floating pixel interaction badge above nearest interactable (Play Mode only)
    if (!this.editMode && this.nearInteractable && !this.activeDialog) {
      const it = this.nearInteractable;
      const fy = this.floorHeights[it.floor] ?? 0;
      const p = this.project(it.wx, fy + (it.y_off || 22), it.wz);
      const bob = Math.round(Math.sin(this.sceneTime * 5.0) * 3);
      const [sx, sy] = toScreen(p.sx, p.sy);
      const isSeatedHere = this.player.seated && this.player.seated.id === it.id;
      const txt = isSeatedHere ? `[F] 起身离开` : `[F] ${it.action || it.label}`;
      ctx.save();
      ctx.font = '600 12px "PingFang SC", "Microsoft YaHei", system-ui, sans-serif';
      const tw = ctx.measureText(txt).width;
      const bw = Math.round(tw + 20), bh = 26;
      const bx = Math.max(10, Math.min(cw - bw - 10, sx - Math.round(bw * 0.5)));
      const by = Math.max(10, sy - bh - 10 + bob);
      ctx.fillStyle = "rgba(24, 21, 18, 0.90)";
      ctx.strokeStyle = "#e6b44c";
      ctx.lineWidth = 2;
      ctx.fillRect(bx, by, bw, bh);
      ctx.strokeRect(bx + 1, by + 1, bw - 2, bh - 2);
      ctx.fillStyle = "#fff6de";
      ctx.textBaseline = "middle";
      ctx.fillText(txt, bx + 10, by + bh * 0.5 + 0.5);
      ctx.restore();
    }

    // 2) Cozy floating pixel emote pill when seated!
    if (this.player.seated && !this.activeDialog) {
      const p = this.project(this.player.wx, this.player.wy + 30, this.player.wz);
      const [sx, sy] = toScreen(p.sx, p.sy);
      const bob = Math.round(Math.sin(this.player.seatBob) * 2.5);
      const emote = this.player.seated.emote || "☕ 休憩中";
      ctx.save();
      ctx.font = '600 11px "PingFang SC", "Microsoft YaHei", system-ui, sans-serif';
      const tw = ctx.measureText(emote).width;
      const bw = Math.round(tw + 14), bh = 22;
      const bx = Math.max(8, Math.min(cw - bw - 8, sx - Math.round(bw * 0.5)));
      const by = Math.max(8, sy - bh - 8 + bob);
      ctx.fillStyle = "rgba(255, 248, 232, 0.95)";
      ctx.strokeStyle = "#4d3a2a";
      ctx.lineWidth = 2;
      ctx.fillRect(bx, by, bw, bh);
      ctx.strokeRect(bx + 1, by + 1, bw - 2, bh - 2);
      ctx.fillStyle = "#3a291c";
      ctx.textBaseline = "middle";
      ctx.fillText(emote, bx + 7, by + bh * 0.5 + 0.5);
      ctx.restore();
    }

    // 3) Authentic Retro Pixel RPG Dialogue Box cleanly lifted above bottom HUD bar!
    if (this.activeDialog) {
      const dlg = this.activeDialog;
      const boxW = Math.min(cw - 60, 680);
      const boxH = 82;
      const bx = Math.round((cw - boxW) * 0.5);
      const by = ch - boxH - 54;
      ctx.save();
      // Subtle grounded drop shadow + crisp double gold pixel border
      ctx.fillStyle = "rgba(8, 7, 6, 0.45)";
      ctx.fillRect(bx + 4, by + 5, boxW, boxH);
      ctx.fillStyle = "rgba(22, 19, 17, 0.95)";
      ctx.fillRect(bx, by, boxW, boxH);
      ctx.strokeStyle = "#e6b44c";
      ctx.lineWidth = 2;
      ctx.strokeRect(bx + 2, by + 2, boxW - 4, boxH - 4);
      ctx.strokeStyle = "rgba(255, 240, 200, 0.25)";
      ctx.lineWidth = 1;
      ctx.strokeRect(bx + 5.5, by + 5.5, boxW - 11, boxH - 11);
      // Title tag pill
      ctx.font = '700 13px "PingFang SC", "Microsoft YaHei", system-ui, sans-serif';
      const titleW = ctx.measureText(dlg.title).width + 22;
      ctx.fillStyle = "#e6b44c";
      ctx.fillRect(bx + 16, by - 13, Math.round(titleW), 24);
      ctx.fillStyle = "#1c150f";
      ctx.textBaseline = "middle";
      ctx.fillText(dlg.title, bx + 27, by - 1);
      // Typewriter dialogue text (auto-wraps cleanly inside box!)
      ctx.font = '400 15px "PingFang SC", "Microsoft YaHei", system-ui, sans-serif';
      ctx.fillStyle = "#f9f1df";
      const shownStr = dlg.text.slice(0, dlg.shown);
      const maxLineW = boxW - 42;
      let line = "", ly = by + 34;
      for (const chChar of shownStr) {
        if (ctx.measureText(line + chChar).width > maxLineW) {
          ctx.fillText(line, bx + 20, ly);
          line = chChar;
          ly += 22;
        } else {
          line += chChar;
        }
      }
      if (line) ctx.fillText(line, bx + 20, ly);
      // Blinking continue prompt
      if (dlg.shown >= dlg.text.length) {
        ctx.font = '600 11.5px ui-monospace, monospace';
        ctx.fillStyle = Math.floor(this.sceneTime * 2.5) % 2 === 0 ? "#e6b44c" : "#8c7a58";
        ctx.fillText("▼ [F / CLICK] 继续", bx + boxW - 138, by + boxH - 15);
      }
      ctx.restore();
    }
  }

  _renderDebugOverlay(ctx) {
    const rt = this.rt;
    const [wMinX, wMinZ] = rt.world_bounds;
    const fColors = {
      0: "rgba(50, 235, 130, 0.38)",
      1: "rgba(70, 200, 255, 0.45)",
      2: "rgba(255, 165, 95, 0.48)",
    };
    for (const fl of (rt.floors || [])) {
      const g = this.walkGrids[fl.id];
      if (!g) continue;
      ctx.fillStyle = fColors[fl.id] || "rgba(255,220,80,0.35)";
      for (let zi = 0; zi < g.h; zi += 4) {
        for (let xi = 0; xi < g.w; xi += 4) {
          if (!g.data[zi * g.w + xi]) continue;
          const pt = this.project(wMinX + xi + 0.5, fl.y, wMinZ + zi + 0.5);
          ctx.fillRect(Math.round(pt.sx), Math.round(pt.sy), 1, 1);
        }
      }
    }
    for (const lay of this.layers) {
      const bs = lay.curBaselineScreen;
      if (!bs || bs.length < 2) continue;
      ctx.strokeStyle = lay.draggable ? "rgba(255, 195, 55, 0.95)" : "rgba(255, 65, 185, 0.9)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(bs[0][0], bs[0][1]);
      for (let i = 1; i < bs.length; i++) ctx.lineTo(bs[i][0], bs[i][1]);
      ctx.stroke();
    }
    if (this.player.path.length > 0) {
      ctx.strokeStyle = "#ffe45e";
      ctx.beginPath();
      const p0 = this.project(this.player.wx, this.player.wy, this.player.wz);
      ctx.moveTo(p0.sx, p0.sy);
      for (const wp of this.player.path) {
        let wy = this.floorHeights[wp.floor] ?? 0;
        if (wp.floor === "stairs") {
          const st = (rt.stairs || []).find((s) => s.id === wp.stairId);
          wy = st ? this.stairHeightAt(st, wp.wx, wp.wz).wy : this.player.wy;
        }
        const pt = this.project(wp.wx, wy, wp.wz);
        ctx.lineTo(pt.sx, pt.sy);
      }
      ctx.stroke();
    }
  }
}
