"""Offline Blender 4.x glTF/GLB -> NOIR Cast asset.
blender -b --factory-startup --python tools/import_character_blender.py -- model.glb asset.json [--groups groups.json]
Bakes the current mesh pose, not the source skeleton/animation. Each material receives aligned base-color, tangent normal and packed MR atlas tiles;
unsupported shader graphs and UV wrapping are rejected.
"""
import argparse,base64,json,math,struct,sys,zlib
from pathlib import Path
import bpy
import numpy as np

def args():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--groups',type=Path);p.add_argument('--skin',action='store_true',help='export one armature and sampled active timeline');p.add_argument('--clip',choices=['idle','draw','react','win','loss'],default='idle');p.add_argument('--clip-start',type=float);p.add_argument('--clip-end',type=float);p.add_argument('--fps',type=int,choices=[15,24,30,60],default=30);p.add_argument('--tile',type=int,choices=[256,512,1024],default=512)
    return p.parse_args(sys.argv[sys.argv.index('--')+1:])

def png(rgb):
    h,w,c=rgb.shape
    def chunk(k,v):return struct.pack('>I',len(v))+k+v+struct.pack('>I',zlib.crc32(k+v)&0xffffffff)
    raw=b''.join(b'\0'+row.tobytes() for row in rgb)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>2I5B',w,h,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw,8))+chunk(b'IEND',b'')

def srgb(rgb):
    a=np.clip(rgb,0,1)
    return np.where(a<=.0031308,12.92*a,1.055*np.power(a,1/2.4)-.055)

def sample_image(image,size,color=False):
    w,h=image.size[:]
    if not w or not h:raise ValueError(f'Image unavailable: {image.name}')
    if w*h>16777216:raise ValueError('Texture exceeds 4096x4096 pixel budget; downscale first')
    pix=np.empty(w*h*4,dtype=np.float32);image.pixels.foreach_get(pix);pix=pix.reshape(h,w,4)
    ix=np.rint(np.linspace(0,w-1,size)).astype(int);iy=np.rint(np.linspace(h-1,0,size)).astype(int)
    out=pix[iy[:,None],ix[None,:],:3]
    if color and (image.is_float or image.colorspace_settings.name not in ('sRGB','sRGB - Texture')):out=srgb(out)
    return out

def scalar(socket,size,depth=0):
    # glTF importer creates Separate Color and optionally Math MULTIPLY for MR factors.
    if depth>5:raise ValueError('Material graph too deep; bake first')
    if not socket.is_linked:return np.full((size,size),float(socket.default_value),np.float32),False
    link=socket.links[0];src=link.from_node
    if src.type in ('SEPARATE_COLOR','SEPRGB'):
        inp=src.inputs[0]
        if not inp.is_linked:raise ValueError('Unlinked material channel')
        image=inp.links[0].from_node
        chan={'Red':0,'Green':1,'Blue':2,'R':0,'G':1,'B':2}.get(link.from_socket.name)
        if image.type!='TEX_IMAGE' or not image.image or chan is None:raise ValueError('Unsupported packed material channel')
        return sample_image(image.image,size)[:,:,chan],True
    if src.type=='MATH' and src.operation=='MULTIPLY':
        a,ta=scalar(src.inputs[0],size,depth+1);b,tb=scalar(src.inputs[1],size,depth+1)
        return a*b,ta or tb
    if src.type=='TEX_IMAGE' and src.image:
        # Blender RGB-to-value conversion; glTF packed MR normally uses separate channels.
        return sample_image(src.image,size)@np.array([.2126,.7152,.0722],np.float32),True
    raise ValueError('Unsupported roughness/metallic graph; bake to direct image channels first')

def material_tile(mat,size,warnings):
    rgb=np.array([.65,.65,.65],dtype=np.float32);image=None;node=None
    rough=np.full((size,size),.72,np.float32);metal=np.zeros((size,size),np.float32)
    normal=np.broadcast_to(np.array([.5,.5,1.],np.float32),(size,size,3)).copy();mapped=False
    if mat:
        rgb=np.array(mat.diffuse_color[:3],dtype=np.float32)
        if mat.use_nodes:
            node=next((n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED'),None)
            if node:
                base=node.inputs['Base Color'];rgb=np.array(base.default_value[:3],dtype=np.float32)
                if base.is_linked:
                    src=base.links[0].from_node
                    if src.type=='TEX_IMAGE' and src.image:image=src.image
                    else:raise ValueError(f'{mat.name}: unsupported base-color node graph; bake to image first')
                if node.inputs['Alpha'].is_linked or node.inputs['Alpha'].default_value<.999:warnings.add(f'{mat.name}: alpha not preserved')
                rough,tr=scalar(node.inputs['Roughness'],size);metal,tm=scalar(node.inputs['Metallic'],size);mapped=tr or tm
                ns=node.inputs['Normal']
                if ns.is_linked:
                    nm=ns.links[0].from_node
                    if nm.type!='NORMAL_MAP' or nm.space!='TANGENT' or not nm.inputs['Color'].is_linked or nm.inputs['Strength'].is_linked:raise ValueError(f'{mat.name}: unsupported normal graph')
                    tex=nm.inputs['Color'].links[0].from_node
                    if tex.type!='TEX_IMAGE' or not tex.image:raise ValueError(f'{mat.name}: normal map must use an image')
                    raw=sample_image(tex.image,size)*2-1
                    raw[:,:,:2]*=float(nm.inputs['Strength'].default_value)
                    length=np.linalg.norm(raw,axis=2,keepdims=True)
                    normal=np.where(length>1e-8,raw/np.maximum(length,1e-8),np.array([0,0,1],np.float32))*.5+.5;mapped=True
    def asbyte(x):return np.rint(np.clip(x,0,1)*255).astype(np.uint8)
    if image:color=asbyte(sample_image(image,size,True))
    else:color=np.broadcast_to(asbyte(srgb(rgb)),(size,size,3)).copy()
    mr=np.stack([np.ones_like(rough),rough,metal],axis=2)
    return color,asbyte(normal),asbyte(mr),bool(image) or mapped,float(np.clip(rough,0,1).mean()),float(np.clip(metal,0,1).mean())

def xyz(v):return np.array([v.x,v.z,-v.y],dtype=np.float64)

def main():
    a=args()
    if a.source.suffix.lower() not in ('.glb','.gltf'):raise ValueError('Expected GLB or glTF')
    if a.output.exists() or a.source.resolve()==a.output.resolve():raise ValueError('Choose a new output file')
    config=json.loads(a.groups.read_text()) if a.groups else {}
    if not isinstance(config,dict):raise ValueError('Groups mapping must be an object')
    valid_groups={'head','body','leaf','prop','propLeaf','bundle','armL','armR','legL','legR','static'}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(a.source.resolve()))
    objects=sorted([o for o in bpy.context.scene.objects if o.type=='MESH' and o.visible_get()],key=lambda o:o.name)
    if not 1<=len(objects)<=64:raise ValueError('Mesh-object count must be 1..64; merge/split in Blender first')
    if set(config)-{o.name for o in objects}:raise ValueError('Unknown object in groups mapping')
    scene=bpy.context.scene;armatures=[o for o in scene.objects if o.type=='ARMATURE']
    arm=None;boneids={};weightrows=[]
    if a.skin:
        if len(armatures)!=1:raise ValueError('Skinned import requires exactly one armature')
        arm=armatures[0]
        if len(arm.data.bones)>63:raise ValueError('Maximum 63 imported bones plus identity joint')
        boneids={b.name:i+1 for i,b in enumerate(arm.data.bones)}
        arm.data.pose_position='REST';bpy.context.view_layer.update()
        bindworld=arm.matrix_world.copy()
    deps=bpy.context.evaluated_depsgraph_get();records=[];materials=[];warnings=set();count=0
    for o in objects:
        eo=o.evaluated_get(deps);mesh=eo.to_mesh()
        try:
            mesh.calc_loop_triangles();world=eo.matrix_world;normalmat=world.to_3x3().inverted_safe().transposed();flip=world.to_3x3().determinant()<0
            if not len(mesh.loop_triangles):continue
            count+=len(mesh.loop_triangles)*3
            if count>200000:raise ValueError('Vertex budget exceeded: decimate mesh first')
            uv=mesh.uv_layers.active
            rows=[];matids=[]
            skinned=arm is not None and any(m.type=='ARMATURE' and m.object==arm for m in o.modifiers)
            if skinned and len(mesh.vertices)!=len(o.data.vertices):raise ValueError('Apply topology-changing modifiers before skin import')
            groups={g.index:boneids.get(g.name,0) for g in o.vertex_groups}
            for tri in mesh.loop_triangles:
                mat=mesh.materials[tri.material_index] if tri.material_index<len(mesh.materials) else None
                if mat not in materials:materials.append(mat)
                if len(materials)>16:raise ValueError('More than 16 materials; consolidate or bake first')
                order=(0,2,1) if flip else (0,1,2)
                for j in order:
                    vi,li=tri.vertices[j],tri.loops[j];v=xyz(world@mesh.vertices[vi].co);n=xyz(normalmat@mesh.corner_normals[li].vector)
                    length=np.linalg.norm(n);n=n/max(length,1e-12)
                    u,vv=uv.data[li].uv if uv else (.5,.5)
                    rows.append([*v,*n,float(u),float(vv)]);matids.append(materials.index(mat))
                    if arm:
                        inf=sorted([(groups.get(g.group,0),g.weight) for g in mesh.vertices[vi].groups if skinned and groups.get(g.group,0)>0 and g.weight>0],key=lambda x:-x[1])[:4]
                        if not inf:inf=[(0,1.)]
                        ids=[j for j,w in inf]+[0]*(4-len(inf));ws=np.array([w for j,w in inf],np.float64);ws*=255/ws.sum()
                        quant=np.floor(ws).astype(int);left=255-int(quant.sum())
                        for ix in np.argsort(-(ws-quant))[:left]:quant[ix]+=1
                        weightrows.append(ids+quant.tolist()+[0]*(4-len(inf)))
            records.append((o.name,np.asarray(rows,dtype=np.float64),np.asarray(matids),xyz(world.translation),bool(uv)))
        finally:eo.to_mesh_clear()
    if not records:raise ValueError('No triangles')
    if armatures and not arm:warnings.add('Source skeleton/animation not transferred unless --skin is supplied')
    allpos=np.concatenate([r[1][:,:3] for r in records]);lo=allpos.min(0);hi=allpos.max(0);height=hi[1]-lo[1];center=(lo+hi)/2
    if not np.isfinite(allpos).all() or height<=1e-8:raise ValueError('Invalid or zero-height model')
    grid=math.ceil(math.sqrt(len(materials)));tile=min(a.tile,2048//grid-4);stride=tile+4;size=grid*stride
    atlas=np.zeros((size,size,3),dtype=np.uint8);normalAtlas=atlas.copy();normalAtlas[:]=[128,128,255];mrAtlas=atlas.copy();mrAtlas[:]=[255,184,0];textured=[];roughMeans=[];metalMeans=[]
    for i,m in enumerate(materials):
        tex,normal,mr,has,rough,metal=material_tile(m,tile,warnings);textured.append(has);roughMeans.append(rough);metalMeans.append(metal);row,col=divmod(i,grid)
        for dst,src in [(atlas,tex),(normalAtlas,normal),(mrAtlas,mr)]:dst[row*stride:(row+1)*stride,col*stride:(col+1)*stride]=np.pad(src,((2,2),(2,2),(0,0)),mode='edge')
    parts=[];out=[];cursor=0
    auto={'hood':'head','head':'head','body':'body','bundle':'bundle','yuzuleaf':'propLeaf','yuzu':'prop','arml':'armL','armr':'armR','legl':'legL','legr':'legR','leaf':'leaf'}
    for name,rows,mid,pivot,has_uv in records:
        rows[:,:3]=(rows[:,:3]-center)/height
        for i in np.unique(mid):
            mask=mid==i;uv=rows[mask,6:8]
            if textured[i] and (not has_uv or (uv<-1e-5).any() or (uv>1+1e-5).any()):raise ValueError(f'{name}: textured mesh needs UVs within [0,1]; bake repeating UVs first')
            if not textured[i]:uv[:]=.5
            uv=np.clip(uv,0,1);row,col=divmod(int(i),grid)
            rows[mask,6]=(col*stride+2.5+uv[:,0]*(tile-1))/size
            rows[mask,7]=(row*stride+2.5+(1-uv[:,1])*(tile-1))/size
        spec=config.get(name,auto.get(name.lower(),'static'))
        if isinstance(spec,str):group=spec;p=(pivot-center)/height
        elif isinstance(spec,dict) and set(spec)<= {'group','pivot'}:group=spec.get('group','static');p=np.array(spec.get('pivot',(pivot-center)/height))
        else:raise ValueError('Invalid group entry')
        if group not in valid_groups or p.shape!=(3,) or not np.isfinite(p).all() or (abs(p)>100).any():raise ValueError(f'{name}: invalid semantic group or pivot')
        if not np.isfinite(rows).all() or (abs(rows)>100).any():raise ValueError('Invalid normalized geometry')
        parts.append({'start':cursor,'count':len(rows),'group':group,'pivot':p.tolist()});cursor+=len(rows);out.append(rows.astype('<f4'))
    data={'vertices':base64.b64encode(np.concatenate(out).tobytes()).decode(),'parts':parts,'texture':'data:image/png;base64,'+base64.b64encode(png(atlas)).decode()}
    data.update({'normalMap':'data:image/png;base64,'+base64.b64encode(png(normalAtlas)).decode(),'roughnessMap':'data:image/png;base64,'+base64.b64encode(png(mrAtlas)).decode(),'materialPacking':'gltf-mr-v1','meanRoughness':float(np.mean(roughMeans)),'meanMetallic':float(np.mean(metalMeans))})
    if any(len(data[k])>8000000 for k in ('texture','normalMap','roughnessMap')):raise ValueError('Atlas too large; use --tile 256')
    if arm:
        from mathutils import Matrix
        if cursor>50000:raise ValueError('CPU skinning budget of 50,000 expanded vertices exceeded')
        # world Blender -> normalized engine coordinates (x,z,-y).
        n=Matrix(((1/height,0,0,-center[0]/height),(0,0,1/height,-center[1]/height),(0,-1/height,0,-center[2]/height),(0,0,0,1)))
        invn=n.inverted();invbind=bindworld.inverted()
        restinv={b.name:b.matrix_local.inverted() for b in arm.data.bones}
        arm.data.pose_position='POSE';bpy.context.view_layer.update()
        active=arm.animation_data.action if arm.animation_data else None
        default_start,default_end=active.frame_range if active else (scene.frame_start,scene.frame_end)
        start=default_start if a.clip_start is None else a.clip_start
        end=default_end if a.clip_end is None else a.clip_end
        if end<=start:raise ValueError('Animation timeline must contain at least two frames')
        scenefps=scene.render.fps/scene.render.fps_base
        seconds=(end-start)/scenefps
        frames=math.ceil(seconds*a.fps)+1
        if frames>601:raise ValueError('Clip too long; choose a shorter frame range')
        matrices=[]
        for k in range(frames):
            f=start+(end-start)*k/(frames-1);whole=math.floor(f);scene.frame_set(whole,subframe=f-whole)
            evaluated=arm.evaluated_get(bpy.context.evaluated_depsgraph_get());world=evaluated.matrix_world
            matrices.extend(np.eye(4,dtype='<f4').T.flatten())
            for bone in arm.data.bones:
                m=n@world@evaluated.pose.bones[bone.name].matrix@restinv[bone.name]@invbind@invn
                matrices.extend(np.asarray(m,dtype='<f4').T.flatten())
        encoded=np.asarray(matrices,dtype='<f4')
        if not np.isfinite(encoded).all() or (abs(encoded)>100).any():raise ValueError('Unbounded skeletal transform')
        data['rig']={'schema':1,'joints':['identity']+[b.name for b in arm.data.bones],'weights':base64.b64encode(np.asarray(weightrows,dtype=np.uint8).tobytes()).decode(),'clips':{a.clip:{'duration':seconds,'frames':frames,'matrices':base64.b64encode(encoded.tobytes()).decode()}}}
        warnings.add('Skinned clip sampled from active Blender timeline; no morph targets or raw animation graph exported')
    a.output.write_text(json.dumps(data,separators=(',',':'),allow_nan=False),encoding='utf-8')
    print('NOIR_IMPORT '+json.dumps({'vertices':cursor,'triangles':cursor//3,'parts':len(parts),'materials':len(materials),'atlas':[size,size],'normalizedHeight':1,'warnings':sorted(warnings),'output':str(a.output)},ensure_ascii=False))

if __name__=='__main__':main()
