"""Read the synthetic GLB and extract Blender's evaluated positions at rest/mid/end."""
import bpy,sys,json,numpy as np
from pathlib import Path
src,out=map(Path,sys.argv[sys.argv.index('--')+1:])
bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(src.resolve()))
scene=bpy.context.scene;arm=next(o for o in scene.objects if o.type=='ARMATURE');obj=next(o for o in scene.objects if o.type=='MESH' and o.visible_get())
def points():
    eo=obj.evaluated_get(bpy.context.evaluated_depsgraph_get());m=eo.to_mesh();m.calc_loop_triangles()
    p=[]
    for tri in m.loop_triangles:
        for k in tri.vertices:
            v=eo.matrix_world@m.vertices[k].co;p.append([v.x,v.z,-v.y])
    eo.to_mesh_clear();return np.asarray(p)
arm.data.pose_position='REST';bpy.context.view_layer.update();rest=points();lo=rest.min(0);hi=rest.max(0);center=(lo+hi)/2;height=hi[1]-lo[1]
arm.data.pose_position='POSE';start,end=arm.animation_data.action.frame_range;frames=[]
for t in (0,.25,.5,.75,1):
 f=start+(end-start)*t;scene.frame_set(int(f),subframe=f-int(f));frames.append(((points()-center)/height).tolist())
out.write_text(json.dumps({'duration':(end-start)/scene.render.fps,'positions':frames}))
