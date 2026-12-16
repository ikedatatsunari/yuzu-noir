"""Static opaque room instancing prototype. Apply after v0.44 materialization."""
import hashlib, sys
from pathlib import Path
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='55d7a93380cf3f2e558a96c2e52833451ef631cb9abd33f554c52edad42bd308'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1, (a[:100],s.count(a))
 s=s.replace(a,b)
sub('uniform mat4 uM,uVP,uLight;uniform float uBend;', 'layout(location=3) in mat4 aInstance;uniform mat4 uM,uVP,uLight;uniform float uBend,uInstanced;')
# Both programs use the same vertex shader, with each geometry path selecting its matrix.
a='void main(){vec4 p=uM*vec4(aP,1.);vec3 up=normalize(uM[1].xyz),forward=normalize(uM[2].xyz);'
b='void main(){mat4 M=uInstanced>.5?aInstance:uM;vec4 p=M*vec4(aP,1.);vec3 up=normalize(M[1].xyz),forward=normalize(M[2].xyz);'
sub(a,b);sub('transpose(inverse(mat3(uM)))*aN','transpose(inverse(mat3(M)))*aN');sub('length(uM[2].xyz)','length(M[2].xyz)')
method="""prepareStaticInstances(dynamic){
 const g=this.gl,groups=new Map(),batched=new Set(),batches=[];
 for(const o of this.items){
  if(dynamic.has(o)||o.hidden||o.bend||!o.mesh||!o.mat)continue;
  let byMat=groups.get(o.mesh);if(!byMat)groups.set(o.mesh,byMat=new Map());
  let list=byMat.get(o.mat);if(!list)byMat.set(o.mat,list=[]);list.push(o);
 }
 for(const [mesh,byMat] of groups)for(const [mat,list] of byMat){
  if(list.length<2)continue;
  const vao=g.createVertexArray(),buffer=g.createBuffer(),matrices=new Float32Array(list.length*16);
  if(!vao||!buffer){if(vao)g.deleteVertexArray(vao);if(buffer)g.deleteBuffer(buffer);continue;}
  list.forEach((o,i)=>matrices.set(model(o.p,o.s,o.ry,o.rx,o.rz),i*16));
  g.bindVertexArray(vao);g.bindBuffer(g.ARRAY_BUFFER,mesh.b);
  for(const [i,n,off] of [[0,3,0],[1,3,12],[2,2,24]]){g.enableVertexAttribArray(i);g.vertexAttribPointer(i,n,g.FLOAT,false,32,off);}
  g.bindBuffer(g.ARRAY_BUFFER,buffer);g.bufferData(g.ARRAY_BUFFER,matrices,g.STATIC_DRAW);
  for(let i=0;i<4;i++){g.enableVertexAttribArray(3+i);g.vertexAttribPointer(3+i,4,g.FLOAT,false,64,16*i);g.vertexAttribDivisor(3+i,1);}
  batches.push({mesh:{vao,count:mesh.count},mat,instanceCount:list.length,instanceBuffer:buffer,p:[0,0,0],s:[1,1,1],ry:0,rx:0,rz:0});
  list.forEach(o=>batched.add(o));
 }
 g.bindVertexArray(null);
 this.staticBatches=batches;this.batchedObjects=batched;
 this.staticStats={objects:batched.size,batches:batches.length,drawCallsSavedPerPass:batched.size-batches.length,matrixBytes:batched.size*64};
}
"""
sub('register(name,vertices){this.meshes[name]=this.mesh(vertices);}',method+'register(name,vertices){this.meshes[name]=this.mesh(vertices);}')
sub('for(let o of this.items){if(o.hidden||depth&&o.mat.noShadow)continue;', 'for(let o of [...(this.staticBatches||[]),...this.items]){if(this.batchedObjects?.has(o)||o.hidden||depth&&o.mat.noShadow)continue;this.uni(p,\'uInstanced\',\'uniform1f\',o.instanceCount?1:0);')
sub('g.drawArrays(g.TRIANGLES,0,o.mesh.count);this.drawCalls++;','if(o.instanceCount)g.drawArraysInstanced(g.TRIANGLES,0,o.mesh.count,o.instanceCount);else g.drawArrays(g.TRIANGLES,0,o.mesh.count);this.drawCalls++;')
sub('// Procedural card art; no remote textures or font downloads.','if(e.gl)e.prepareStaticInstances(new Set([...figures,...flames]));\n// Procedural card art; no remote textures or font downloads.')
sub('getBackend:()=>e.backend,getHistory:', 'getBackend:()=>e.backend,getStaticStats:()=>e.staticStats||null,getHistory:')
s=s.replace('0.44.0','0.45.0')
p.write_bytes(s.encode());print('v0.45 prototype',hashlib.sha256(p.read_bytes()).hexdigest())
