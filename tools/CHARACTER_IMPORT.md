# YUZU NOIR — offline character import (v0.46 candidate)

The game engine consumes a version-1 Cast Pack, independently from rule-seat IDs.
A source GLB/glTF is converted locally using Blender 4.x. This path requires no
3D-generation API or cloud upload.

1. Export a GLB from Blender / your 3D tool, keeping textures embedded.
2. Convert using:
   `blender -b --factory-startup --python-exit-code 1 --python tools/import_character_blender.py -- character.glb asset.json --groups groups.json --tile 1024`
3. Put the resulting JSON object into `assets` of the cast pack under a unique key.
   Each of the three roster entries has `id`, `name`, `model`, optional
   `profile` (standard/mischievous/expressive/reserved), `position`, `scale`,
   `yaw`, `dialogue`, and `blink` preference. Model keys may be reused.
4. Embed into a separate output:
   `python tools/embed_cast.py built.html cast.json custom.html`
   Invalid packs are rejected; an existing output is never overwritten.

## Group mapping

Group mapping keys are Blender object names. Values are semantic group strings
(head/body/armL/armR/legL/legR/leaf/prop/propLeaf/bundle/static), or objects containing
group and optional pivot in normalized game coordinates.
For example: `{"Head":"head","RightArm":{"group":"armR","pivot":[0.22,-0.1,0]}}`.
Unknown object names are static by default. Adjust pivots and seat scale as required.
The converter preserves position relationships and normalizes total height to 1.
The coordinate mapping is Blender (x,y,z) to engine (x,z,-y).

## Limits and open work

- Mesh triangles, normals, UVs and three aligned atlases (base color, tangent normal, metallic/roughness) are exported. Packed MR uses green=roughness, blue=metallic, with glTF scalar factors applied. The GPU high-quality shader uses both; economy/CPU use simple average roughness/metallic approximations (CPU does not shade metallic per pixel).
- 64 mesh objects, 16 materials, 200,000 expanded triangle vertices per model.
- More than 12 engine joints use CPU deformation. Imported armature/animation clips
  are currently NOT transferred. Arbitrary weighted rigs, morph targets, material
  layers, transparency, occlusion/emission maps and animated glTF nodes need
  a separate importer stage. Bake or simplify complex shader graphs and repeating UVs.
- Validated file data is not a substitute for visual, rig, and performance acceptance.
- Generated and third-party models must be licensed before commercial publication.

## Repeatable local regression

`python tools/test_import_pipeline.py built.html [other.glb ...]`

The test generates an original fixture in Blender, converts it and optionally other
models, tests normalized vertices, normals, UVs, reflected winding, PNG CRC and
color orientation, packed MR factors and normal strength, then validates and embeds the resulting cast pack.
No actual browser frame or FPS is measured by this test.
