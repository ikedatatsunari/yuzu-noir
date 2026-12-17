"""Blender test fixture: independent meshes, multiple materials, reflected transform."""
import bpy,sys
from pathlib import Path
bpy.ops.wm.read_factory_settings(use_empty=True)
for name,color,loc,scale in [('unknown_head',(.8,.1,.03,1),(0,0,1.4),(.5,.6,.5)),('unknown_body',(.02,.65,.17,1),(.1,0,.4),(-.6,.4,.4))]:
    bpy.ops.mesh.primitive_cube_add(size=1,location=loc)
    o=bpy.context.object;o.name=name;o.scale=scale
    m=bpy.data.materials.new(name+'-material');m.diffuse_color=color;m.use_nodes=True
    m.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=color
    o.data.materials.append(m)
# Embed a small asymmetric image (Blender bottom-up rows) in a third material.
bpy.ops.mesh.primitive_uv_sphere_add(segments=8,ring_count=4,radius=.25,location=(.7,0,.5))
o=bpy.context.object;o.name='unknown_prop';m=bpy.data.materials.new('fixture-image');m.use_nodes=True
img=bpy.data.images.new('fixture-pixels',width=2,height=2,alpha=False)
img.pixels[:]=[1,0,0,1,0,1,0,1,0,0,1,1,1,1,0,1];img.pack()
node=m.node_tree.nodes.new('ShaderNodeTexImage');node.image=img
m.node_tree.links.new(node.outputs['Color'],m.node_tree.nodes.get('Principled BSDF').inputs['Base Color']);o.data.materials.append(m)
bpy.ops.export_scene.gltf(filepath=str(Path(sys.argv[sys.argv.index('--')+1]).resolve()),export_format='GLB')
