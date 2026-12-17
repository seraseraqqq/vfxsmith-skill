# NB3 Pixel Scene Craft V5.1 — Prompt Templates & Theme Reference

Always execute **one clean pass per image** (no blind cosmetic retries — iterate only when quantitative QC or visual inspection identifies a concrete motion/seam defect). Always attach exact absolute `whitebox/ref2_*.png` or `whitebox/ref_anim_*.png` paths directly.

A complete **V5.1 Living Animated Draggable Scene Pack** uses **5 NB3 Pass Types**:
1. **Pass 1 (`raw/master_full.jpg`)**: Unified global-illumination master painted over `whitebox/ref2_full.png` (`16:9`).
2. **Pass 2 (`raw/base_clean.jpg`)**: Prop-free clean architectural backdrop referencing BOTH `raw/master_full.jpg` AND `whitebox/ref2_base_clean.png` (`16:9`).
3. **Pass 3 (`raw/occ_pass_<k>.jpg`)**: Foreground occluder & draggable component isolation onto `#FF00FF` referencing BOTH `raw/master_full.jpg` AND `whitebox/ref2_occ_pass_<k>.png` (`16:9`).
4. **V5.1 Pass 4A (`raw/anim_water_2x2.jpg`)**: Synchronized `2×2` (4-frame seamless loop) water, waterfall, river, harbor, or lava animation sheet generated from `whitebox/ref_anim_water_2x2.png` at its exact `aspect_hint` (`1:1` for square ROIs).
5. **V5.1 Pass 4B (`raw/anim_props_4f.jpg`)**: Synchronized `4×N` (4-frame seamless loop) animated draggable prop sprite sheet on pure `#FF00FF` generated from `whitebox/ref_anim_props_4f.png` at `1:1` (crackling cauldron fire, flickering lanterns, swaying trees/sakura).

---

## Pass 1 — Unified Master Scene (`raw/master_full.jpg`)

```text
Generate ONE clean 16:9 pixel-art game scene image (one high-craft pass; no follow-up refinement loops).

Reference image (ABSOLUTE STRUCTURAL & PIXEL-GRID LOCK):
<ABSOLUTE_PATH_TO_whitebox/ref2_full.png>

TASK: Paint a studio-grade <2:1 Isometric / 3/4 Top-Down Oblique> pixel-art game scene ("<SCENE_TITLE>" / Theme: <THEME_LABEL>) DIRECTLY over the exact architectural whitebox geometry in the reference image.

STRICT GEOMETRY & PIXEL-GRID LOCK (NON-NEGOTIABLE):
- Maintain 100% pixel-for-pixel alignment with EVERY architectural block, floor slab, intact/broken wall, window, 2F mezzanine overhang, staircase tread, open-spindle railing & spindle gap, pillar, tree, curved shelf, statue, console, brazier, rug, liquid surface, and outer cutaway room border of the reference image.
- Do NOT pan, zoom, rotate, crop, expand, or shift ANY element by even 1 pixel.
- Crisp 2x2 true pixel-art blocks (`672x378` virtual pixel grid rendered sharply on `1344x756` 16:9 — Witchbrook / Sea of Stars / Eastward indie pixel-art mastery; ZERO smooth airbrushing, ZERO painterly HD blur, ZERO mixels).
- Do NOT add extra furniture, stools, chairs, crates, or clutter on open walkable floor aisles — keep all walkways clean and unobstructed for player pathfinding!
- NO characters, NO people, NO pets, NO text, NO UI, NO watermarks.
- CHROMA-KEY SAFETY: ZERO pure `#FF00FF` magenta or hot-pink neon/flowers/glow accents anywhere in the painted scene!

THEME & ART DIRECTION:
- Mood & Lighting: <Insert scene.json art_brief.mood + theme lighting from the 6-Theme table below>
- Scene Details: <Insert scene.json art_brief.details>
- Theme Palette & Surfaces: <Insert matching Theme Palette & Surface Craft from the 6-Theme table below>
- Balustrades & Handrails: Keep EXACT open transparent gaps visible between every vertical baluster/spindle.
- Linework: Clean 1px selective dark outlines around silhouettes and furniture edges; softer mid-tone seams on floor tiles and wood planks.
- **V6.0 Cutaway Zero-Background & Real-World Density Rule** (for `bg_style: "cutaway_clean"`):
  - Keep everything OUTSIDE the cutaway walls, floor slab cross-section, and canal walls 100% flat uniform warm matte cream (`#F2EBDC`) — ZERO fake sky, ZERO clouds, ZERO outer ground! Outdoor greenery appears STRICTLY inside tall curtain glass window panes.
  - Pack realistic lived-in micro-details strictly ON TOP OF furniture surfaces (draped jackets on chair backs, leaning backpacks, glowing brass reading lamps, open laptops, ceramic coffee mugs on saucers, glass croissant pastry cases, canvas totes & open books on planter benches, trailing pothos ivy on open-spindle railings, contrasting honey-oak planks + geometric mosaic tile walkways) while leaving all walkable corridors clean!
```

---

## V2 Pass 2 — Prop-Free Clean Architectural Backdrop (`raw/base_clean.jpg`)

Run once per scene (including upgrading existing V1 painted scenes like `s01`/`s02`) so `extract_nb3_scene.py` produces a seam-locked `out/base_clean.png` (`mode: "nb3_inpaint_seamlocked"`):

```text
Generate ONE clean 16:9 pixel-art prop-free architectural backdrop image in a SINGLE clean pass (no follow-up refinement loops).

Image 1 (PAINTED MASTER SCENE — preserve ALL walls, windows, lighting, floor tiles, wood planks, rugs, stairs, fixed pillars, fixed 2F mezzanine slabs, fixed railings, water/lava, and exact color palette from here):
<ABSOLUTE_PATH_TO_raw/master_full.jpg>

Image 2 (EXACT PROP-FREE ARCHITECTURAL SHELL — defines the EXACT clean geometry with all movable props REMOVED):
<ABSOLUTE_PATH_TO_whitebox/ref2_base_clean.png>

TASK: Create the prop-free clean architectural shell of "<SCENE_TITLE>" (<2:1 Isometric / 3/4 Top-Down Oblique>) by copying Image 1 PIXEL-FOR-PIXEL everywhere architecture exists in Image 2, while cleanly REMOVING these movable props and naturally inpainting the bare floor, rug, stone, wood planks, or wall behind them:
Removed movable props: <COMMA_SEPARATED_LIST_OF_DRAGGABLE_PROPS_FROM_scene_spatial.json>.

STRICT SEAM-LOCK & CLEAN-FLOOR INPAINTING RULES (NON-NEGOTIABLE):
- 100% pixel-for-pixel positional lock to Image 1 AND Image 2. Zero pan, zero zoom, zero crop, zero shift.
- Every architectural surface kept in Image 2 (walls, windows, sunbeams, 2F balcony slab, fixed railings & spindle gaps, staircases, fixed structural pillars, rugs, liquids, cutaway border) MUST stay identical in position, color, and lighting to Image 1!
- Inside EVERY footprint where a movable prop was removed (compare Image 1 vs Image 2): paint ONLY clean, continuous, natural empty floor tiles, stone flagstones, wood planks, rug interior, or bare wall matching Image 1's surrounding tile grid, perspective, and ambient light.
- ZERO ghost silhouettes, ZERO leftover prop contact/drop shadows, ZERO orphaned planters, stray ferns, loose books, cables, or decorative clutter left where props used to stand!
- Crisp 2x2 true pixel-art blocks (`672x378` virtual pixel grid on `1344x756` — ZERO blur, ZERO airbrushing, ZERO mixels).
- NO characters, NO people, NO text, NO UI, NO watermarks, ZERO pure `#FF00FF` magenta accents.
```

---

## V2 Pass 3 — Foreground Occluder & Draggable Component Isolation on `#FF00FF` (`raw/occ_pass_<k>.jpg`)

Run once per pass `k` listed in `whitebox/spatial/scene_spatial.json["occluder_passes"]` (typically 1–3 passes). Extracts BOTH fixed architectural occluders (`occ_*.png`: railings, stair handrails, structural pillars) AND independently mouse-draggable props (`prop_*.png`: trees, curved shelves, tables, statues, crystals, consoles, mushrooms):

```text
Generate ONE clean 16:9 pixel-art foreground & movable component extraction image on a 100% pure solid `#FF00FF` chroma-key magenta background in a SINGLE clean pass (no follow-up loops).

Image 1 (PAINTED SOURCE SCENE — copy pixels, colors, lighting, and pixel-art detail directly from here):
<ABSOLUTE_PATH_TO_raw/master_full.jpg>

Image 2 (EXACT OBJECT SELECTION MASK — defines WHICH foreground/draggable objects to isolate and their EXACT pixel coordinates):
<ABSOLUTE_PATH_TO_whitebox/ref2_occ_pass_<k>.png>

TASK: Isolate ONLY the objects present in Image 2 (<LIST_THE_OBJECTS_IN_PASS_k>) by copying their EXACT painted pixel art from Image 1 at the EXACT SAME pixel coordinates onto a 100% flat, uniform, solid `#FF00FF` bright magenta background.

STRICT REQUIREMENTS:
- Pixel-for-pixel positional lock: Every isolated object MUST stay at the EXACT same (x, y) pixel position and scale as in Image 1 and Image 2. Zero shifting, zero zooming, zero cropping.
- Copy the EXACT painted colors, sunlit/lantern shading, outer organic leaves/vines/crystal facets/perched details, and crisp 1px dark outlines from Image 1.
- CRITICAL FOR RAILINGS / STAIR HANDRAILS: Fill EVERY open gap between vertical railing spindles/balusters with pure solid `#FF00FF` magenta! Do NOT leave floor planks, walls, or stair steps inside the gaps between spindles!
- Everything NOT shown in Image 2 (walls, floors, stair treads, rugs, floor drop shadows, water/lava, cutaway backdrop, and other props) MUST be 100% pure solid `#FF00FF` magenta (`RGB 255, 0, 255`).
- Crisp 2x2 true pixel-art blocks matching Image 1, ZERO soft floor drop shadows, ZERO pink anti-aliasing halos, ZERO gradient or textured background, ZERO text or labels.
```

---

## V5.1 Pass 4A — Synchronized 2×2 Looping Water / Waterfall / Liquid Sheet (`raw/anim_water_2x2.jpg`)

First run `build_anim_guide.py <scene_dir>` to produce an **EXACT aspect-matched** (`1:1` / `4:3` / `3:4` / `16:9`) `whitebox/ref_anim_water_2x2.png` with directional foam-surge phase cues. Request the EXACT `aspect_hint` printed by `build_anim_guide.py` (usually `1:1`)!

```text
Generate ONE crisp <ASPECT_HINT, e.g. 1:1> 2x2 pixel-art looping animation sprite sheet (4 equal quadrants separated by a thin dark cross divider, matching the exact layout of the reference image).

Reference image (EXACT 2x2 LAYOUT, STATIC TERRAIN LOCK & 4-STEP FLOW PHASE GUIDE):
<ABSOLUTE_PATH_TO_whitebox/ref_anim_water_2x2.png>

TASK: Transform this 2x2 phase-seeded reference grid into a seamless 4-frame looping pixel-art water & waterfall animation sheet for "<SCENE_TITLE>" (reading order: Top-Left = Frame 1 -> Top-Right = Frame 2 -> Bottom-Left = Frame 3 -> Bottom-Right = Frame 4 -> loops smoothly back to Frame 1).

STRICT STATIC-WORLD LOCK (NON-NEGOTIABLE):
- EVERY stone cliff brick, grass blade, wildflower, dirt path, wooden staircase, arched wooden bridge, railing spindle, plank dock, and shadow outside the water MUST stay 100% PIXEL-FOR-PIXEL IDENTICAL in position, scale, and color across ALL 4 quadrants! Zero camera pan, zero zoom, zero crop, zero aspect stretch!
- Maintain the exact crisp retro 16-bit/32-bit true pixel-art style, palette, and 1px selective linework of the reference image (Sea of Stars / Eastward / Stardew Valley hand-animated pixel water; ZERO smooth AI blur, ZERO painterly haze, ZERO brightness/exposure flicker between frames!).

DIRECTIONAL 4-FRAME CYCLIC LIQUID CHOREOGRAPHY:
- WATERFALLS: Paint crisp, hand-animated pixel-art vertical white foam streaks, plunging turquoise water ribbons, and billowing white pixel splash clouds at the base of EVERY waterfall. Follow the exact downward foam-surge progression across all 4 panels:
  - Frame 1 (Top-Left, Phase 0/4): Bright white foam surges crest at the top waterfall lip; compact splash foam churns at the base.
  - Frame 2 (Top-Right, Phase 1/4): Those foam surges plunge 1/4 of the way down the cliff face; splash clouds burst slightly outward & rise 2px in crisp pixel mist.
  - Frame 3 (Bottom-Left, Phase 2/4): The foam surges plunge halfway down the waterfall face; frothy white spray bubbles roll outward across the plunge pool.
  - Frame 4 (Bottom-Right, Phase 3/4): The foam surges crash into the lower splash pool while a fresh white foam crest forms at the top lip — looping seamlessly back into Frame 1!
- POOLS & RIVERS: Animate crisp 1px/2px sparkling pale-cyan and white pixel wave glints gently gliding downstream toward each waterfall lip across Frames 1 -> 2 -> 3 -> 4 with constant average water brightness (ZERO strobe!).
- Keep the thin dark cross divider cleanly centered between the 4 quadrants. NO text, NO numbers, NO UI labels, NO characters.
```

---

## V5.1 Pass 4B — Synchronized 4×N Animated Draggable Props Sheet on `#FF00FF` (`raw/anim_props_4f.jpg`)

Run after `build_anim_guide.py <scene_dir>` creates `whitebox/ref_anim_props_4f.png` (exact `1:1` square grid on pure `#FF00FF`, 4 horizontal frames per row × N animated props).

```text
Generate ONE crisp <ASPECT_HINT, e.g. 1:1> pixel-art animated prop sprite sheet on a 100% flat, uniform, solid `#FF00FF` bright chroma-key magenta background (exact 4-column x <N>-row grid matching the reference image).

Reference image (EXACT 4-COLUMN x <N>-ROW GRID, PROP SILHOUETTES & FOOT ANCHORS):
<ABSOLUTE_PATH_TO_whitebox/ref_anim_props_4f.png>

TASK: Animate each row across its 4 horizontal columns (Column 1 = Frame 1 -> Column 2 = Frame 2 -> Column 3 = Frame 3 -> Column 4 = Frame 4 -> seamless cyclic loop back to Column 1) while keeping every prop's base/trunk/foot anchored at the EXACT SAME pixel coordinates in every column!

ROW-BY-ROW SEAMLESS 4-FRAME ANIMATION SPEC:
<LIST EACH ROW EXPLICITLY, e.g.:
- Row 1 (Campfire Cauldron): Keep the stone fire-ring & iron pot rock-static; animate lively flickering orange/yellow/white pixel campfire tongues underneath, bubbling golden stew inside the pot, and tiny rising crisp grey-white pixel steam wisps looping cleanly across Frames 1-4!
- Row 2 (Stone Trail Lantern): Keep the stone pillar & metal cap rock-static; animate a warm flickering golden-white candle flame inside the lantern glass with subtle pulsing 1px amber glow across Frames 1-4!
- Row 3 (Emerald Oak Tree): Keep the brown tree trunk & roots 100% static; animate gentle breeze-rustling pixel leaf clusters along the outer crown & top highlights (subtle 1-2px organic wave, Frame 1 neutral -> Frame 2 sway right -> Frame 3 neutral -> Frame 4 sway left) with zero detached junk!
- Row 4 (Cherry Blossom Sakura Tree): Keep the dark trunk & roots 100% static; animate gentle wind-swaying blush-cream blossom clusters cleanly cut against pure `#FF00FF` (clean up any stray blue/green rim pixels into pure cherry petals or `#FF00FF`)!>

STRICT PIXEL-ART & CHROMA-KEY HYGIENE (NON-NEGOTIABLE):
- 100% flat uniform solid `#FF00FF` (RGB 255, 0, 255) background everywhere outside the sprites — ZERO magenta/pink anti-aliasing fringes, ZERO shadows on the magenta backdrop, ZERO grid lines, ZERO text or labels!
- Every column cell MUST keep identical scale, identical pixel density, and identical base-foot position so the prop NEVER jumps or drifts when played in-game or dragged by the player.
- Crisp true pixel-art clusters matching the exact palette and lighting of the reference image (ZERO soft airbrush glow halos!).
```

---

## 6-Theme Palette & Material Reference Table

Use these curated art-direction parameters for Pass 1 & Pass 2 across all 6 themes of the 30-scene V2 pack:

| Theme (`scene.json["theme"]`) | Label & Scenes | Whitebox `MATERIALS` Keys | Pixel Palette & Surface Craft | Lighting Direction | `#FF00FF` Chroma-Key Guard |
|---|---|---|---|---|---|
| **`normal`** | 日常奇幻 (`s01–s06`: Library, Tavern, Alchemist Tower, Canal Market, Bamboo Tea Inn, Blacksmith Yard) | `floor_tile`, `floor_wood`, `floor_stone`, `floor_mezz`, `floor_rug`, `wall_cream`, `wall_timber`, `rail_teal`, `rail_wood`, `foliage_light/mid/dark`, `water_shallow`, `barrel` | Warm honey oak, sunlit cream plaster, stone cobbles, woven rugs, teal/lacquer railings, lush green foliage, sparkling turquoise canals & koi ponds | Golden morning sunbeams through arched windows or warm candle/hearth/forge lantern glow with cozy under-balcony shade | Avoid hot-pink flowers, banners, or cloth trims |
| **`ruins`** | 断壁残垣 (`s07–s11`: Ruined Abbey, Sunken Aqueduct, Shattered Watchtower, Desert Sand Temple, Mine Chasm Bridge) | `wall_ruin`, `moss_stone`, `sand_floor`, `sandstone`, `wood_plank_old`, `water_shallow`, `basalt_dark`, `cushion` | Cracked mossy limestone, jagged breached masonry, creeping emerald ivy, sun-bleached desert sandstone & rippled amber sand drifts, weathered splinters | Golden-dappled breaks through ruined walls, bright sunlit desert glare, or moody campfire/oil-lantern pools over dark chasms | Avoid magenta blossoms or pink moss highlights |
| **`dark`** | 黑暗哥特 (`s12–s16`: Crimson Cathedral, Bone Crypt, Swamp Witch Hut, Obsidian Cellblock, Moonlit Graveyard) | `wall_gothic`, `floor_obsidian`, `carpet_crimson`, `bone_ivory`, `iron_cage`, `rail_iron`, `swamp_water`, `swamp_glow` | Deep obsidian & indigo-slate stone, plush blood-crimson velvet, carved ivory bones, rusted wrought-iron cages & spear fences, murky emerald bog | Dramatic cold moonlight shafts through lancet/barred windows contrasted with eerie emerald soulfire or warm iron torch braziers | **CRITICAL**: Keep crimson velvet deep dark burgundy-red; ZERO hot-pink/magenta fire or mist |
| **`sacred`** | 神圣圣域 (`s17–s21`: Sun Sanctuary, Floating Sky Shrine, World-Tree Glade, Celestial Observatory, Paladin Reliquary) | `marble_white`, `marble_gold`, `sky_bridge`, `crystal_cyan`, `crystal_gold`, `sacred_foliage`, `floor_grass` | Polished veined alabaster marble, gilded antique gold balustrades & mosaics, luminous sapphire/cyan crystals, golden-emerald foliage, navy zodiac floors | Radiant sacred sunbeams, bright sunlit cloud glow, enchanted spring glade shimmer, or starry celestial dome light | Keep stained glass strictly cobalt, gold, turquoise, emerald & amber — ZERO pink/magenta glass |
| **`scifi`** | 科幻赛博 (`s22–s26`: Cyberpunk Neon Alley, Starship Bridge, Bio-Lab Cryo Bay, Orbital Hangar, Solarpunk Eco-Dome) | `metal_deck`, `wall_scifi`, `glass_cyber`, `neon_cyan`, `neon_amber`, `console_dark`, `cryo_green`, `concrete_wet` | Brushed titanium & steel grating, clean white modular lab ceramics, wet specular asphalt, electric-cyan (`#38E8F5`) & amber (`#F5A638`) signage, bio-emerald cryo tanks | Sleek floodlights, glowing cyan holo-tables, emerald stasis cylinders, or rain-slicked midnight cyan/amber neon reflections | **CRITICAL**: ZERO pink/magenta/purple-magenta cyberpunk neon! Use ONLY cyan, teal, amber, orange & emerald |
| **`elemental`** | 元素奇观 (`s27–s30`: Volcanic Magma Forge, Frozen Ice Palace, Clockwork Gear Tower, Mushroom Underdark Grotto) | `lava_glow`, `basalt_dark`, `ice_floor`, `ice_crystal`, `brass_gear`, `mushroom_cap`, `mushroom_stem`, `water_deep` | Hexagonal volcanic basalt + molten orange-gold magma; reflective glacier ice + pale-cyan facets; riveted copper/brass clockwork; dark cavern + spotted glowing mushrooms | Dramatic elemental glow — upward lava radiance, polar aurora crystal highlights, warm gaslight brass reflections, or deep cavern bioluminescence | ZERO magenta crystals, mushroom gills, or spore glow (use cyan, mint-emerald, gold & magma-orange) |

---

## Batch Scene Workflow Commands

### 1. Generate Whitebox & Reference Passes from `scene.json`

```bash
python3 skills/pixel-scene-craft/tools/build_scene_whitebox.py pixel-scenes/<scene_id>/scene.json
python3 skills/pixel-scene-craft/tools/extract_nb3_scene.py pixel-scenes/<scene_id> --whitebox-preview
python3 skills/pixel-scene-craft/tools/qc_scene.py pixel-scenes/<scene_id>
```

### 2. Extract, Animate, and Enforce Strict Static-vs-GIF Separation

After painting `raw/master_full.jpg`, `raw/base_clean.jpg`, and `raw/occ_pass_*.jpg` with your image-generation model (e.g. Nano Banana 3 / Gemini image generation):

```bash
python3 skills/pixel-scene-craft/tools/extract_nb3_scene.py pixel-scenes/<scene_id>
python3 skills/pixel-scene-craft/tools/animate_scene_v6.py pixel-scenes/<scene_id>
python3 skills/pixel-scene-craft/tools/upgrade_scene_static_vs_gif.py --scene pixel-scenes/<scene_id>
python3 skills/pixel-scene-craft/tools/verify_scene_gifs.py --scene pixel-scenes/<scene_id>
```
