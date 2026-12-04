# Organization base releases

Use `bases/<immutable-release-key>/request.json` and a local `.lua` converter export.
See the [submission guide](../README.md#base-maps) and [example](../examples/base-request.json).
GitHub merge and in-game Level Settings approval are both required. Uploaded Lua is parsed as data and never executed.

## Optional base object textures

Upload the map and its textures together in **one base release folder and PR**.
In game, use the same release key and PR link in **Level Settings > Skins & Base**.
There is no second shader request or donation-point charge for these materials.
The base's normal level, paid-level and management approval requirements apply.

Example folder:

```text
bases/example-base-v2/
  request.json
  base.lua
  wall.png
```

Example `request.json` (replace the organization, PR number and target texture):

```json
{
  "organization": "Example Gang",
  "github": "https://github.com/InfinityPR/SAFG-World/pull/123",
  "level": 2,
  "map": "base.lua",
  "materials": [
    {"objects": [1, 3], "texture": "exact_original_texture_name", "image": "wall.png"}
  ]
}
```

`objects` contains **1-based row numbers in the exported `local objects` table**,
not GTA model IDs or editor object IDs. For example, `[1, 3]` targets only the first
and third placed objects. Every listed object must contain that original texture;
staff should verify names and appearance in MTA before approving. Use MTA's
`engineGetModelTextureNames(modelID)` in a local development resource to inspect
the model's exact texture names. A wrong name produces no visible replacement.
Wildcards and global/world-object bindings are not supported.

Limits per base:

- Up to 8 distinct PNG/DDS images, each at most 512 x 512 pixels and 512 KiB.
- At most 4 MiB of image files in total, separately from the level's Lua map limit.
- Up to 32 material entries and 256 distinct object-row/texture assignments.
- Use plain filenames in the release folder, with lowercase `.png` or `.dds`.
- No uploaded `.fx` or runtime shader scripts. The built-in texture replacement
  preserves object geometry and uses the model's normal lighting and transparency.

Existing map-only releases need no changes. To add or revise materials on an
already merged base, submit a **new release key**, including the complete map and
images, then request that new key in game. Never modify a merged release in place.
The publisher verifies the exact reviewed map and image bytes. Materials become
active together with the approved base and are removed with it.

Textures download on demand near streamed-in base objects, are shared across
matching objects, and release their GPU resources when no longer used. Clients
are limited to 32 live image/shader pairs and 1,024 bindings; excess materials
wait for capacity. A failed download or shader leaves the original material visible.
