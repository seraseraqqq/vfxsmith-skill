/**
 * VfxSmith — Playable 2D Side-Scroller Parallax & Platformer Engine (V1.0)
 * ========================================================================
 * Zero-dependency Canvas2D pixel-perfect side-scroller engine supporting:
 *   - 6-depth-layer horizontal/vertical parallax (bg_parallax -> playplane -> behind props -> hero -> front occluders w/ warm X-ray -> fg atmosphere -> fg_parallax 1.14x)
 *   - Real platformer physics: run, coyote time, jump buffer, variable jump height, double jump, one-way platform drop-through (S+Space), ladder climb
 *   - 24f @ 8fps living animated strips (water flow, waterfalls, locked-trunk tree sway, grass wind, campfires, lanterns, particles)
 *   - Live Edit Mode (press E): drag & drop freestanding props with zero ghosting + reset layout
 *   - Interactables (press F), toggleable warm lights, collision debug view (press C), hero selector & Auto-Patrol demo mode
 */

export class SideScrollerEngine {
  constructor(canvas, callbacks = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d", { alpha: false });
    this.ctx.imageSmoothingEnabled = false;
    this.callbacks = callbacks;

    this.rt = null;
    this.baseUrl = "";
    this.images = new Map();
    this.propStates = [];

    this.zoom = 1.48;
    this.editMode = false;
    this.showDebug = false;
    this.showLights = true;
    this.autoDemo = false;
    this.parallaxScale = 1.0;

    // Camera (top-left in world 1344x756 coordinates)
    this.cam = { x: 0, y: 0 };

    // Player physics state
    this.player = {
      x: 160,
      y: 520,
      vx: 0,
      vy: 0,
      w: 26,
      h: 54,
      facing: 1, // 1 = right, -1 = left
      onGround: false,
      onOneWay: false,
      onLadder: false,
      coyoteTimer: 0,
      jumpBuffer: 0,
      dropTimer: 0,
      jumpsLeft: 2,
      animTime: 0,
      stepDustTimer: 0,
      heroId: "h03_forest_ranger",
    };

    this.heroSheet = null;
    this.heroXrayCanvas = document.createElement("canvas");
    this.heroXrayCtx = this.heroXrayCanvas.getContext("2d");
    this.xrayScratch = document.createElement("canvas");
    this.xrayScratchCtx = this.xrayScratch.getContext("2d");

    this.keys = new Set();
    this.dust = [];
    this.activeDialog = null;
    this.nearInteract = null;
    this.dragProp = null;
    this.hoverProp = null;
    this.dragOffset = { x: 0, y: 0 };
    this.animClock = 0;
    this.autoTimer = 0;

    this._raf = 0;
    this._lastTs = 0;
    this._boundEvents = [];
    this._bindInputs();
  }

  _on(target, type, fn, opts) {
    target.addEventListener(type, fn, opts);
    this._boundEvents.push([target, type, fn, opts]);
  }

  _bindInputs() {
    this._on(window, "keydown", (e) => {
      if (e.target && ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
      const k = e.key.toLowerCase();
      if (["arrowleft", "arrowright", "arrowup", "arrowdown", " "].includes(k)) {
        e.preventDefault();
      }
      if (["a", "d", "w", "s", "arrowleft", "arrowright", "arrowup", "arrowdown", " "].includes(k)) {
        if (this.autoDemo) {
          this.autoDemo = false;
          this.callbacks.onStateChange?.();
        }
      }
      if ((k === " " || k === "w" || k === "arrowup") && !this.keys.has(k)) {
        const downHeld = this.keys.has("s") || this.keys.has("arrowdown");
        if (k === " " && downHeld && this.player.onOneWay) {
          this.player.dropTimer = 0.22;
          this.player.onGround = false;
          this.player.y += 4;
          this.player.vy = 95;
        } else if (!this.player.onLadder || k === " ") {
          this.player.jumpBuffer = 0.13;
          if (this.player.onLadder && k === " ") {
            this.player.onLadder = false;
            this.player.vy = (this.rt?.physics?.jump_vel ?? -560) * 0.85;
            this.player.jumpsLeft = 1;
          }
        }
      }
      if (k === "e" && !this.keys.has(k)) {
        this.setEditMode(!this.editMode);
      }
      if (k === "c" && !this.keys.has(k)) {
        this.showDebug = !this.showDebug;
        this.callbacks.onStateChange?.();
      }
      if (k === "f" && !this.keys.has(k)) {
        this.triggerInteract();
      }
      this.keys.add(k);
    });

    this._on(window, "keyup", (e) => {
      const k = e.key.toLowerCase();
      this.keys.delete(k);
      // Variable jump height cut on early release
      if ((k === " " || k === "w" || k === "arrowup") && this.player.vy < -220) {
        this.player.vy *= 0.56;
      }
    });

    this._on(this.canvas, "pointerdown", (e) => {
      const pt = this._canvasToWorld(e);
      if (this.editMode) {
        const hit = this._pickProp(pt.x, pt.y);
        if (hit) {
          this.dragProp = hit;
          this.dragOffset.x = pt.x - hit.x;
          this.dragOffset.y = pt.y - hit.y;
          this.canvas.setPointerCapture(e.pointerId);
          this.callbacks.onPropSelect?.(hit);
        }
      } else {
        // Click near interactable triggers it; otherwise gentle hop/move assist
        if (this.nearInteract) {
          const dx = pt.x - this.nearInteract.x;
          const dy = pt.y - this.nearInteract.y;
          if (Math.hypot(dx, dy) < 75) {
            this.triggerInteract();
            return;
          }
        }
        // Clear active dialog on canvas click
        if (this.activeDialog) {
          this.activeDialog = null;
          this.callbacks.onDialog?.(null);
        }
      }
    });

    this._on(this.canvas, "pointermove", (e) => {
      const pt = this._canvasToWorld(e);
      if (this.editMode && this.dragProp) {
        const W = this.rt?.width ?? 1344;
        const H = this.rt?.height ?? 756;
        this.dragProp.x = Math.round(Math.max(-40, Math.min(W - 20, pt.x - this.dragOffset.x)));
        this.dragProp.y = Math.round(Math.max(-40, Math.min(H - 20, pt.y - this.dragOffset.y)));
      } else if (this.editMode) {
        this.hoverProp = this._pickProp(pt.x, pt.y);
        this.canvas.style.cursor = this.hoverProp ? "grab" : "default";
      } else {
        this.hoverProp = null;
        this.canvas.style.cursor = "default";
      }
    });

    this._on(this.canvas, "pointerup", () => {
      this.dragProp = null;
    });
  }

  _canvasToWorld(e) {
    const rect = this.canvas.getBoundingClientRect();
    const sx = ((e.clientX - rect.left) / rect.width) * this.canvas.width;
    const sy = ((e.clientY - rect.top) / rect.height) * this.canvas.height;
    return {
      x: this.cam.x + sx / this.zoom,
      y: this.cam.y + sy / this.zoom,
    };
  }

  _pickProp(wx, wy) {
    for (let i = this.propStates.length - 1; i >= 0; i--) {
      const p = this.propStates[i];
      if (!p.draggable) continue;
      if (wx >= p.x && wx <= p.x + p.w && wy >= p.y && wy <= p.y + p.h) {
        return p;
      }
    }
    return null;
  }

  async _loadImage(url) {
    if (this.images.has(url)) return this.images.get(url);
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => {
        this.images.set(url, img);
        resolve(img);
      };
      img.onerror = () => reject(new Error(`Failed to load ${url}`));
      img.src = url;
    });
  }

  async setHero(heroId) {
    this.player.heroId = heroId;
    const url = `/pixel-characters/humanoid/${heroId}/out/${heroId}_walk.png`;
    try {
      this.heroSheet = await this._loadImage(url);
    } catch {
      this.heroSheet = null;
    }
  }

  async loadScene(runtimeUrl, heroId = "h03_forest_ranger") {
    const resp = await fetch(runtimeUrl);
    if (!resp.ok) throw new Error(`HTTP ${resp.status} for ${runtimeUrl}`);
    const rt = await resp.json();
    this.rt = rt;
    this.baseUrl = runtimeUrl.slice(0, runtimeUrl.lastIndexOf("/") + 1);
    this.zoom = rt.default_zoom || 1.48;
    this.activeDialog = null;
    this.dust = [];

    const urls = [
      this.baseUrl + rt.parallax.bg_file,
      this.baseUrl + rt.playplane_file,
      ...(rt.props || []).map((p) => this.baseUrl + p.file),
      ...(rt.props || []).filter((p) => p.anim_sheet).map((p) => this.baseUrl + p.anim_sheet.file),
      ...(rt.animations || []).map((a) => this.baseUrl + a.file),
    ];
    await Promise.all([
      ...urls.map((u) => this._loadImage(u).catch(() => null)),
      this.setHero(heroId),
    ]);

    this.resetLayout();
    this.resetPlayer();
    this.callbacks.onLoaded?.(rt);
    this.callbacks.onStateChange?.();
    if (!this._raf) {
      this._lastTs = performance.now();
      this._raf = requestAnimationFrame((ts) => this._loop(ts));
    }
  }

  resetLayout() {
    if (!this.rt) return;
    this.propStates = (this.rt.props || []).map((p) => ({
      ...p,
      origX: p.x,
      origY: p.y,
    }));
  }

  resetPlayer() {
    if (!this.rt) return;
    const sp = this.rt.spawn || { x: 160, y: 500, facing: 1 };
    this.player.x = sp.x;
    this.player.y = sp.y;
    this.player.vx = 0;
    this.player.vy = 0;
    this.player.facing = sp.facing || 1;
    this.player.onGround = false;
    this.player.onLadder = false;
    this.player.jumpsLeft = 2;
    this._snapCamera(true);
  }

  setEditMode(flag) {
    this.editMode = !!flag;
    this.dragProp = null;
    this.callbacks.onStateChange?.();
  }

  setZoom(z) {
    this.zoom = Math.max(1.0, Math.min(2.2, Number(z) || 1.48));
    this._snapCamera(false);
    this.callbacks.onStateChange?.();
  }

  toggleAutoDemo() {
    this.autoDemo = !this.autoDemo;
    this.autoTimer = 0;
    this.callbacks.onStateChange?.();
  }

  triggerInteract() {
    if (!this.nearInteract) return;
    this.activeDialog = {
      title: this.nearInteract.label,
      text: this.nearInteract.dialog || "",
    };
    this.callbacks.onDialog?.(this.activeDialog);
  }

  _spawnDust(x, y, count = 5, color = "#e9e2ce") {
    for (let i = 0; i < count; i++) {
      this.dust.push({
        x: x + (Math.random() - 0.5) * 14,
        y: y - Math.random() * 4,
        vx: (Math.random() - 0.5) * 65,
        vy: -20 - Math.random() * 45,
        life: 0.25 + Math.random() * 0.2,
        maxLife: 0.45,
        sz: Math.random() > 0.5 ? 4 : 2,
        color,
      });
    }
  }

  _loop(ts) {
    const dt = Math.min(0.05, Math.max(0.001, (ts - this._lastTs) / 1000));
    this._lastTs = ts;
    this.animClock += dt;

    if (this.rt) {
      this._stepPhysics(dt);
      this._snapCamera(false, dt);
      this._render();
    }
    this._raf = requestAnimationFrame((t) => this._loop(t));
  }

  _stepPhysics(dt) {
    const p = this.player;
    const phys = this.rt.physics || {};
    const grav = phys.gravity || 1420;
    const runSpd = phys.run_speed || 250;
    const jumpVel = phys.jump_vel || -560;
    const dblJumpVel = phys.double_jump_vel || -490;
    const climbSpd = phys.climb_speed || 165;

    let moveX = 0;
    let moveY = 0;

    if (this.autoDemo) {
      this.autoTimer += dt;
      // Gentle scenic showcase run back and forth across bridge + periodic hops
      const phase = (this.autoTimer % 12) / 12;
      if (phase < 0.45) moveX = 1;
      else if (phase > 0.52 && phase < 0.96) moveX = -1;
      if (p.onGround && Math.abs((this.autoTimer % 3.2) - 1.5) < dt * 1.2) {
        p.jumpBuffer = 0.1;
      }
    } else if (!this.editMode) {
      if (this.keys.has("a") || this.keys.has("arrowleft")) moveX -= 1;
      if (this.keys.has("d") || this.keys.has("arrowright")) moveX += 1;
      if (this.keys.has("w") || this.keys.has("arrowup")) moveY -= 1;
      if (this.keys.has("s") || this.keys.has("arrowdown")) moveY += 1;
    }

    if (moveX !== 0) p.facing = moveX > 0 ? 1 : -1;

    // Check ladder overlap
    const ladders = this.rt.ladders || [];
    const hitLadder = ladders.find(
      (l) => p.x >= l.x - 10 && p.x <= l.x + l.w + 10 && p.y >= l.y - 4 && p.y - p.h <= l.y + l.h,
    );
    if (hitLadder && moveY !== 0) {
      p.onLadder = true;
      p.onGround = false;
      p.jumpsLeft = 2;
      p.x += (hitLadder.x + hitLadder.w * 0.5 - p.x) * Math.min(1, dt * 12);
    } else if (!hitLadder) {
      p.onLadder = false;
    }

    if (p.dropTimer > 0) p.dropTimer -= dt;
    if (p.jumpBuffer > 0) p.jumpBuffer -= dt;
    if (p.onGround) {
      p.coyoteTimer = 0.11;
      p.jumpsLeft = 2;
    } else if (p.coyoteTimer > 0) {
      p.coyoteTimer -= dt;
    }

    if (p.onLadder) {
      p.vx = moveX * (runSpd * 0.55);
      p.vy = moveY * climbSpd;
      if (moveY !== 0) p.animTime += dt * 7;
    } else {
      const targetVx = moveX * runSpd;
      const accel = p.onGround ? 18 : 11;
      p.vx += (targetVx - p.vx) * Math.min(1, dt * accel);
      if (Math.abs(p.vx) < 4 && moveX === 0) p.vx = 0;

      // Consume buffered jump (ground / coyote OR air double jump)
      if (p.jumpBuffer > 0) {
        if (p.coyoteTimer > 0) {
          p.vy = jumpVel;
          p.onGround = false;
          p.coyoteTimer = 0;
          p.jumpsLeft = 1;
          p.jumpBuffer = 0;
          this._spawnDust(p.x, p.y, 6, "#f4ebd4");
        } else if (p.jumpsLeft > 0) {
          p.vy = dblJumpVel;
          p.jumpsLeft -= 1;
          p.jumpBuffer = 0;
          this._spawnDust(p.x, p.y, 7, "#d9f4ff");
        }
      }
      p.vy = Math.min(820, p.vy + grav * dt);
    }

    // Horizontal motion + solid side collision
    const prevX = p.x;
    const prevY = p.y;
    p.x += p.vx * dt;
    const halfW = p.w * 0.5;
    p.x = Math.max(halfW + 6, Math.min(this.rt.width - halfW - 6, p.x));

    const solids = this.rt.solids || [];
    for (const s of solids) {
      // Allow stepping up tiny ledges <= 10px smoothly
      if (p.y > s.y + 10 && p.y - p.h < s.y + s.h) {
        if (p.x + halfW > s.x && p.x - halfW < s.x + s.w) {
          if (prevX <= s.x) {
            p.x = s.x - halfW;
            p.vx = 0;
          } else if (prevX >= s.x + s.w) {
            p.x = s.x + s.w + halfW;
            p.vx = 0;
          }
        }
      }
    }

    // Vertical motion + solid & one-way landing
    p.y += p.vy * dt;
    const wasOnGround = p.onGround;
    p.onGround = false;
    p.onOneWay = false;

    if (!p.onLadder) {
      // Solid floor / ceiling collision
      for (const s of solids) {
        if (p.x + halfW - 3 > s.x && p.x - halfW + 3 < s.x + s.w) {
          if (p.vy >= 0 && prevY <= s.y + 12 && p.y >= s.y) {
            p.y = s.y;
            if (!wasOnGround && p.vy > 180) this._spawnDust(p.x, p.y, 5, "#e6dec8");
            p.vy = 0;
            p.onGround = true;
          } else if (p.vy < 0 && prevY - p.h >= s.y + s.h - 10 && p.y - p.h <= s.y + s.h) {
            p.y = s.y + s.h + p.h;
            p.vy = 0;
          }
        }
      }
      // One-way jump-through platforms
      if (p.vy >= 0 && p.dropTimer <= 0) {
        for (const pl of this.rt.platforms || []) {
          if (p.x + halfW - 4 > pl.x && p.x - halfW + 4 < pl.x + pl.w) {
            if (prevY <= pl.y + 12 && p.y >= pl.y) {
              p.y = pl.y;
              if (!wasOnGround && p.vy > 180) this._spawnDust(p.x, p.y, 4, "#efe4c8");
              p.vy = 0;
              p.onGround = true;
              p.onOneWay = true;
            }
          }
        }
      }
    }

    // Safety floor / water rescue
    if (p.y > this.rt.height + 40) {
      this.resetPlayer();
      return;
    }

    // Animation timing & running footstep dust
    if (p.onGround && Math.abs(p.vx) > 20) {
      p.animTime += dt * (Math.abs(p.vx) / 24);
      p.stepDustTimer -= dt;
      if (p.stepDustTimer <= 0) {
        this._spawnDust(p.x - p.facing * 8, p.y, 2, "#dfd7bf");
        p.stepDustTimer = 0.24;
      }
    } else if (!p.onLadder) {
      p.animTime += dt * 1.8;
    }

    // Update dust particles
    for (let i = this.dust.length - 1; i >= 0; i--) {
      const d = this.dust[i];
      d.x += d.vx * dt;
      d.y += d.vy * dt;
      d.vy += 120 * dt;
      d.life -= dt;
      if (d.life <= 0) this.dust.splice(i, 1);
    }

    // Nearest interactable
    let bestIt = null;
    let bestD = 1e9;
    for (const it of this.rt.interactables || []) {
      const dist = Math.hypot(p.x - it.x, p.y - 26 - it.y);
      if (dist <= (it.radius || 68) && dist < bestD) {
        bestD = dist;
        bestIt = it;
      }
    }
    if (bestIt !== this.nearInteract) {
      this.nearInteract = bestIt;
      this.callbacks.onNearInteract?.(bestIt);
    }
  }

  _snapCamera(instant = false, dt = 0.016) {
    if (!this.rt) return;
    const vw = this.canvas.width / this.zoom;
    const vh = this.canvas.height / this.zoom;
    const lookX = this.player.facing * 52;
    const targetX = Math.max(0, Math.min(Math.max(0, this.rt.width - vw), this.player.x + lookX - vw * 0.5));
    const targetY = Math.max(0, Math.min(Math.max(0, this.rt.height - vh), this.player.y - 80 - vh * 0.52));
    if (instant) {
      this.cam.x = targetX;
      this.cam.y = targetY;
    } else {
      const k = Math.min(1, dt * 7.5);
      this.cam.x += (targetX - this.cam.x) * k;
      this.cam.y += (targetY - this.cam.y) * k;
    }
  }

  _drawAnimStrips(layerName, offsetX = 0, offsetY = 0) {
    for (const a of this.rt.animations || []) {
      if (a.layer !== layerName) continue;
      const img = this.images.get(this.baseUrl + a.file);
      if (!img) continue;
      const fi = Math.floor(this.animClock * (a.fps || 8)) % a.frames;
      this.ctx.drawImage(img, fi * a.w, 0, a.w, a.h, a.x + offsetX, a.y + offsetY, a.w, a.h);
    }
  }

  _drawProps(layerName, extraOffsetX = 0) {
    const ctx = this.ctx;
    for (const pr of this.propStates) {
      if (pr.layer !== layerName) continue;
      let dx = pr.x + extraOffsetX;
      let dy = pr.y;
      if (pr.anim_sheet) {
        const st = this.images.get(this.baseUrl + pr.anim_sheet.file);
        if (st) {
          const fi = Math.floor(this.animClock * (pr.anim_sheet.fps || 8)) % pr.anim_sheet.frames;
          ctx.drawImage(
            st,
            fi * pr.anim_sheet.w, 0, pr.anim_sheet.w, pr.anim_sheet.h,
            dx + (pr.anim_sheet.dx || 0), dy + (pr.anim_sheet.dy || 0),
            pr.anim_sheet.w, pr.anim_sheet.h,
          );
        }
      } else {
        const im = this.images.get(this.baseUrl + pr.file);
        if (im) ctx.drawImage(im, dx, dy);
      }

      if (this.editMode && pr.draggable) {
        const isSel = pr === this.dragProp || pr === this.hoverProp;
        ctx.save();
        ctx.strokeStyle = isSel ? "#ffd059" : "rgba(120, 232, 200, 0.50)";
        ctx.lineWidth = isSel ? 2 : 1;
        ctx.setLineDash(isSel ? [] : [5, 4]);
        ctx.strokeRect(dx + 0.5, dy + 0.5, pr.w - 1, pr.h - 1);
        ctx.restore();
      }
    }
  }

  _getHeroSpriteBox() {
    const p = this.player;
    const scale = this.rt.character_scale || 1.35;
    const drawSize = Math.round(64 * scale);
    // Align bottom of character sprite cleanly to p.y (feet)
    return {
      x: Math.round(p.x - drawSize * 0.5),
      y: Math.round(p.y - drawSize + Math.round(6 * scale)),
      size: drawSize,
    };
  }

  _getHeroFrame() {
    const p = this.player;
    // Row 0 = S, Row 1 = E (Right), Row 2 = N (Climb back), Row 3 = W (Left)
    let row = p.facing >= 0 ? 1 : 3;
    let col = 0;
    if (p.onLadder) {
      row = 2;
      col = Math.floor(p.animTime) % 8;
    } else if (!p.onGround) {
      col = p.vy < 0 ? 1 : 5;
    } else if (Math.abs(p.vx) > 20) {
      col = Math.floor(p.animTime) % 8;
    } else {
      col = 0;
    }
    return { col, row };
  }

  _drawPlayerShadow() {
    const p = this.player;
    // Project downward to nearest solid/platform for jump height ground shadow!
    let groundY = null;
    for (const s of [...(this.rt.solids || []), ...(this.rt.platforms || [])]) {
      if (p.x >= s.x - 4 && p.x <= s.x + s.w + 4 && s.y >= p.y - 2) {
        if (groundY === null || s.y < groundY) groundY = s.y;
      }
    }
    if (groundY === null) return;
    const dist = Math.max(0, groundY - p.y);
    if (dist > 220) return;
    const factor = Math.max(0.32, 1.0 - dist / 240);
    const rx = 16 * factor;
    const ry = 4.5 * factor;
    this.ctx.save();
    this.ctx.fillStyle = `rgba(12, 16, 22, ${(0.38 * factor).toFixed(2)})`;
    this.ctx.beginPath();
    this.ctx.ellipse(p.x, groundY + 1, rx, ry, 0, 0, Math.PI * 2);
    this.ctx.fill();
    this.ctx.restore();
  }

  _drawPlayer(ctx = this.ctx, tintXray = false) {
    const box = this._getHeroSpriteBox();
    const p = this.player;
    const bob = p.onGround && Math.abs(p.vx) <= 20 ? Math.round(Math.sin(this.animClock * 3.2) * 1) : 0;

    if (this.heroSheet) {
      const { col, row } = this._getHeroFrame();
      if (!tintXray) {
        ctx.drawImage(this.heroSheet, col * 64, row * 64, 64, 64, box.x, box.y + bob, box.size, box.size);
      } else {
        // Warm translucent silhouette
        this.heroXrayCanvas.width = box.size;
        this.heroXrayCanvas.height = box.size;
        const hctx = this.heroXrayCtx;
        hctx.imageSmoothingEnabled = false;
        hctx.clearRect(0, 0, box.size, box.size);
        hctx.drawImage(this.heroSheet, col * 64, row * 64, 64, 64, 0, 0, box.size, box.size);
        hctx.globalCompositeOperation = "source-atop";
        hctx.fillStyle = "rgba(255, 224, 152, 0.72)";
        hctx.fillRect(0, 0, box.size, box.size);
        hctx.globalCompositeOperation = "source-over";
        ctx.save();
        ctx.globalAlpha = 0.44;
        ctx.drawImage(this.heroXrayCanvas, box.x, box.y + bob);
        ctx.restore();
      }
    } else {
      ctx.fillStyle = tintXray ? "rgba(255, 220, 148, 0.45)" : "#e85a4f";
      ctx.fillRect(p.x - 10, p.y - 44, 20, 44);
    }
  }

  _drawFrontOccludedXray() {
    const fronts = this.propStates.filter((pr) => pr.layer === "front");
    if (!fronts.length) return;
    const box = this._getHeroSpriteBox();
    // Quick AABB check against front occluders
    const overlaps = fronts.filter(
      (pr) => box.x + box.size > pr.x && box.x < pr.x + pr.w && box.y + box.size > pr.y && box.y < pr.y + pr.h,
    );
    if (!overlaps.length) return;

    const sc = this.xrayScratch;
    sc.width = box.size;
    sc.height = box.size;
    const sctx = this.xrayScratchCtx;
    sctx.imageSmoothingEnabled = false;
    sctx.clearRect(0, 0, box.size, box.size);

    // Paint overlapping front occluder alpha mask into scratch
    for (const pr of overlaps) {
      const im = this.images.get(this.baseUrl + pr.file);
      if (im) sctx.drawImage(im, pr.x - box.x, pr.y - box.y);
    }
    // Keep only hero silhouette where front occluder pixels exist!
    sctx.globalCompositeOperation = "source-in";
    sctx.save();
    sctx.translate(-box.x, -box.y);
    this._drawPlayer(sctx, true);
    sctx.restore();
    sctx.globalCompositeOperation = "source-over";

    this.ctx.drawImage(sc, box.x, box.y);
  }

  _render() {
    const ctx = this.ctx;
    const cw = this.canvas.width;
    const ch = this.canvas.height;
    const W = this.rt.width;
    const H = this.rt.height;
    const vw = cw / this.zoom;
    const vh = ch / this.zoom;

    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = this.rt.backdrop_color || "#18222e";
    ctx.fillRect(0, 0, cw, ch);

    ctx.save();
    ctx.scale(this.zoom, this.zoom);

    // 1. PARALLAX BACKDROP (Sky + Far Mountains + Mid Valley)
    const bgIm = this.images.get(this.baseUrl + this.rt.parallax.bg_file);
    const camMaxX = Math.max(0, W - vw);
    const camMaxY = Math.max(0, H - vh);
    const pFactorX = (this.rt.parallax.bg_parallax_x ?? 0.30) * this.parallaxScale;
    const pFactorY = (this.rt.parallax.bg_parallax_y ?? 0.14) * this.parallaxScale;
    const bgCamX = Math.max(0, Math.min(camMaxX, (this.cam.x - camMaxX * 0.5) * pFactorX + camMaxX * 0.5));
    const bgCamY = Math.max(0, Math.min(camMaxY, (this.cam.y - camMaxY * 0.5) * pFactorY + camMaxY * 0.5));

    if (bgIm) {
      ctx.save();
      ctx.translate(-Math.round(bgCamX), -Math.round(bgCamY));
      ctx.drawImage(bgIm, 0, 0);
      this._drawAnimStrips("bg", 0, 0);
      ctx.restore();
    }

    // 2. MAIN PLAYPLANE (1.0x Camera World)
    ctx.save();
    ctx.translate(-Math.round(this.cam.x), -Math.round(this.cam.y));

    const ppIm = this.images.get(this.baseUrl + this.rt.playplane_file);
    if (ppIm) ctx.drawImage(ppIm, 0, 0);
    this._drawAnimStrips("playplane");

    // 3. BEHIND-PLAYER PROPS (draggable trees w/ sway, camp, lamps, signposts)
    this._drawProps("behind");

    // 4. PLAYER SHADOW, DUST & HERO SPRITE
    this._drawPlayerShadow();
    for (const d of this.dust) {
      ctx.fillStyle = d.color;
      ctx.globalAlpha = Math.max(0, d.life / d.maxLife) * 0.85;
      ctx.fillRect(Math.round(d.x), Math.round(d.y), d.sz, d.sz);
    }
    ctx.globalAlpha = 1;
    this._drawPlayer(ctx, false);

    // 5. FIXED FOREGROUND OCCLUDERS (Bridge railings / Archways) + WARM X-RAY SILHOUETTE!
    this._drawProps("front");
    this._drawFrontOccludedXray();

    // 6. FOREGROUND ATMOSPHERE (Campfire flames, warm lantern blooms, falling petals/fireflies/snow/rain)
    this._drawAnimStrips("fg");

    // 7. DYNAMIC WARM LIGHTS (subtle additive glow)
    if (this.showLights && (this.rt.lights || []).length) {
      ctx.save();
      ctx.globalCompositeOperation = "lighter";
      for (const lg of this.rt.lights) {
        if (lg.on === false) continue;
        const pulse = 0.92 + 0.08 * Math.sin(this.animClock * 3.0 + lg.x * 0.05);
        const rad = (lg.radius || 80) * pulse;
        const grad = ctx.createRadialGradient(lg.x, lg.y, 2, lg.x, lg.y, rad);
        const [r, g, b] = lg.color || [255, 210, 124];
        const alpha = (lg.intensity || 0.25) * 0.45 * pulse;
        grad.addColorStop(0, `rgba(${r},${g},${b},${alpha.toFixed(3)})`);
        grad.addColorStop(1, `rgba(${r},${g},${b},0)`);
        ctx.fillStyle = grad;
        ctx.fillRect(lg.x - rad, lg.y - rad, rad * 2, rad * 2);
      }
      ctx.restore();
    }

    // 8. INTERACT PROMPT FLOATING PILL
    if (this.nearInteract && !this.editMode) {
      const it = this.nearInteract;
      const py = it.y - 42 + Math.sin(this.animClock * 4.5) * 2.5;
      const text = `[F] ${it.action || it.label}`;
      ctx.font = "600 11px system-ui, sans-serif";
      const tw = ctx.measureText(text).width + 14;
      ctx.fillStyle = "rgba(15, 20, 28, 0.86)";
      ctx.strokeStyle = "#f2c66d";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.roundRect(it.x - tw * 0.5, py - 12, tw, 20, 6);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = "#fff5dc";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(text, it.x, py - 2);
    }

    // 9. COLLISION & PLATFORM DEBUG OVERLAY
    if (this.showDebug) {
      for (const s of this.rt.solids || []) {
        ctx.fillStyle = "rgba(64, 232, 136, 0.24)";
        ctx.strokeStyle = "#52ff9a";
        ctx.lineWidth = 1.5;
        ctx.fillRect(s.x, s.y, s.w, s.h);
        ctx.strokeRect(s.x, s.y, s.w, s.h);
      }
      for (const pl of this.rt.platforms || []) {
        ctx.fillStyle = "rgba(255, 208, 76, 0.30)";
        ctx.strokeStyle = "#ffe066";
        ctx.lineWidth = 1.5;
        ctx.fillRect(pl.x, pl.y, pl.w, pl.h || 12);
        ctx.strokeRect(pl.x, pl.y, pl.w, pl.h || 12);
      }
      for (const l of this.rt.ladders || []) {
        ctx.fillStyle = "rgba(86, 224, 255, 0.25)";
        ctx.strokeStyle = "#6ce8ff";
        ctx.lineWidth = 1.5;
        ctx.fillRect(l.x, l.y, l.w, l.h);
        ctx.strokeRect(l.x, l.y, l.w, l.h);
      }
    }

    ctx.restore(); // end 1.0x camera

    // 10. FOREGROUND DEPTH PARALLAX FOLIAGE (1.14x!)
    const fgProps = this.propStates.filter((pr) => pr.layer === "fg_parallax");
    if (fgProps.length) {
      for (const pr of fgProps) {
        const fpx = 1.0 + ((pr.parallax_x || 1.14) - 1.0) * this.parallaxScale;
        const fxCam = (this.cam.x - camMaxX * 0.5) * fpx + camMaxX * 0.5;
        ctx.save();
        ctx.translate(-Math.round(fxCam), -Math.round(this.cam.y));
        const im = this.images.get(this.baseUrl + pr.file);
        if (im) ctx.drawImage(im, pr.x, pr.y);
        ctx.restore();
      }
    }

    ctx.restore(); // end zoom
  }

  destroy() {
    if (this._raf) cancelAnimationFrame(this._raf);
    for (const [t, ev, fn, o] of this._boundEvents) {
      t.removeEventListener(ev, fn, o);
    }
  }
}
