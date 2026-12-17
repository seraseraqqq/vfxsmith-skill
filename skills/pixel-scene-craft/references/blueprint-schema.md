# `scene.json` Blueprint Schema Reference

## Coordinate System
- World axes `(wx, wy, wz)`:
  - `wy`: Vertical UP (`wy = 0` is Ground Floor 0 surface; `wy = floor1.y` is 2F Mezzanine surface).
  - **`iso` (2:1 Isometric)**:
    - `sx = ox + (wx - wz) * scale`
    - `sy = oy + (wx + wz) * 0.5 * scale - wy * scale`
    - Camera looks from `(+wx, +wy, +wz)` toward origin; orthographic depth = `wx + wz + wy`.
  - **`topdown` (3/4 Oblique, 3-4-5 orthonormal)**:
    - `sx = ox + wx * scale`
    - `sy = oy + wz * 0.60 * scale - wy * 0.80 * scale`
    - Camera looks from `(0, +wy, +wz)` toward back wall `wz = 0`; depth = `wz * 0.80 + wy * 0.60`.

## Top-Level Fields
- `id`: Slug identifier (ASCII lowercase + underscores)
- `title`: Human-readable scene title
- `projection`: `"iso"` | `"topdown"`
- `grid`: `[672, 378]` (recommended native 2× match for NB3 `1344×756` 16:9) or `[352, 198]`
- `mode`: `"single"` (default) | `"tiled_2x2"`
- `origin`: `[ox, oy]` screen position of world `(0, 0, 0)`
- `scale`: World units to virtual pixels (`~1.91–2.0` at `672×378` so `studio_64` fits 1:1!)
- `bg_rgb`: `[R, G, B]` cutaway backdrop color outside the room
- `character_archetype`: `"studio_64"` | `"cozy_48"` | `"chibi_32"`
- `player_radius`: Collision inflation radius in world units (`3.2–7.0` depending on world scale)
- `wall_margin`: Outer perimeter erosion margin in world units
- `spawn`: `{ "floor": 1, "wx": ..., "wz": ..., "dir": "S" }`

## `floors[]`
Each floor defines:
- `id`: `0` (1F), `1` (2F), etc.
- `y`: Elevation height of top walkable surface (`wy`)
- `thickness`: Visible slab fascia depth below `y`
- `rects`: List of `[wx0, wz0, wx1, wz1]` floor slabs (automatically unioned with zero internal seam!)
- `cutouts`: Optional list of `[wx0, wz0, wx1, wz1]` openings
- `overhang_occluder`: `true` on Floor 1 exports `layers/mezzanine_f1.png` so Floor 0 players walk underneath cleanly
- `rugs`: Optional decorative inlays `[{ "rect": [x0, z0, x1, z1], "material": "floor_rug" }]`

## `walls[]`
- `box`: `[x0, y0, z0, x1, y1, z1]`
- `windows`: Optional arched or rectangular mullioned cutouts `[{ "u0", "u1", "y0", "y1", "arch": true, "mullions": [cols, rows] }]`

## `stairs[]`
- `from_floor`, `to_floor`: Connected floor IDs (`0` -> `1`)
- `rect`: `[wx0, wz0, wx1, wz1]`
- `ascend_axis`: `"-z"` | `"+z"` | `"-x"` | `"+x"` (direction moving UP from `from_floor` to `to_floor`)
- `steps`: Integer step count (`10–12` recommended)
- `far_rail`: `false` or `{ "height", "material" }` (part of non-occluding stair backdrop)
- `near_rail`: `{ "id": "stair_near_rail", "height", "thickness", "material", "occluder": true, "xray": true }`

## `props[]`
Supported `kind` values:
- `box` / `pillar`: `{ "footprint": [x0, z0, x1, z1], "height": h }`
- `shelf`: Straight bookcase with horizontal tier bays `{ "footprint": [...], "height": h, "tiers": 3 }`
- `curved_shelf`: Segmented 3D arc bookcase `{ "center": [cx, cz], "r_inner", "r_outer", "deg0", "deg1", "segments": 4, "height": h, "tiers": 3 }` (automatically stays grouped in ONE magenta pass while sorting per-segment!)
- `railing`: Open-spindle balustrade `{ "p0": [x0, z0], "p1": [x1, z1], "height": h, "thickness": t, "spindle_step": s }`
- `curved_rail`: Segmented curved open-spindle balustrade `{ "center": [cx, cz], "radius": r, "deg0", "deg1", "segments": 5, "height": h }`
- `tree`: Planter + tapered trunk + multi-lobe organic foliage `{ "pos": [cx, cz], "planter_r", "planter_h", "collider_r", "trunk_h", "trunk_r", "crown_r" }`

## Packing Hygiene Tips
- Keep 2F railings (`kind: "railing"`) cleanly non-overlapping with 1F props when possible; `pack_occluder_passes` groups all Floor 1 railings into one unified pass and graph-colors everything into the minimum number of `#FF00FF` passes (target: **2 passes**!).
- Props completely tucked underneath an opaque 2F mezzanine slab can set `"occluder": false` to save an unnecessary extra pass.
