"""v0.46 engine candidate: exact normal algebra, matrix caching, adaptive quality, telemetry."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='d0c93a4044ac75b9246f7ebeaf578c74f79d9b6ed27a1763d808a52310986167'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
# Model matrices are rotation times diagonal scale, never shear. Orthogonal basis
# column divided by its squared length is the inverse-transpose normal matrix.
sub('vec3 norm=transpose(inverse(mat3(M)))*aN;', 'vec3 X=M[0].xyz,Y=M[1].xyz,Z=M[2].xyz;vec3 norm=X*(aN.x/max(dot(X,X),1e-12))+Y*(aN.y/max(dot(Y,Y),1e-12))+Z*(aN.z/max(dot(Z,Z),1e-12));')
helpers="""function cachedModel(o){
 const a=o.p,b=o.s,c=o._matrixState;
 if(c&&c[0]===a[0]&&c[1]===a[1]&&c[2]===a[2]&&c[3]===b[0]&&c[4]===b[1]&&c[5]===b[2]&&c[6]===o.ry&&c[7]===o.rx&&c[8]===o.rz)return o._matrix;
 o._matrixState=[...a,...b,o.ry,o.rx,o.rz];return o._matrix=model(a,b,o.ry,o.rx,o.rz);
}
// Trigger economy only in auto, after a sustained poor measurement; recovery
// requires three consecutive good windows. Explicit quality remains authoritative.
function budgetStep(b,fps,p95){
 let next={...b};
 const slow=fps<42||p95>32,fast=fps>56&&p95<23;
 // Severe overload: prioritize responsiveness before slow scale stepping.
 // Require both low FPS and large frame intervals to avoid a single spike.
 const critical=fps<12&&p95>100;
 next.good=fast?b.good+1:0;next.bad=slow?b.bad+1:0;
 if(!b.economy&&(critical||(next.bad>=2&&fps<30&&p95>45))){
  next.scale=Math.min(b.scale,.65);next.economy=true;next.bad=0;
 }else if(next.bad>=2){
  next.scale=Math.max(.45,Math.round((b.scale-.10)*100)/100);
  if(next.scale<=.65&&fps<30)next.economy=true;
  next.bad=0;
 }else if(next.good>=3){
  if(b.economy)next.economy=false;
  else next.scale=Math.min(1.4,Math.round((b.scale+.05)*100)/100);
  next.good=0;
 }
 return next;
}
"""
sub('class Engine{constructor(canvas)',helpers+'class Engine{constructor(canvas)')
sub('let cap={low:.65,medium:1,high:1.4,ultra:2,auto:this.scale}[this.quality]||1;', 'const economy=this.quality===\'low\'||this.quality===\'auto\'&&!!this.autoBudget?.economy;this.effectiveEconomy=economy;let cap={low:.65,medium:1,high:1.4,ultra:2,auto:this.scale}[this.quality]||1;')
sub("let shadows=this.shadowOK&&this.quality!=='low';", "let shadows=this.shadowOK&&!economy;this.shadowActive=shadows;if(this.renderItemCount!==this.items.length){this.renderList=[...(this.staticBatches||[]),...this.items.filter(o=>!this.batchedObjects?.has(o))];this.renderItemCount=this.items.length;}")
sub("this.uni(p,'uEconomy','uniform1f',this.quality==='low'?1:0);","this.uni(p,'uEconomy','uniform1f',economy?1:0);")
sub('for(let o of [...(this.staticBatches||[]),...this.items]){if(this.batchedObjects?.has(o)||o.hidden||depth&&o.mat.noShadow)continue;', 'for(let o of this.renderList){if(o.hidden||depth&&o.mat.noShadow)continue;')
sub("this.uni(p,'uM','uniformMatrix4fv',false,model(o.p,o.s,o.ry,o.rx,o.rz));","this.uni(p,'uM','uniformMatrix4fv',false,cachedModel(o));")
# Track CPU submission time separately, not a GPU timer.
sub('warmStart=performance.now(),metricQuality=e.quality;', 'warmStart=performance.now(),metricQuality=e.quality,submitSamples=[],updateSamples=[];')
sub('metricQuality=e.quality;samples=[];last=0;', 'metricQuality=e.quality;samples=[];submitSamples=[];updateSamples=[];if(e.gl){e.autoBudget={scale:1,economy:false,good:0,bad:0};e.scale=1;}last=0;')
sub('layout();updateFigures(t);updateFaces(t);updateHearth(t);let drawn=e.render(eye,at);if(drawn){', 'const updateStart=performance.now();layout();updateFigures(t);updateFaces(t);updateHearth(t);const submitStart=performance.now();let drawn=e.render(eye,at);const submitEnd=performance.now();if(drawn){if(t-warmStart>2000){updateSamples.push(submitStart-updateStart);submitSamples.push(submitEnd-submitStart);if(updateSamples.length>120){updateSamples.shift();submitSamples.shift();}}')
sub("if(settings.quality==='auto'){if(fps<48)e.scale=Math.max(e.gl?.canvas? .55:.9,e.scale-.10);else if(fps>57)e.scale=Math.min(e.gl?1.4:1,e.scale+.05);}", "if(settings.quality==='auto'){if(e.gl){e.autoBudget=budgetStep(e.autoBudget||{scale:e.scale,economy:false,good:0,bad:0},fps,p95);e.scale=e.autoBudget.scale;}else if(fps<48)e.scale=Math.max(.9,e.scale-.10);else if(fps>57)e.scale=Math.min(1,e.scale+.05);}")
sub('frames,shadowOK:e.shadowOK,backend:e.backend,storageOK};','frames,shadowOK:e.shadowOK,shadowActive:e.gl?!!e.shadowActive:false,backend:e.backend,storageOK,quality:e.quality,economy:!!e.effectiveEconomy,scale:e.scale,samples:samples.length,cpuUpdateMsP95:[...updateSamples].sort((a,b)=>a-b)[Math.floor(updateSamples.length*.95)]??null,cpuSubmitMsP95:[...submitSamples].sort((a,b)=>a-b)[Math.floor(submitSamples.length*.95)]??null};')
# Separate economy shader: avoid expensive PBR branches on software WebGL.
economy_fs = """const ECONOMY_FS=`#version 300 es
precision highp float;
in vec3 vP,vN;in vec2 vUV;
uniform vec3 uColor,uEye;
uniform float uRough,uMetal,uEmit,uTex,uFire;
uniform sampler2D uMap;
out vec4 frag;
void main(){
 vec3 base=uColor;
 if(uTex>.5)base*=pow(texture(uMap,vUV).rgb,vec3(2.2));
 vec3 N=normalize(vN),L=normalize(vec3(-3.,6.,2.)-vP);
 vec3 H=normalize(L+normalize(uEye-vP));
 float diffuse=max(dot(N,L),0.);
 float gloss=pow(max(dot(N,H),0.),mix(40.,6.,uRough));
 vec3 col=base*(vec3(.25,.28,.34)+diffuse*vec3(.95,.68,.42)+uEmit+.035*uFire);
 col+=mix(vec3(.04),base,uMetal)*gloss*.65;
 col=clamp((col*(2.51*col+.03))/(col*(2.43*col+.59)+.14),0.,1.);
 frag=vec4(pow(col,vec3(1./2.2)),1.);
}`;
"""
sub('const DS=`#version 300 es', economy_fs+'const DS=`#version 300 es')
sub('this.program=this.compile(VS,FS);','this.program=this.compile(VS,FS);this.economyProgram=this.compile(VS,ECONOMY_FS);')
sub('pass(this.program,false);return true;', 'pass(economy?this.economyProgram:this.program,false);return true;')
# Preserve diagnostics even when a rendering exception terminates a frame.
sub('function frame(t){','function frame(t){try{')
sub('requestAnimationFrame(frame);}requestAnimationFrame(frame);', '}catch(err){window.noirFrameFailure={message:String(err),stack:err?.stack||null,frames};throw err;}requestAnimationFrame(frame);}requestAnimationFrame(frame);')

# Use the same monotonic clock for frame intervals and warm-up. Under browser
# test clocks, rAF timestamps and performance.now() can have different origins.
sub('function frame(t){try{','function frame(t){try{const measureNow=performance.now();')
sub('warmStart=t;lastUpdate=t;','warmStart=measureNow;lastUpdate=measureNow;')
sub('if(t-warmStart>2000){updateSamples','if(measureNow-warmStart>2000){updateSamples')
sub('if(last&&t-warmStart>2000){samples.push(t-last);','if(last&&measureNow-warmStart>2000){samples.push(measureNow-last);')
sub('last=t;frames++;','last=measureNow;frames++;')
sub('if(t-lastUpdate>1200&&samples.length>10){','if(measureNow-lastUpdate>1200&&samples.length>10){')
sub('lastUpdate=t;window.noirMetrics=','lastUpdate=measureNow;window.noirMetrics=')
# Expose raw progress independently of the completed measurement window.
sub('const measureNow=performance.now();','const measureNow=performance.now();window.noirFrameProgress={frames,sampleCount:samples.length,clock:measureNow,raf:t,warmStart,lastUpdate,quality:e.quality};')

# Finish committed moves on a logic timer even if rendering is paused.
# Identity guard prevents a stale callback from touching a restarted match.
sub('function perform(i){','function finishFlight(expected){if(!expected||flight!==expected)return false;flight=null;refresh();return true;}\nfunction perform(i){')
sub('card,paired:a.paired};const actionText=', 'card,paired:a.paired};const pendingFlight=flight;setTimeout(()=>finishFlight(pendingFlight),Math.ceil(pendingFlight.duration)+32);const actionText=')
sub('if(t>=1){flight=null;refresh();}', 'if(t>=1){finishFlight(flight);}')

# Avoid normal/roughness texture binding in the dedicated economy shader.
# The high quality program retains all material maps and lighting.
sub("this.uni(p,'uSurface','uniform1f',m.normalMap&&m.roughMap?1:0);g.activeTexture(g.TEXTURE2);g.bindTexture(g.TEXTURE_2D,m.normalMap||this.white);g.activeTexture(g.TEXTURE3);g.bindTexture(g.TEXTURE_2D,m.roughMap||this.white);g.activeTexture(g.TEXTURE0);", "if(!economy){this.uni(p,'uSurface','uniform1f',m.normalMap&&m.roughMap?1:0);g.activeTexture(g.TEXTURE2);g.bindTexture(g.TEXTURE_2D,m.normalMap||this.white);g.activeTexture(g.TEXTURE3);g.bindTexture(g.TEXTURE_2D,m.roughMap||this.white);g.activeTexture(g.TEXTURE0);}")
# Record renderer identity once for diagnostics; do not infer a GPU from WebGL alone.
sub("if(!gl)throw Error('WebGL 2 unavailable');", "if(!gl)throw Error('WebGL 2 unavailable');const dbg=gl.getExtension('WEBGL_debug_renderer_info');this.rendererInfo={renderer:gl.getParameter(dbg?dbg.UNMASKED_RENDERER_WEBGL:gl.RENDERER),vendor:gl.getParameter(dbg?dbg.UNMASKED_VENDOR_WEBGL:gl.VENDOR),unmasked:!!dbg};")
sub('getBackend:()=>e.backend,getStaticStats:', 'getBackend:()=>e.backend,getRendererInfo:()=>e.rendererInfo||null,getStaticStats:')

# Per-pass texture/VAO binding cache. No material values or sampling change.
# Texture units may be changed by other rendering code between frames, so
# caches are local to a pass and initialized empty every time.
sub('let pass=(p,depth)=>{g.useProgram(p.p);', 'let pass=(p,depth)=>{const boundTextures=new Map();let boundVAO=null,binds=0;const bindTexture=(unit,tex)=>{if(boundTextures.get(unit)===tex)return;g.activeTexture(g.TEXTURE0+unit);g.bindTexture(g.TEXTURE_2D,tex);boundTextures.set(unit,tex);binds++;};g.useProgram(p.p);')
sub('g.bindTexture(g.TEXTURE_2D,m.tex||this.white);', 'bindTexture(0,m.tex||this.white);')
sub('g.activeTexture(g.TEXTURE2);g.bindTexture(g.TEXTURE_2D,m.normalMap||this.white);g.activeTexture(g.TEXTURE3);g.bindTexture(g.TEXTURE_2D,m.roughMap||this.white);g.activeTexture(g.TEXTURE0);', 'bindTexture(2,m.normalMap||this.white);bindTexture(3,m.roughMap||this.white);')
sub('g.bindVertexArray(o.mesh.vao);if(o.instanceCount)', 'if(boundVAO!==o.mesh.vao){g.bindVertexArray(o.mesh.vao);boundVAO=o.mesh.vao;}if(o.instanceCount)')
sub('this.drawCalls++;}};if(shadows)', 'this.drawCalls++;}this.textureBinds=(this.textureBinds||0)+binds;g.activeTexture(g.TEXTURE0);};if(shadows)')
sub('this.drawCalls=0;let shadows=', 'this.drawCalls=0;this.textureBinds=0;let shadows=')
sub('drawCalls:e.drawCalls,renderWidth:', 'drawCalls:e.drawCalls,textureBinds:e.textureBinds??null,renderWidth:')

# budgetStep is scoped to the renderer module, not the application closure.
# Expose a narrow method on Engine and invoke it through the live instance.
sub('class Engine{constructor(canvas)', 'class Engine{stepBudget(b,fps,p95){return budgetStep(b,fps,p95);}constructor(canvas)')
sub('e.autoBudget=budgetStep(e.autoBudget||', 'e.autoBudget=e.stepBudget(e.autoBudget||')
# Regression: the app must not directly reference the renderer-private helper.
assert s.count('e.autoBudget=e.stepBudget(e.autoBudget||')==1
assert 'e.autoBudget=budgetStep(' not in s

s=s.replace('0.45.0','0.46.0')
p.write_bytes(s.encode());print('v0.46 candidate',hashlib.sha256(p.read_bytes()).hexdigest())

"""Conservative view-frustum culling, preserving the light/shadow pass."""
from pathlib import Path
import sys,hashlib
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='cc9af94ff7f9c0224f330e17891c84a782e5f390a7963b98f9aa26c53a11fedc'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helpers="""function vertexBounds(a){
 if(!a.length||a.length%8)return null;
 const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
 for(let i=0;i<a.length;i+=8)for(let j=0;j<3;j++){
  const x=a[i+j];if(!Number.isFinite(x))return null;
  lo[j]=Math.min(lo[j],x);hi[j]=Math.max(hi[j],x);
 }
 return {c:lo.map((x,j)=>(x+hi[j])/2),r:lo.map((x,j)=>(hi[j]-x)/2)};
}
function worldBounds(b,m){
 if(!b)return null;
 const c=[],r=[];
 for(let j=0;j<3;j++){
  c[j]=m[12+j]+m[j]*b.c[0]+m[4+j]*b.c[1]+m[8+j]*b.c[2];
  r[j]=Math.abs(m[j])*b.r[0]+Math.abs(m[4+j])*b.r[1]+Math.abs(m[8+j])*b.r[2];
 }
 return {c,r};
}
function batchBounds(b,matrices){
 if(!b)return null;
 const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
 for(let i=0;i<matrices.length;i+=16){
  const q=worldBounds(b,matrices.subarray(i,i+16));
  for(let j=0;j<3;j++){lo[j]=Math.min(lo[j],q.c[j]-q.r[j]);hi[j]=Math.max(hi[j],q.c[j]+q.r[j]);}
 }
 return {c:lo.map((x,j)=>(x+hi[j])/2),r:lo.map((x,j)=>(hi[j]-x)/2)};
}
function viewPlanes(m){
 const planes=[];
 for(let row=0;row<3;row++)for(const sign of [1,-1]){
  const p=[0,4,8,12].map(i=>m[i+3]+sign*m[i+row]);
  const length=Math.hypot(p[0],p[1],p[2]);if(!(length>0))return null;
  planes.push(p.map(x=>x/length));
 }
 return planes;
}
function outsideView(b,planes){
 if(!b||!planes)return false;
 for(const [x,y,z,w] of planes){
  const limit=x*b.c[0]+y*b.c[1]+z*b.c[2]+w+Math.abs(x)*b.r[0]+Math.abs(y)*b.r[1]+Math.abs(z)*b.r[2];
  // Keep touching geometry and pad for float32 shader/model rounding.
  if(limit<-.001)return true;
 }
 return false;
}
function objectBounds(o,m){
 // Mutable vertex buffers and shader-bent cards are intentionally fail-open.
 if(o.bend||o.mesh.dynamic||o.sourceMesh?.dynamic)return null;
 if(o.instanceCount)return o.worldBounds||null;
 if(o._boundsMatrix!==m){o._worldBounds=worldBounds(o.mesh.bounds,m);o._boundsMatrix=m;}
 return o._worldBounds;
}
"""
sub('class Engine{stepBudget',helpers+'class Engine{stepBudget')
sub('return {vao,b,count:a.length/8};}', 'return {vao,b,count:a.length/8,bounds:vertexBounds(a)};}')
sub('instanceBuffer:buffer,p:[0,0,0]', 'instanceBuffer:buffer,sourceMesh:mesh,worldBounds:batchBounds(mesh.bounds,matrices),p:[0,0,0]')
sub('update(o,vertices){let g=this.gl;', 'update(o,vertices){o.mesh.dynamic=true;let g=this.gl;')
sub('this.drawCalls=0;this.textureBinds=0;', 'this.drawCalls=0;this.textureBinds=0;this.culledDraws=0;this.culledInstances=0;const planes=viewPlanes(this.vp);')
sub("if(o.hidden||depth&&o.mat.noShadow)continue;this.uni(p,'uInstanced'", "if(o.hidden||depth&&o.mat.noShadow)continue;const matrix=cachedModel(o);if(!depth&&outsideView(objectBounds(o,matrix),planes)){this.culledDraws++;this.culledInstances+=o.instanceCount||1;continue;}this.uni(p,'uInstanced'")
sub("false,cachedModel(o));this.uni(p,'uBend'", "false,matrix);this.uni(p,'uBend'")
sub('textureBinds:e.textureBinds??null,','textureBinds:e.textureBinds??null,culledDraws:e.culledDraws??null,culledInstances:e.culledInstances??null,')
# Verify actual generated helpers and independent corner-based clip test using Node.
p.write_bytes(s.encode())
print('view culling candidate',hashlib.sha256(p.read_bytes()).hexdigest())

import subprocess
subprocess.run(["node","-e","const assert=require('node:assert/strict'),fs=require('node:fs');\nconst html=fs.readFileSync(process.argv[1],'utf8');\nconst a=html.indexOf('function vertexBounds(a)'),b=html.indexOf('class Engine{',a);\nassert(a>=0&&b>a);\nconst {vertexBounds,worldBounds,batchBounds,viewPlanes,outsideView,objectBounds}=new Function(html.slice(a,b)+';return {vertexBounds,worldBounds,batchBounds,viewPlanes,outsideView,objectBounds}')();\nconst bounds=vertexBounds([-1,-2,-3,0,0,0,0,0,1,2,3,0,0,0,0,0]);\nassert.deepEqual(bounds,{c:[0,0,0],r:[1,2,3]});\nassert.equal(vertexBounds([1,2,3]),null);\nconst I=new Float32Array([1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]);\nconst planes=viewPlanes(I);\nassert(!outsideView({c:[1.5,0,0],r:[.5,.5,.5]},planes));\nassert(outsideView({c:[1.6,0,0],r:[.5,.5,.5]},planes));\nassert(!outsideView(null,planes));\nassert(!outsideView(bounds,null));\nconst translation=(x,y,z)=>{const m=I.slice();m.set([x,y,z],12);return m};\nconst combined=new Float32Array([...translation(-10,0,0),...translation(10,0,0)]);\nassert(!outsideView(batchBounds(bounds,combined),planes),'batch traversing visible space must stay');\nassert(outsideView(batchBounds(bounds,new Float32Array([...translation(10,0,0),...translation(20,0,0)])),planes));\nconst o={mesh:{bounds},bend:0},m=translation(0,0,0);\nassert.equal(objectBounds(o,m),objectBounds(o,m));\no.bend=.1;assert.equal(objectBounds(o,m),null);o.bend=0;o.mesh.dynamic=true;assert.equal(objectBounds(o,m),null);\nlet seed=12345678;\nconst rand=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296};\nlet culled=0,visible=0;\nfor(let i=0;i<20000;i++){\n const t=rand()*6.28,c=Math.cos(t),s=Math.sin(t),x=rand()*3+.01,y=rand()*3+.01,z=rand()*3+.01;\n const m=new Float32Array([c*x,0,s*x,0,0,y,0,0,-s*z,0,c*z,0,(rand()-.5)*40,(rand()-.5)*40,-rand()*40,1]);\n // Independently project the eight local corners into clip coordinates.\n const vp=new Float32Array([1.8,0,0,0,0,2.2,0,0,0,0,-1.004,-1,0,0,-.2004,0]);\n const corners=[];\n for(const X of [-1,1])for(const Y of [-2,2])for(const Z of [-3,3]){\n  const w=[0,1,2,3].map(j=>m[j]*X+m[4+j]*Y+m[8+j]*Z+m[12+j]);\n  corners.push([0,1,2,3].map(j=>vp[j]*w[0]+vp[4+j]*w[1]+vp[8+j]*w[2]+vp[12+j]*w[3]));\n }\n const outside=[0,1,2].some(j=>[1,-1].some(sign=>corners.every(v=>v[3]+sign*v[j]<0)));\n if(outsideView(worldBounds(bounds,m),viewPlanes(vp))){assert(outside,'false cull at '+i);culled++;}else visible++;\n}\nassert(culled>0&&visible>0);\nassert.match(html,/if\\(!depth&&outsideView\\(objectBounds\\(o,matrix\\),planes\\)\\)/);\nconsole.log(JSON.stringify({cases:20000,culled,retained:visible,falseCulls:0,shadowPass:'preserved',bentAndDynamic:'fail-open'}));\n",str(p)],check=True)

"""Reuse GPU-bound pose buffers, keeping CPU pose cache ownership unchanged."""
from pathlib import Path
import sys,hashlib
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='085d421362e2ed7c2181257baefc17a1237d7fb457c3f6077fee94f9066ba65f'
s=raw.decode()
prior=s[s.index("/* Pure articulated part animation."):s.index("/* Screen-space card selection")]
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
sub("function motion(data,base,t,mode='idle',profile='standard',context=null){\n const out=new Float32Array(base.length),loop=", """function motion(data,base,t,mode='idle',profile='standard',context=null,target=null){
 // A caller-provided buffer is owned by that caller; never mutate the source.
 if(target!==null&&(!(target instanceof Float32Array)||target.length!==base.length||target.buffer===base.buffer))throw new Error('invalid pose target');
 const out=target||new Float32Array(base.length);
 if(target)out.fill(0);
 const loop=""")
sub("  for(let k=part.start*8;k<(part.start+part.count)*8;k+=8){let x=base[k]", """  const start=part.start*8,end=(part.start+part.count)*8;
  // Rigid, non-rotating body parts only need a vertical translation.
  if(r[0]===1&&r[4]===1&&r[8]===1&&r[1]===0&&r[2]===0&&r[3]===0&&r[5]===0&&r[6]===0&&r[7]===0&&tx===0&&tz===0){
   out.set(base.subarray(start,end),start);
   if(ty!==0)for(let k=start+1;k<end;k+=8)out[k]=base[k]+ty;
   continue;
  }
  for(let k=start;k<end;k+=8){let x=base[k]""")
sub("if(!changed&&t-o.poseTime<interval)continue;let context=null,time=mode==='loss'", "if(!changed&&e.gl&&mode==='loss'&&o.poseTime!==-Infinity){o.rigStaticSkips=(o.rigStaticSkips||0)+1;continue;}if(!changed&&t-o.poseTime<interval)continue;let context=null,time=mode==='loss'")
sub("else e.update(o,NoirRig.motion(o.source,o.base,time,mode,o.profile,context));o.mode=mode;", """else {
 // bufferSubData copies synchronously; unlike CPU raster caching, no retained
 // reference to the JS view is needed after this upload.
 o.poseScratch??=new Float32Array(o.base.length);
 e.update(o,NoirRig.motion(o.source,o.base,time,mode,o.profile,context,o.poseScratch));
 o.rigUploads=(o.rigUploads||0)+1;
 }o.mode=mode;""")
sub('getPoseCacheStats:()=>figures.map(o=>({poses:', 'getRigBufferStats:()=>figures.map(o=>({name:o.profile,bytes:o.poseScratch?.byteLength||0,uploads:o.rigUploads||0,staticSkips:o.rigStaticSkips||0})),getPoseCacheStats:()=>figures.map(o=>({poses:')
p.write_bytes(s.encode());print('rig buffer candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e",'const fs=require(\'node:fs\'),assert=require(\'node:assert/strict\');\nconst candidate=fs.readFileSync(process.argv[1],\'utf8\'),original=candidate;\nfunction rig(s){let a=s.indexOf(\'/* Pure articulated part animation.\'),b=s.indexOf(\'/* Screen-space card selection\',a);assert(a>=0&&b>a);return new Function(\'module\',s.slice(a,b)+\';return module.exports\')({exports:{}});}\nconst prev=new Function("module",process.argv[2]+";return module.exports")({exports:{}}),next=rig(candidate);\nconst a=original.indexOf(\'globalThis.NoirCharacters=\')+\'globalThis.NoirCharacters=\'.length,b=original.indexOf(\'</script>\',a);\nconst data=new Function(\'return \'+original.slice(a,b).trim().replace(/;\\s*$/,\'\'))();\nlet cases=0,values=0,max=0,scratchBytes=0,avoided=0;\nfor(const [name,model] of Object.entries(data)){\n const base=prev.decode(model),copy=base.slice(),target=new Float32Array(base.length);\n scratchBytes+=target.byteLength;\n for(const mode of [\'idle\',\'draw\',\'react\',\'win\',\'loss\'])for(let i=0;i<12;i++){\n  const time=i/11,ctx=mode===\'idle\'?{loopPhase:time}:mode===\'draw\'||mode===\'react\'?{yaw:-.4+.8*time,gesture:Math.sin(time*Math.PI)}:null;\n  const expected=prev.motion(model,base,time,mode,name,ctx);\n  const actual=next.motion(model,base,time,mode,name,ctx,target);\n  assert.equal(actual,target);assert.equal(actual.length,expected.length);\n  for(let j=0;j<actual.length;j++){const d=Math.abs(actual[j]-expected[j]);assert(Number.isFinite(d));max=Math.max(max,d);assert(d<=1e-7);}\n  cases++;values+=actual.length;avoided+=actual.byteLength;\n }\n assert.deepEqual(base,copy);\n assert.throws(()=>next.motion(model,base,0,\'idle\',name,null,base));\n assert.throws(()=>next.motion(model,base,0,\'idle\',name,null,new Float32Array(1)));\n // Default callers must still get independent arrays (CPU cache ownership).\n assert.notEqual(next.motion(model,base,0),next.motion(model,base,0));\n}\nconsole.log(JSON.stringify({models:Object.keys(data).length,cases,values,maxAbsoluteError:max,scratchBytes,repeatedAllocationBytesAvoided:avoided-scratchBytes}));\n',str(p),prior],check=True)

"""GPU rigid-part animation: one immutable mesh, compact joint matrices."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='c239ecb0866aabbee5bcfae729cc7de460672cb10c99faf5dedd044497d6c6bd'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
# Generate the optional shader from the verified original. If compilation
# fails, all three original shaders and the CPU pose path remain available.
sub('const FS=`#version 300 es', """const RIG_VS=VS.replace('uniform mat4 uM,uVP,uLight;', 'layout(location=7) in float aPart;uniform mat4 uRig[12];uniform float uRigOn;uniform mat4 uM,uVP,uLight;').replace('vec4 p=M*vec4(aP,1.);','vec3 position=aP,normal=aN;if(uRigOn>.5){mat4 joint=uRig[int(aPart+.5)];position=(joint*vec4(aP,1.)).xyz;normal=mat3(joint)*aN;}vec4 p=M*vec4(position,1.);').replaceAll('aP.z','position.z').replaceAll('aN.x','normal.x').replaceAll('aN.y','normal.y').replaceAll('aN.z','normal.z');
const FS=`#version 300 es""")
sub('this.program=this.compile(VS,FS);this.economyProgram=this.compile(VS,ECONOMY_FS);this.depthProgram=this.compile(VS,DS);', """this.rigGPU=false;const rigPrograms=[];
try{for(const fragment of [FS,ECONOMY_FS,DS])rigPrograms.push(this.compile(RIG_VS,fragment));[this.program,this.economyProgram,this.depthProgram]=rigPrograms;this.rigGPU=true;}
catch(err){for(const p of rigPrograms)gl.deleteProgram(p.p);this.rigGPUError=String(err);this.program=this.compile(VS,FS);this.economyProgram=this.compile(VS,ECONOMY_FS);this.depthProgram=this.compile(VS,DS);}""")
sub('register(name,vertices){this.meshes[name]=this.mesh(vertices);}', """register(name,vertices){this.meshes[name]=this.mesh(vertices);}
enableRig(o,parts){
 if(!this.rigGPU||!parts.length||parts.length>12)return false;
 const indices=new Uint8Array(o.mesh.count);let cursor=0;
 for(let i=0;i<parts.length;i++){const q=parts[i];if(q.start!==cursor||!Number.isInteger(q.count)||q.count<=0||cursor+q.count>indices.length)return false;indices.fill(i,cursor,cursor+q.count);cursor+=q.count;}
 if(cursor!==indices.length)return false;
 const g=this.gl,b=g.createBuffer();if(!b)return false;
 g.bindVertexArray(o.mesh.vao);g.bindBuffer(g.ARRAY_BUFFER,b);g.bufferData(g.ARRAY_BUFFER,indices,g.STATIC_DRAW);g.enableVertexAttribArray(7);g.vertexAttribPointer(7,1,g.UNSIGNED_BYTE,false,1,0);g.bindVertexArray(null);
 o.mesh.dynamic=true;o.rigIndexBuffer=b;o.rigPalette=new Float32Array(parts.length*16);for(let i=0;i<parts.length;i++)for(let j of [0,5,10,15])o.rigPalette[i*16+j]=1;
 return true;
}""")
sub("this.uni(p,'uInstanced','uniform1f',o.instanceCount?1:0);", """this.uni(p,'uInstanced','uniform1f',o.instanceCount?1:0);this.uni(p,'uRigOn','uniform1f',o.rigPalette?1:0);if(o.rigPalette){this.uni(p,'uRig[0]','uniformMatrix4fv',false,o.rigPalette);this.rigPaletteBytes+=o.rigPalette.byteLength;}""")
sub('this.drawCalls=0;this.textureBinds=0;this.culledDraws=0;', 'this.drawCalls=0;this.textureBinds=0;this.rigPaletteBytes=0;this.culledDraws=0;')
sub("context=null,target=null){\n // A caller-provided buffer", "context=null,target=null,palette=null){\n // A caller-provided buffer")
sub('const out=target||new Float32Array(base.length);\n if(target)out.fill(0);','if(palette!==null&&(!(palette instanceof Float32Array)||palette.length!==data.parts.length*16||target!==null))throw new Error("invalid rig palette");\n const out=palette?null:target||new Float32Array(base.length);let jointIndex=0;\n if(target)out.fill(0);')
sub('  const start=part.start*8,end=(part.start+part.count)*8;', """  if(palette){palette.set([r[0],r[3],r[6],0,r[1],r[4],r[7],0,r[2],r[5],r[8],0,tx,ty,tz,1],jointIndex++*16);continue;}
  const start=part.start*8,end=(part.start+part.count)*8;""")
sub(' return out;\n}\n// Staggered blink windows', ' return palette||out;\n}\n// Staggered blink windows')
sub("o.poseTime=-Infinity;return o;}\nloadFigure", "o.poseTime=-Infinity;if(e.gl)e.enableRig(o,a.parts);return o;}\nloadFigure")
sub('else {\n // bufferSubData copies synchronously;', 'else if(o.rigPalette){NoirRig.motion(o.source,o.base,time,mode,o.profile,context,null,o.rigPalette);o.rigPaletteUpdates=(o.rigPaletteUpdates||0)+1;}else {\n // bufferSubData copies synchronously;')
sub('culledDraws:e.culledDraws??null,', 'rigGpuFigures:figures.filter(o=>!!o.rigPalette).length,rigPaletteBytes:e.rigPaletteBytes??null,culledDraws:e.culledDraws??null,')
sub('name:o.profile,bytes:o.poseScratch?.byteLength||0,uploads:', 'name:o.profile,gpu:!!o.rigPalette,paletteBytes:o.rigPalette?.byteLength||0,paletteUpdates:o.rigPaletteUpdates||0,bytes:o.poseScratch?.byteLength||0,uploads:')
p.write_bytes(s.encode());print('GPU pose candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8');\nconst a=html.indexOf('/* Pure articulated part animation.'),b=html.indexOf('/* Screen-space card selection',a);\nconst rig=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nconst s=html.indexOf('globalThis.NoirCharacters=')+'globalThis.NoirCharacters='.length,z=html.indexOf('</script>',s);\nconst models=new Function('return '+html.slice(s,z).trim().replace(/;\\s*$/,''))();\nlet cases=0,values=0,maxError=0,oldBytes=0,paletteBytes=0,parts=0;\nfor(const [name,data] of Object.entries(models)){\n const base=rig.decode(data),palette=new Float32Array(data.parts.length*16);\n let cursor=0;for(const part of data.parts){assert.equal(part.start,cursor);cursor+=part.count;}\n assert.equal(cursor,base.length/8);assert(data.parts.length<=12);\n parts+=data.parts.length;oldBytes+=base.byteLength;paletteBytes+=palette.byteLength;\n for(const mode of ['idle','draw','react','win','loss'])for(let i=0;i<12;i++){\n  const t=i/11,ctx=mode==='idle'?{loopPhase:t}:mode==='draw'||mode==='react'?{yaw:-.4+.8*t,gesture:Math.sin(t*Math.PI)}:null;\n  const expected=rig.motion(data,base,t,mode,name,ctx);\n  assert.equal(rig.motion(data,base,t,mode,name,ctx,null,palette),palette);\n  data.parts.forEach((part,j)=>{\n   const m=palette.subarray(j*16,j*16+16);\n   for(let k=part.start*8;k<(part.start+part.count)*8;k+=8){\n    for(let c=0;c<3;c++){\n     const p=m[c]*base[k]+m[4+c]*base[k+1]+m[8+c]*base[k+2]+m[12+c];\n     const n=m[c]*base[k+3]+m[4+c]*base[k+4]+m[8+c]*base[k+5];\n     for(const [x,y] of [[p,expected[k+c]],[n,expected[k+3+c]]]){const e=Math.abs(x-y);assert(Number.isFinite(e)&&e<1e-6);maxError=Math.max(maxError,e);values++;}\n    }\n   }\n  });cases++;\n }\n}\nconst va=html.indexOf('const VS='),vb=html.indexOf('const FS=',va);\nconst shader=new Function(html.slice(va,vb)+';return RIG_VS')();\nassert.match(shader,/layout\\(location=7\\) in float aPart/);\nassert.match(shader,/uRig\\[12\\]/);\nassert.match(shader,/position=\\(joint\\*vec4\\(aP,1\\.\\)\\)\\.xyz/);\nassert.match(shader,/normal=mat3\\(joint\\)\\*aN/);\nassert.match(html,/if\\(e\\.gl\\)e\\.enableRig\\(o,a\\.parts\\)/);\nassert.match(html,/else if\\(o\\.rigPalette\\)\\{NoirRig\\.motion/);\nconsole.log(JSON.stringify({models:Object.keys(models).length,parts,cases,values,maxError,oldBytes,paletteBytes,paletteReductionPercent:100*(1-paletteBytes/oldBytes)}));\n",str(p)],check=True)

"""Cache immutable room depth, composite dynamic geometry into same shadow map."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='f31d1a3e0accde70ee577a6ec9bf57faaf787b85fa8f8f70b56d7c4693f72ee9'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helpers="""// One room-only depth map; dynamic casters are always drawn after copying it.
function shadowStamp(items,light){
 const stamp=Array.from(light);
 for(const o of items){
  if(o.mesh.dynamic||o.sourceMesh?.dynamic)return null;
  stamp.push(o.hidden||false,o.mat.noShadow||false,o.bend||0,cachedModel(o));
 }
 return stamp;
}
function sameShadowStamp(a,b){return !!a&&!!b&&a.length===b.length&&a.every((x,i)=>x===b[i]);}
function renderShadowMap(g,e,pass){
 const size=e.shadowSize;
 const full=()=>{g.bindFramebuffer(g.FRAMEBUFFER,e.fbo);g.clear(g.DEPTH_BUFFER_BIT);pass(e.depthProgram,true,e.renderList);};
 g.viewport(0,0,size,size);
 if(!e.staticShadowFbo||!e.staticShadowItems?.length){full();return;}
 const stamp=shadowStamp(e.staticShadowItems,e.light);
 if(!stamp){full();return;}
 if(!sameShadowStamp(stamp,e.cachedShadowStamp)){
  g.bindFramebuffer(g.FRAMEBUFFER,e.staticShadowFbo);g.clear(g.DEPTH_BUFFER_BIT);
  pass(e.depthProgram,true,e.staticShadowItems);e.cachedShadowStamp=stamp;e.shadowCacheBuilds++;
 }else e.shadowCacheHits++;
 try{
  g.bindFramebuffer(g.READ_FRAMEBUFFER,e.staticShadowFbo);g.bindFramebuffer(g.DRAW_FRAMEBUFFER,e.fbo);
  g.blitFramebuffer(0,0,size,size,0,0,size,size,g.DEPTH_BUFFER_BIT,g.NEAREST);
  if(!e.shadowBlitVerified){if(g.getError()!==g.NO_ERROR)throw Error('static depth blit rejected');e.shadowBlitVerified=true;}
 }catch(err){
  e.shadowCacheError=String(err);g.bindFramebuffer(g.FRAMEBUFFER,e.fbo);
  g.deleteFramebuffer(e.staticShadowFbo);g.deleteTexture(e.staticShadowDepth);e.staticShadowFbo=null;e.staticShadowDepth=null;full();return;
 }
 g.bindFramebuffer(g.FRAMEBUFFER,e.fbo);
 pass(e.depthProgram,true,e.movingShadowItems);
}
"""
sub('class Engine{stepBudget',helpers+'class Engine{stepBudget')
sub('this.staticBatches=batches;this.batchedObjects=batched;', """this.staticBatches=batches;this.batchedObjects=batched;
 this.staticShadowSet=new Set([...batches,...this.items.filter(o=>!batched.has(o)&&!dynamic.has(o)&&!o.hidden&&!o.bend)]);
 this.shadowCacheBuilds=0;this.shadowCacheHits=0;this.cachedShadowStamp=null;this.shadowBlitVerified=false;
 if(this.shadowOK&&this.staticShadowSet.size){
  const tex=g.createTexture(),fbo=g.createFramebuffer();
  if(tex&&fbo){
   g.bindTexture(g.TEXTURE_2D,tex);g.texImage2D(g.TEXTURE_2D,0,g.DEPTH_COMPONENT24,this.shadowSize,this.shadowSize,0,g.DEPTH_COMPONENT,g.UNSIGNED_INT,null);
   g.texParameteri(g.TEXTURE_2D,g.TEXTURE_MIN_FILTER,g.NEAREST);g.texParameteri(g.TEXTURE_2D,g.TEXTURE_MAG_FILTER,g.NEAREST);
   g.bindFramebuffer(g.FRAMEBUFFER,fbo);g.framebufferTexture2D(g.FRAMEBUFFER,g.DEPTH_ATTACHMENT,g.TEXTURE_2D,tex,0);g.drawBuffers([g.NONE]);g.readBuffer(g.NONE);
   if(g.checkFramebufferStatus(g.FRAMEBUFFER)===g.FRAMEBUFFER_COMPLETE){this.staticShadowFbo=fbo;this.staticShadowDepth=tex;}
  }
  g.bindFramebuffer(g.FRAMEBUFFER,null);g.bindTexture(g.TEXTURE_2D,null);
  if(!this.staticShadowFbo){if(fbo)g.deleteFramebuffer(fbo);if(tex)g.deleteTexture(tex);}
 }""")
sub('this.renderItemCount=this.items.length;}let pass=(p,depth)=>{', """this.renderItemCount=this.items.length;this.staticShadowItems=this.renderList.filter(o=>this.staticShadowSet?.has(o));this.movingShadowItems=this.renderList.filter(o=>!this.staticShadowSet?.has(o));}let pass=(p,depth,items=this.renderList)=>{""")
sub('for(let o of this.renderList){if(o.hidden||depth&&o.mat.noShadow)continue;', 'for(let o of items){if(o.hidden||depth&&o.mat.noShadow)continue;')
sub('g.bindFramebuffer(g.FRAMEBUFFER,this.fbo);g.viewport(0,0,1024,1024);g.clear(g.DEPTH_BUFFER_BIT);pass(this.depthProgram,true);', 'renderShadowMap(g,this,pass);')
sub('shadowActive:e.gl?!!e.shadowActive:false,','shadowActive:e.gl?!!e.shadowActive:false,shadowCacheBuilds:e.shadowCacheBuilds??null,shadowCacheHits:e.shadowCacheHits??null,shadowCacheReady:!!e.staticShadowFbo,shadowCacheError:e.shadowCacheError??null,')
p.write_bytes(s.encode());print('static shadow cache candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8');\nconst a=html.indexOf('function shadowStamp('),b=html.indexOf('class Engine{',a);\nconst render=new Function('cachedModel',html.slice(a,b)+';return renderShadowMap')(o=>o.matrix);\nconst mk=(depth)=>({depth:new Float32Array(depth),matrix:{},mesh:{},mat:{}});\nconst staticItems=[mk([.2,1,.5,1]),mk([1,.3,.4,.9])],moving=[mk([.1,.6,1,.8])];\nconst fbo=()=>({pixels:new Float32Array(4)});\nlet target,source,blits=0,fail=false,passes=[];\nconst g={FRAMEBUFFER:1,READ_FRAMEBUFFER:2,DRAW_FRAMEBUFFER:3,DEPTH_BUFFER_BIT:4,NEAREST:5,NO_ERROR:0,\n viewport(){},bindFramebuffer(type,f){if(type===1||type===3)target=f;if(type===1||type===2)source=f;},\n clear(){target.pixels.fill(1);},blitFramebuffer(){target.pixels.set(source.pixels);blits++;},getError(){return fail?1282:0;},deleteFramebuffer(){},deleteTexture(){}};\nconst e={shadowSize:2,fbo:fbo(),staticShadowFbo:fbo(),staticShadowDepth:{},staticShadowItems:staticItems,movingShadowItems:moving,renderList:[...staticItems,...moving],light:[1,0,0,1],shadowCacheBuilds:0,shadowCacheHits:0};\nfunction pass(p,depth,items){passes.push(items.length);for(const o of items){if(o.hidden||o.mat.noShadow)continue;for(let i=0;i<4;i++)target.pixels[i]=Math.min(target.pixels[i],o.depth[i]);}}\nfunction oracle(){return Array.from({length:4},(_,i)=>Math.min(1,...e.renderList.filter(o=>!o.hidden&&!o.mat.noShadow).map(o=>o.depth[i])));}\nfunction tick(){render(g,e,pass);assert.deepEqual(Array.from(e.fbo.pixels),oracle());}\ntick();assert.deepEqual(passes,[2,1]);assert.equal(e.shadowCacheBuilds,1);\nfor(let i=0;i<1000;i++){moving[0].depth[i%4]=(i%101)/100;tick();}\nassert.equal(e.shadowCacheHits,1000);assert.equal(e.shadowCacheBuilds,1);\nstaticItems[0].hidden=true;tick();assert.equal(e.shadowCacheBuilds,2);\nstaticItems[0].hidden=false;staticItems[1].matrix={};staticItems[1].depth[0]=.02;tick();assert.equal(e.shadowCacheBuilds,3);\ne.light[0]=2;tick();assert.equal(e.shadowCacheBuilds,4);\nstaticItems[0].mesh.dynamic=true;tick();assert.equal(passes.at(-1),3);staticItems[0].mesh.dynamic=false;\ne.shadowBlitVerified=false;fail=true;tick();assert.equal(e.staticShadowFbo,null);assert.equal(passes.at(-1),3);\ntick();assert.equal(passes.at(-1),3);\nassert.match(html,/staticShadowItems=this.renderList.filter/);\nassert.match(html,/renderShadowMap\\(g,this,pass\\)/);\nconsole.log(JSON.stringify({movingFrames:1000,cacheHits:1000,invalidations:3,blitFailureFallback:true,depthMismatch:0,actualGPU:false}));\n",str(p)],check=True)

"""PBR shader arithmetic optimization and finite grazing/degenerate handling."""
from pathlib import Path
import sys,hashlib
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='cc9b7d319d64b1a1e241ef22752cf7d921a63413b3c39462ae69e2ee3b389714'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
old="vec3 light(vec3 base,vec3 N,vec3 V,vec3 L,vec3 radiance,float rough,float metal){vec3 H=normalize(V+L);float nl=max(dot(N,L),0.),nv=max(dot(N,V),.001),nh=max(dot(N,H),0.),vh=max(dot(V,H),0.);float a=rough*rough,a2=a*a,d=a2/(PI*pow(nh*nh*(a2-1.)+1.,2.));float k=pow(rough+1.,2.)/8.;float g=nl/(nl*(1.-k)+k)*nv/(nv*(1.-k)+k);vec3 f0=mix(vec3(.04),base,metal),F=f0+(1.-f0)*pow(1.-vh,5.);return ((1.-F)*(1.-metal)*base/PI+d*g*F/max(4.*nl*nv,.001))*radiance*nl;}"
new="""// Material-invariant terms are prepared once per fragment, not per light.
vec3 light(vec3 base,vec3 N,vec3 V,vec3 L,vec3 radiance,vec3 f0,vec2 shape,float metal){
 float nl=max(dot(N,L),0.);if(nl<=0.)return vec3(0.);
 vec3 h=V+L;float h2=dot(h,h);vec3 H=h*inversesqrt(max(h2,1e-12));
 float nv=max(dot(N,V),.001),nh=clamp(dot(N,H),0.,1.),vh=clamp(dot(V,H),0.,1.);
 float a2=shape.x,k=shape.y;
 // Algebraically equivalent form avoids catastrophic cancellation at nh=1.
 float nh2=nh*nh,den=(1.-nh2)+nh2*a2;
 float d=a2/(PI*den*den);
 float g=nl/(nl*(1.-k)+k)*nv/(nv*(1.-k)+k);
 float x=1.-vh,x2=x*x,x5=x2*x2*x;
 vec3 F=f0+(1.-f0)*x5;
 return ((1.-F)*(1.-metal)*base/PI+d*g*F/max(4.*nl*nv,.001))*radiance*nl;
}"""
sub(old,new)
sub('vec3 L=normalize(vec3(-3.,6.,2.)-vP);float sh=', 'rough=clamp(rough,.045,1.);float metal=clamp(uMetal,0.,1.),r2=rough*rough,r1=rough+1.;vec2 shape=vec2(r2*r2,r1*r1*.125);vec3 f0=mix(vec3(.04),base,metal);vec3 L=normalize(vec3(-3.,6.,2.)-vP);float sh=')
# Five light invocations in the PBR shader only; economy shader unchanged.
assert s.count(',rough,uMetal)')==4
s=s.replace(',rough,uMetal)',',f0,shape,metal)')
sub('vec3 lp=vec3(j==0?-2.72:2.72,.82,-1.14)-vP;col+=light(base,N,V,normalize(lp),vec3(1.8,.85,.25)/(1.+dot(lp,lp)*1.8)', 'vec3 lp=vec3(j==0?-2.72:2.72,.82,-1.14)-vP;float dist2=dot(lp,lp);col+=light(base,N,V,lp*inversesqrt(max(dist2,1e-12)),vec3(1.8,.85,.25)/(1.+dist2*1.8)')
sub('vec3 Fp=vec3(-4.9,-.55,-4.12)-vP;col+=light(base,N,V,normalize(Fp),vec3(4.5,1.4,.32)*uFire/(1.+dot(Fp,Fp))', 'vec3 Fp=vec3(-4.9,-.55,-4.12)-vP;float fireDist2=dot(Fp,Fp);col+=light(base,N,V,Fp*inversesqrt(max(fireDist2,1e-12)),vec3(4.5,1.4,.32)*uFire/(1.+fireDist2)')
p.write_bytes(s.encode());print('PBR arithmetic candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8');\nconst a=html.indexOf('const FS='),b=html.indexOf('const ECONOMY_FS=',a),shader=html.slice(a,b);\nassert.match(shader,/float nh2=nh\\*nh,den=\\(1\\.-nh2\\)\\+nh2\\*a2/);\nassert.match(shader,/if\\(nl<=0\\.\\)return vec3\\(0\\.\\)/);\nassert.match(shader,/x5=x2\\*x2\\*x/);\nassert.equal((shader.match(/,f0,shape,metal\\)/g)||[]).length,4);\nconst dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};\nconst clamp=x=>Math.max(0,Math.min(1,x));\nfunction ref(base,N,V,L,r,metal){\n const H=norm(V.map((x,i)=>x+L[i])),nl=Math.max(dot(N,L),0),nv=Math.max(dot(N,V),.001),nh=Math.max(dot(N,H),0),vh=Math.max(dot(V,H),0),a=r*r,a2=a*a,d=a2/(Math.PI*Math.pow(nh*nh*(a2-1)+1,2)),k=Math.pow(r+1,2)/8,g=nl/(nl*(1-k)+k)*nv/(nv*(1-k)+k);\n return base.map(x=>{const f=.04*(1-metal)+x*metal,F=f+(1-f)*Math.pow(1-vh,5);return ((1-F)*(1-metal)*x/Math.PI+d*g*F/Math.max(4*nl*nv,.001))*nl;});\n}\nfunction candidate(base,N,V,L,r,metal){\n r=Math.max(.045,Math.min(1,r));metal=clamp(metal);\n const nl=Math.max(dot(N,L),0);if(nl<=0)return [0,0,0];\n const h=V.map((x,i)=>x+L[i]),H=h.map(x=>x/Math.sqrt(Math.max(dot(h,h),1e-12))),nv=Math.max(dot(N,V),.001),nh=clamp(dot(N,H)),vh=clamp(dot(V,H)),r2=r*r,a2=r2*r2,k=(r+1)*(r+1)*.125,nh2=nh*nh,den=(1-nh2)+nh2*a2,d=a2/(Math.PI*den*den),g=nl/(nl*(1-k)+k)*nv/(nv*(1-k)+k),x=1-vh,x2=x*x,x5=x2*x2*x;\n return base.map(c=>{const f=.04*(1-metal)+c*metal,F=f+(1-f)*x5;return ((1-F)*(1-metal)*c/Math.PI+d*g*F/Math.max(4*nl*nv,.001))*nl;});\n}\nlet seed=39211;const rand=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296};const vec=()=>norm([rand()-.5,rand()-.5,rand()-.5]);\nlet max=0,backfaces=0;\nfor(let i=0;i<50000;i++){\n const base=[rand(),rand(),rand()],N=vec(),V=vec(),L=vec(),r=.045+rand()*.955,m=rand();\n const x=ref(base,N,V,L,r,m),y=candidate(base,N,V,L,r,m);\n for(let j=0;j<3;j++){const e=Math.abs(x[j]-y[j]);assert(Number.isFinite(y[j])&&e<=1e-8*Math.max(1,Math.abs(x[j])));max=Math.max(max,e);}\n if(dot(N,L)<0){backfaces++;assert.deepEqual(y,[0,0,0]);}\n}\nfor(const rough of [0,.0001,.045,1])for(const L of [[0,1,0],[0,-1,0],[1,0,0]])for(const V of [[0,1,0],[0,-1,0],[1,0,0]])assert(candidate([1,1,1],[0,1,0],V,L,rough,1).every(x=>Number.isFinite(x)&&x>=0));\nconsole.log(JSON.stringify({randomCases:50000,backfaces,degenerateCases:36,maxAbsoluteError:max,actualShaderExecution:false}));\n",str(p)],check=True)

"""Single closed GPU card mesh: front artwork, back artwork, paper core."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='bf504e45f6ee42af4bae80f12feedea3beab770cbe0573e0cdb28ecf5491241f'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
sub('out vec4 vShadow;void main(){mat4 M=', 'out vec4 vShadow;out float vCardSide;void main(){vCardSide=aN[1];mat4 M=')
sub('uniform sampler2D uMap,uDepth,uNormalMap,uRoughMap;', 'uniform sampler2D uMap,uDepth,uNormalMap,uRoughMap,uCardBack;in float vCardSide;uniform float uCardOn;')
sub('uniform sampler2D uMap;\nout vec4 frag;', 'uniform sampler2D uMap,uCardBack;in float vCardSide;uniform float uCardOn;\nout vec4 frag;')
# Each face is already split into vertices with identical local face normals;
# world rotation and vertex bending therefore cannot swap the artwork.
fn="""if(uCardOn>.5){if(vCardSide>.5)base*=pow(texture(uMap,vUV).rgb,vec3(2.2));else if(vCardSide<-.5)base*=pow(texture(uCardBack,vUV).rgb,vec3(2.2));else base=vec3(.82,.73,.57);}else if(uTex>.5)base*=pow(texture(uMap,vUV).rgb,vec3(2.2));"""
a='if(uTex>.5)base*=pow(texture(uMap,vUV).rgb,vec3(2.2));'
assert s.count(a)==2
s=s.replace(a,fn)
sub('rough=clamp(rough,.045,1.);float metal=', 'if(uCardOn>.5)rough=vCardSide>.5?.43:vCardSide<-.5?.49:.78;rough=clamp(rough,.045,1.);float metal=')
sub('float gloss=pow(max(dot(N,H),0.),mix(40.,6.,uRough));','float rough=uCardOn>.5?(vCardSide>.5?.43:vCardSide<-.5?.49:.78):uRough;float gloss=pow(max(dot(N,H),0.),mix(40.,6.,rough));')
sub("this.uni(p,'uMap','uniform1i',0);","this.uni(p,'uMap','uniform1i',0);this.uni(p,'uCardBack','uniform1i',4);")
sub("if(!depth){let m=o.mat;this.uni(p,'uColor'", "if(!depth){let m=o.mat;this.uni(p,'uCardOn','uniform1f',o.cardBack?1:0);if(o.cardBack)bindTexture(4,o.cardBack);this.uni(p,'uColor'")
# CPU renderer retains its current three-surface draw path.
old="""function cardObj(){let body=add('card',[0,0,0],[.54,.018,.80],paper),top=add('card',[0,0,0],[.535,.001,.795],faceMat(-1)),bottom=add('card',[0,0,0],[.535,.001,.795],faceMat(-1));return {body,top,bottom};}"""
new="""function cardObj(){
 const body=add('card',[0,0,0],[.54,.018,.80],paper);
 if(e.gl){body.cardBack=faceMat(-1).tex;body.mat=faceMat(-1);return {body,parts:[body]};}
 const top=add('card',[0,0,0],[.535,.001,.795],faceMat(-1)),bottom=add('card',[0,0,0],[.535,.001,.795],faceMat(-1));
 top.faceSide=1;bottom.faceSide=-1;return {body,top,bottom,parts:[body,top,bottom]};
}"""
sub(old,new)
sub('for(let m of [o.body,o.top,o.bottom])m.group=i;o.top.faceSide=1;o.bottom.faceSide=-1;', 'for(let m of o.parts)m.group=i;')
sub('for(let m of [o.body,o.top,o.bottom]){m.hidden=false;', 'for(let m of o.parts){m.hidden=false;')
sub('o.top.p[1]+=.010*Math.cos(rx);', 'if(o.body.cardBack){o.body.mat=faceMat(face);return;}o.top.p[1]+=.010*Math.cos(rx);')
old='[pool[n].body,pool[n].top,pool[n].bottom]'
assert s.count(old)==2,s.count(old)
s=s.replace(old,'pool[n].parts')
sub('getRigBufferStats:()=>', 'getCardMeshStats:()=>({pool:pool.length,meshObjects:pool.reduce((sum,o)=>sum+o.parts.length,0),gpuSingleMesh:!!e.gl}),getRigBufferStats:()=>')
sub('rigGpuFigures:figures.filter(o=>!!o.rigPalette).length,','cardMeshObjects:pool.reduce((sum,o)=>sum+o.parts.length,0),rigGpuFigures:figures.filter(o=>!!o.rigPalette).length,')
p.write_bytes(s.encode());print('single mesh card candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e",'const fs=require(\'node:fs\'),assert=require(\'node:assert/strict\');\nconst html=fs.readFileSync(process.argv[1],\'utf8\');\nconst a=html.indexOf(\'function cardObj(){\'),b=html.indexOf("const saveKey=",a);\nassert(a>=0&&b>a);\nconst app=html.slice(a,b);\nconst faceMaterials=Array.from({length:54},(_,i)=>({tex:{id:i-1},color:[1,1,1]}));\nconst spawn=gl=>{\n const items=[],e={gl},paper={color:[.92,.83,.64]};\n const add=(mesh,p,s,mat)=>{const o={mesh,p,s,mat};items.push(o);return o;};\n const {pool,place}=new Function(\'e\',\'add\',\'paper\',\'faceMat\',app+\';return {pool,place}\')(e,add,paper,c=>faceMaterials[c+1]);\n return {items,pool,place,paper};\n};\nlet checks=0;\nfor(const flag of [true,false]){\n const {items,pool,place,paper}=spawn(flag);\n assert.equal(pool.length,54);assert.equal(items.length,54*(flag?1:3));\n for(let i=0;i<54;i++){\n  const card=pool[i];\n  for(const face of [-1,0,12,26,51,52]){\n   const p=[i*.01,.2,-.5],ry=face*.05,rx=face*.08,bend=.05;\n   place(card,p,ry,face,rx,bend);\n   assert.equal(card.face,face);assert.deepEqual(card.body.p,p);\n   assert(card.parts.every(o=>!o.hidden&&o.ry===ry&&o.rx===rx&&o.bend===bend&&o.group===i));\n   if(flag){assert.equal(card.body.mat.tex.id,face);assert.equal(card.body.cardBack.id,-1);}\n   else{assert.equal(card.body.mat,paper);assert.equal(card.top.mat.tex.id,face);assert.equal(card.bottom.mat.tex.id,-1);}\n   for(const o of card.parts)o.hidden=true;\n   place(card,p,ry,face,rx,bend);assert(card.parts.every(o=>!o.hidden));\n   checks++;\n  }\n }\n}\nconst v0=html.indexOf(\'const VS=\'),v1=html.indexOf(\'const FS=\',v0);const vs=new Function(html.slice(v0,v1)+\';return {VS,RIG_VS}\')();\nfor(const v of Object.values(vs))assert.match(v,/vCardSide=aN\\[1\\]/);\nconst f0=html.indexOf(\'const FS=\'),f1=html.indexOf(\'const DS=\',f0);const fsText=html.slice(f0,f1);\nassert.equal((fsText.match(/vCardSide<-\\.5\\)base\\*=pow\\(texture\\(uCardBack/g)||[]).length,2);\nassert.equal((html.match(/for\\((?:const|let) m of pool\\[n\\]\\.parts\\)m\\.hidden=true/g)||[]).length,2);\nassert.match(html,/if\\(o\\.cardBack\\)bindTexture\\(4,o\\.cardBack\\)/);\nconsole.log(JSON.stringify({poseChecks:checks,gpuPoolMeshes:54,cpuPoolMeshes:162,drawsPerVisibleCardBefore:3,drawsPerVisibleCardAfter:1,frontAndBackIdentity:\'pass\',actualGPU:false}));\n',str(p)],check=True)

"""Distinct, smoothly blended character tells based only on public noisy signals."""
from pathlib import Path
import sys,hashlib
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='052e37224d7cf7e1e301accc7426c92a7662168d723c61dde493359e8e6a45bc'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helper="""// Presentation-only: no access to cards, state, seed, or difficulty.
// The envelope has zero velocity at both endpoints, preserving idle motion.
function tellMotion(profile,signal,phase){
 const p=clamp(phase),e=p===0||p===1?0:Math.sin(Math.PI*p)**2;
 const f=signal===1?1:.14,amp=e*f,twice=Math.sin(2*Math.PI*p)*amp;
 let yaw=0,nod=0,tilt=0,lift=0,prop=0,arms=0;
 if(profile==='thief'){yaw=-.36*amp;nod=-.04*amp;tilt=.09*amp;lift=.007*amp;prop=.13*twice;}
 else if(profile==='yuzuko'){yaw=.06*amp;nod=.19*amp;tilt=-.025*amp;lift=-.011*amp;prop=.12*twice;arms=.065*amp;}
 else if(profile==='tomao'){yaw=.18*amp;nod=.06*amp+.025*twice;tilt=-.18*amp;lift=.004*amp;prop=.08*twice;arms=.09*amp;}
 return {yaw,nod,tilt,lift,prop,arms,blink:signal===1&&e>0&&(profile==='thief'?p>.32&&p<.45:profile==='yuzuko'?p>.49&&p<.63:p>.22&&p<.34)};
}
"""
sub("function motion(data,base,t,mode='idle'",helper+"function motion(data,base,t,mode='idle'")
sub("const loop=mode==='idle'&&Number.isFinite(context?.loopPhase)", "const tell=context?.tell||null,idling=mode==='idle'||!!tell,loop=idling&&Number.isFinite(context?.loopPhase)")
sub("if(mode==='idle'){nod+=.014", "if(idling){nod+=.014")
sub("if(context&&(mode==='draw'||mode==='react')){const strength=", "if(context&&!tell&&(mode==='draw'||mode==='react')){const strength=")
sub(" for(const part of data.parts){\n  let rx=0", """ if(tell){nod+=tell.nod;tilt+=tell.tilt;lift+=tell.lift;const c=Math.cos(tell.yaw),s=Math.sin(tell.yaw);hm=multiply([c,0,s,0,1,0,-s,0,c],matrix(nod,tilt));}
 for(const part of data.parts){
  let rx=0""")
sub("if(context&&(g==='armL'||g==='armR')", "if(context&&!tell&&(g==='armL'||g==='armR')")
sub("  const attach=g==='head'||g==='leaf',p=part.pivot", """  if(tell){
   if(g==='leaf'||g==='propLeaf'||g==='bundle')rz+=tell.prop;
   if(g==='armL'||g==='armR'){rx-=tell.arms;rz+=(g==='armL'?1:-1)*tell.arms*.5;}
  }
  const attach=g==='head'||g==='leaf',p=part.pivot""")
sub('const api={decode,motion,blink,choreography', 'const api={decode,motion,tellMotion,blink,choreography')
# Reuse the same public observation window for motion and eye texture.
sub('function updateFaces(t){for(let i=0;i<figures.length;i++){', """function observing(t,i){return !flight&&!deal&&active&&state.turn===0&&state.loser===null&&observed>=0&&observedStep===state.steps&&R.next(state,0)===i+1&&t>=observeAt&&t-observeAt<1000;}
function updateFaces(t){for(let i=0;i<figures.length;i++){""")
sub('NoirRig.blink(t,i);let face=', "(NoirRig.blink(t,i)||(observing(t,i)&&NoirRig.tellMotion(o.profile,R.publicTells(state)[observed],(t-observeAt)/1000).blink));let face=")
sub('watch=!flight&&!deal&&active&&state.turn===0&&state.loser===null&&observed>=0&&observedStep===state.steps&&R.next(state,0)===i+1&&t-observeAt<1000,','watch=observing(t,i),')
old="if(watch){const signal=R.publicTells(state)[observed],phase=Math.max(0,Math.min(1,(t-observeAt)/1000)),gesture=signal?Math.sin(Math.PI*phase):.12*Math.sin(Math.PI*phase),yaw=[0,-.40,.18,.36][i+1];time=e.gl?phase:Math.round(phase*8)/8;context={yaw,gesture:e.gl?gesture:NoirRig.gestureSample(gesture,8)};}"
new="""if(watch){const signal=R.publicTells(state)[observed],phase=Math.max(0,Math.min(1,(t-observeAt)/1000)),p=e.gl?phase:Math.round(phase*12)/12,loopPhase=NoirRig.idlePhase(t/1000+i*.48,e.gl?0:32);time=loopPhase*NoirRig.idlePeriod;context={loopPhase,tell:NoirRig.tellMotion(o.profile,signal,p),tellKey:signal+':'+p+':'+loopPhase};}"""
sub(old,new)
sub("context.gesture:'');if(o.poseKey===key)", "context.gesture:'')+(context?.tellKey!==undefined?':tell:'+context.tellKey:'');if(o.poseKey===key)")
sub("['','視線をそらす','小さくうつむく','首を傾ける'][q]", "['','視線をそらし、柚子の袋が揺れる','小さくうつむき、葉が揺れる','首を傾け、肩が動く'][q]")
p.write_bytes(s.encode());print('character tell candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8');\nconst a=html.indexOf('/* Pure articulated part animation.'),b=html.indexOf('/* Screen-space card selection',a);\nconst rig=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nconst s=html.indexOf('globalThis.NoirCharacters=')+'globalThis.NoirCharacters='.length,z=html.indexOf('</script>',s);\nconst models=new Function('return '+html.slice(s,z).trim().replace(/;\\s*$/,''))();\nlet cases=0,endpoints=0,max=0,endpointError=0,blinkProfiles=0;\nconst signatures=[];\nfor(const [name,data] of Object.entries(models)){\n const base=rig.decode(data),palette=new Float32Array(data.parts.length*16);\n signatures.push(rig.tellMotion(name,1,.5));\n let blinkSeen=false;\n for(const signal of [0,1])for(let i=0;i<=24;i++){\n  const p=i/24,loopPhase=.32+p*.12,time=loopPhase*rig.idlePeriod,tell=rig.tellMotion(name,signal,p),ctx={loopPhase,tell};\n  assert(Object.entries(tell).every(([k,v])=>k==='blink'?typeof v==='boolean':Number.isFinite(v)&&Math.abs(v)<.5));\n  if(!signal)assert(!tell.blink);else blinkSeen||=tell.blink;\n  const actual=rig.motion(data,base,time,'react',name,ctx);\n  rig.motion(data,base,time,'react',name,ctx,null,palette);\n  if(i===0||i===24){\n   const idle=rig.motion(data,base,time,'idle',name,{loopPhase});\n   for(let j=0;j<actual.length;j++)endpointError=Math.max(endpointError,Math.abs(actual[j]-idle[j]));\n   endpoints++;\n  }\n  data.parts.forEach((part,j)=>{const m=palette.subarray(j*16,j*16+16);\n   for(let k=part.start*8;k<(part.start+part.count)*8;k+=8)for(let c=0;c<3;c++){\n    const x=m[c]*base[k]+m[4+c]*base[k+1]+m[8+c]*base[k+2]+m[12+c];\n    const d=Math.abs(x-actual[k+c]);assert(d<1e-6);max=Math.max(max,d);\n   }\n  });cases++;\n }\n assert(blinkSeen);blinkProfiles++;\n const weak=rig.tellMotion(name,0,.5),strong=rig.tellMotion(name,1,.5);\n assert(Math.hypot(strong.yaw,strong.nod,strong.tilt)>5*Math.hypot(weak.yaw,weak.nod,weak.tilt));\n}\nassert.equal(endpointError,0);assert.equal(new Set(signatures.map(JSON.stringify)).size,3);\nconst start=html.indexOf('function tellMotion('),end=html.indexOf('function motion(',start);\nassert(!/state\\.|\\.hands|\\bJOKER\\b|publicTells/.test(html.slice(start,end)));\nassert.match(html,/tellMotion\\(o\\.profile,signal,p\\)/);\nassert.match(html,/tellKey!==undefined/);\nconsole.log(JSON.stringify({models:3,publicSignalCases:cases,continuousEndpoints:endpoints,endpointError,maxPaletteError:max,distinctProfiles:3,blinkProfiles,hiddenHandAccess:false}));\n",str(p)],check=True)

"""Continuous card draw, flip, and two-card placement choreography."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='fb45b729090ae35c5bcc2e063b70640642c4b0550638acf857e7445a9d8b352c'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helper="""// Pure presentation interpolation; receives already-committed visual card data.
function cardFlightPose(f,t){
 const u=clamp(t),ch=choreography(u,f.paired),phase=ch.phase,a=ch.travel;
 const lerp=(from,to,q)=>from.map((x,i)=>x+(to[i]-x)*q);
 const turn=(from,to,q)=>from+Math.atan2(Math.sin(to-from),Math.cos(to-from))*q;
 const bell=q=>q===0||q===1?0:Math.sin(Math.PI*q)**2;
 const peel=smooth(phase/.16)*(1-smooth((phase-.12)/.20));
 let p=lerp(f.from,f.receive,a),rot=turn(f.rot,f.endRot,a);
 const dx=f.receive[0]-f.from[0],dz=f.receive[2]-f.from[2],len=Math.hypot(dx,dz)||1;
 const side=.085*bell(a);
 p[0]+=-dz/len*side;p[2]+=dx/len*side;
 p[1]+=.11*peel+.38*bell(a);
 const flip=smooth((phase-.20)/.56);
 let rx=f.player===0?Math.PI*(1-flip)-.10*peel:.20*bell(a)+.10*peel;
 let bend=.041*peel+.055*bell(a),mate=null;
 if(f.paired){
  const face=f.player===0?f.mate:-1;
  mate={p:f.mateFrom.slice(),rot:f.mateRot,rx:0,bend:0,face};
  if(u>=.65){
   const q=clamp((u-.65)/.35),d=smooth(q),m=smooth((q-.12)/.88);
   p=lerp(f.receive,f.to,d);p[1]+=.24*bell(d);
   rot=turn(f.endRot,f.pileRot,d);rx=.12*bell(d);bend=.045*bell(d);
   mate.p=lerp(f.mateFrom,f.to,m);mate.p[1]+=.24*bell(m)+.023*m;
   mate.rot=turn(f.mateRot,f.pileRot,m);mate.rx=-.10*bell(m);mate.bend=.035*bell(m);
  }
 }
 return {ch,drawn:{p,rot,rx,bend,face:f.player===0?f.card:-1},mate};
}
"""
sub('function lookYaw(origin,rotation,target){',helper+'function lookYaw(origin,rotation,target){')
sub('const api={decode,motion,tellMotion,blink,choreography,','const api={decode,motion,tellMotion,blink,choreography,cardFlightPose,')
a=s.index('if(flight){let t=Math.min(1,Math.max(0,(now-flight.start)/flight.duration)),ch=NoirRig.choreography(t,flight.paired),a=ch.travel,')
b=s.index('if(t>=1){finishFlight(flight);}',a)
s=s[:a]+"""if(flight){let t=Math.min(1,Math.max(0,(now-flight.start)/flight.duration)),pose=NoirRig.cardFlightPose(flight,t),ch=pose.ch;
if(pose.mate){const m=pose.mate;place(pool[n++],m.p,m.rot,m.face,m.rx,m.bend);}
if(!flight.pickSound&&ch.phase>.06){flight.pickSound=true;sound('draw');}
if(!flight.landSound&&(flight.paired?ch.discard>.95:ch.travel>.95)){flight.landSound=true;sound(flight.paired?'pair':'land');}
const d=pose.drawn;place(pool[n++],d.p,d.rot,d.face,d.rx,d.bend);"""+s[b:]
# The declared face stays concealed for all CPU moves, even when the card rotates.
p.write_bytes(s.encode());print('card flight candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8');\nconst a=html.indexOf('/* Pure articulated part animation.'),b=html.indexOf('/* Screen-space card selection',a);\nconst rig=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nconst distance=(a,b)=>Math.hypot(...a.map((x,i)=>x-b[i]));\nconst angle=(a,b)=>Math.abs(Math.atan2(Math.sin(a-b),Math.cos(a-b)));\nlet cases=0,joins=0,maxJump=0,maxJoin=0;\nfor(const paired of [false,true])for(let player=0;player<4;player++)for(const card of [0,17,52]){\n const f={from:[-2.4,.16,-.4],receive:[1.1,.16,1.7],to:[.11,.31,.04],rot:3.1,endRot:-2.8,pileRot:.8,mateRot:1.9,mateFrom:[.8,.16,1.6],player,card,paired,mate:34};\n const first=rig.cardFlightPose(f,0),last=rig.cardFlightPose(f,1);\n assert(distance(first.drawn.p,f.from)<1e-10);assert(distance(last.drawn.p,paired?f.to:f.receive)<1e-10);\n assert(angle(first.drawn.rot,f.rot)<1e-10);assert(angle(last.drawn.rot,paired?f.pileRot:f.endRot)<1e-10);\n assert.equal(first.drawn.rx,player===0?Math.PI:0);assert.equal(last.drawn.rx,0);assert.equal(first.drawn.bend,0);assert.equal(last.drawn.bend,0);\n if(paired){assert(distance(first.mate.p,f.mateFrom)<1e-10);assert(distance(last.mate.p,[f.to[0],f.to[1]+.023,f.to[2]])<1e-10);\n  const l=rig.cardFlightPose(f,.65-1e-6),r=rig.cardFlightPose(f,.65+1e-6);\n  const jump=Math.max(distance(l.drawn.p,r.drawn.p),angle(l.drawn.rot,r.drawn.rot),Math.abs(l.drawn.rx-r.drawn.rx),distance(l.mate.p,r.mate.p));assert(jump<1e-6);maxJoin=Math.max(maxJoin,jump);joins++;\n }\n let prev=first;\n for(let i=0;i<=1000;i++){\n  const p=rig.cardFlightPose(f,i/1000);\n  assert(p.drawn.p.every(Number.isFinite));assert(p.drawn.bend>=0&&p.drawn.bend<.1);assert(p.drawn.p[1]>=Math.min(f.from[1],f.receive[1],f.to[1])-1e-8);\n  assert.equal(p.drawn.face,player===0?card:-1);\n  if(paired)assert.equal(p.mate.face,player===0?f.mate:-1);\n  const jump=distance(p.drawn.p,prev.drawn.p);assert(jump<.03);maxJump=Math.max(maxJump,jump);prev=p;cases++;\n }\n}\nassert.match(html,/NoirRig\\.cardFlightPose\\(flight,t\\)/);\nassert.match(html,/pose\\.mate/);\nassert.match(html,/finishFlight\\(flight\\)/);\nconsole.log(JSON.stringify({trajectorySamples:cases,pairedJoins:joins,maxJoin,maxStepDistance:maxJump,concealedCPUArtwork:true}));\n",str(p)],check=True)

"""Frame-rate independent selection feedback and continuous flight handoff."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='efe5d0d56a2c8802732762e680b8601b70f0f2a2c046e4f86bd95432886cc0af'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helper="""// Visual preview tracks only public slot indices; no card values or rule mutation.
function cardPreview(){
 let owner=null,turn=-1,target=-1,last=null,values=new Map();
 const matches=(o,s,q)=>owner===o&&turn===s&&target===q;
 return {
  matches,
  step(o,s,q,selected,now,reduced=false){
   let changed=false;
   if(!matches(o,s,q)){changed=values.size>0;values.clear();owner=o;turn=s;target=q;last=null;}
   const dt=last===null?16:clamp(now-last,0,100);last=now;
   if(selected>=0&&!values.has(selected))values.set(selected,0);
   const alpha=1-Math.exp(-dt/45);
   for(const [i,old] of values){
    const goal=i===selected?(reduced?.065:.14):0;
    let value=reduced?goal:old+(goal-old)*alpha;
    if(Math.abs(value-goal)<.0005)value=goal;
    changed||=value!==old;
    if(value===0&&goal===0)values.delete(i);else values.set(i,value);
   }
   return changed;
  },
  height(i){return values.get(i)||0;},
  snapshot(o,s,q){return matches(o,s,q)?new Map(values):new Map();},
  reset(){owner=null;turn=-1;target=-1;last=null;values.clear();}
 };
}
function pickPreviewCard(point,targets,project,padding){
 // Prefer stable base hit regions, then the visible raised silhouette.
 const base=pickCard(point,targets,project,padding);if(base>=0)return base;
 return pickCard(point,targets.filter(t=>t.displayP).map(t=>({...t,p:t.displayP})),project,padding);
}
"""
sub('function pointerSelection(){',helper+'function pointerSelection(){')
sub('const api={cardQuad,segmentDistance,polygonDistance,pickCard,pointerSelection}', 'const api={cardQuad,segmentDistance,polygonDistance,pickCard,pickPreviewCard,cardPreview,pointerSelection}')
sub("let layoutState=null,layoutKey='',layoutBuilds=0,layoutSkips=0;", "const previewMotion=NoirInteraction.cardPreview();let layoutState=null,layoutKey='',layoutBuilds=0,layoutSkips=0;")
sub("const now=performance.now(),dynamic=!!(flight||deal),key=", "const now=performance.now(),previewTarget=playable()?R.next(state,0):-1,previewChanged=previewMotion.step(state,state.steps,previewTarget,previewTarget>=0?hover:-1,now,!!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches),dynamic=!!(flight||deal||previewChanged),key=")
sub("if(active&&state.turn===0&&p===R.next(state,0)&&i===hover)pos[1]+=.13;", "if(p===previewTarget)pos[1]+=previewMotion.height(i);")
sub("targets.push({i,p:slot(p,i,count).p,rot});", "targets.push({i,p:slot(p,i,count).p,rot,displayP:previewMotion.height(i)>0?pos:null});")
sub("function perform(i){selection.cancel();hover=-1;let p=state.turn,q=R.next(state,p);if(q<0||!Number.isInteger(i)||i<0||i>=state.hands[q].length)return;let before=", "function perform(i){let p=state.turn,q=R.next(state,p);if(q<0||!Number.isInteger(i)||i<0||i>=state.hands[q].length)return;const lifted=p===0?previewMotion.snapshot(state,state.steps,q):new Map();selection.cancel();hover=-1;previewMotion.reset();let before=")
sub("from=slot(q,i,state.hands[q].length),mateIndex=", "from=slot(q,i,state.hands[q].length),mateIndex=") if False else None
sub("let a=R.draw(state,i),receive=", "from.p[1]+=lifted.get(i)||0;let a=R.draw(state,i),receive=")
sub("handPlan:NoirRig.handTransition(before,state.hands,p,q,card,a.out.find(x=>x!==card),slot),", "handPlan:NoirRig.handTransition(before,state.hands,p,q,card,a.out.find(x=>x!==card),slot).map(v=>{if(v.player===q)v.from.p[1]+=lifted.get(before[q].indexOf(v.card))||0;return v;}),")
sub("return NoirInteraction.pickCard(point(ev),targets,p=>e.project(p),", "return NoirInteraction.pickPreviewCard(point(ev),targets,p=>e.project(p),")
sub("b.onpointerenter=()=>{hover=i;};b.onpointerleave=()=>hover=-1;", "b.onpointerenter=()=>{if(playable())showHover(i);};b.onpointerleave=()=>{if(hover===i)showHover(-1);};b.onfocus=()=>{if(playable())showHover(i);};b.onblur=()=>{if(hover===i)showHover(-1);};")
sub("getCardMeshStats:()=>", "getCardPreview:()=>({selected:hover,lift:previewMotion.height(hover)}),getCardMeshStats:()=>")
p.write_bytes(s.encode());print('card preview candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8');\nconst a=html.indexOf('/* Screen-space card selection'),b=html.indexOf('})(globalThis);',a)+len('})(globalThis);');\nfunction len(s){return s.length}\nconst api=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nconst owner={},other={};\nconst p=api.cardPreview();\nlet last=0,samples=0;\nfor(let i=0;i<60;i++){p.step(owner,1,2,3,i*1000/60);const h=p.height(3);assert(h>=last&&h<=.14);last=h;samples++;}\nassert.equal(last,.14);assert.equal(p.step(owner,1,2,3,1010),false);\np.step(owner,1,2,4,1020);assert(p.height(3)<.14&&p.height(4)>0);\nconst snapshot=p.snapshot(owner,1,2);assert(snapshot.get(3)>0&&snapshot.get(4)>0);\nassert.equal(p.snapshot(other,1,2).size,0);\np.reset();assert.equal(p.height(3),0);assert(snapshot.get(3)>0);\nfor(let i=0;i<90;i++){p.step(owner,2,1,2,i*16);samples++;}\nassert.equal(p.height(2),.14);\nfor(let i=0;i<90;i++){p.step(owner,2,1,-1,1500+i*16);samples++;}\nassert.equal(p.height(2),0);\np.step(owner,3,1,1,4000,true);assert.equal(p.height(1),.065);\np.step(other,3,1,-1,4010,true);assert.equal(p.height(1),0);\n// Equal initial condition; elapsed-time interpolation is refresh-rate independent.\nfunction after(hz){const q=api.cardPreview();q.step(owner,1,2,3,0);for(let i=1;i<=hz*.2;i++)q.step(owner,1,2,3,i*1000/hz);return q.height(3);}\nassert(Math.abs(after(60)-after(120))<1e-12);\nconst project=p=>[100*p[0],100*p[2]-100*p[1]];\nconst targets=[{i:0,p:[0,0,0],rot:0,displayP:[0,.14,0]},{i:1,p:[.6,0,0],rot:0,displayP:null}];\nassert.equal(api.pickPreviewCard([0,0],targets,project,0),0);\nassert.equal(api.pickPreviewCard([0,-50],targets,project,0),0);\nassert.equal(api.pickPreviewCard([60,0],targets,project,0),1);\nassert.equal(api.pickPreviewCard([200,200],targets,project,0),-1);\nassert.match(html,/from\\.p\\[1\\]\\+=lifted\\.get\\(i\\)\\|\\|0/);\nassert.match(html,/v\\.from\\.p\\[1\\]\\+=lifted\\.get\\(before\\[q\\]\\.indexOf\\(v\\.card\\)\\)/);\nassert.match(html,/b\\.onfocus=\\(\\)=>\\{if\\(playable\\(\\)\\)showHover\\(i\\);\\}/);\nconsole.log(JSON.stringify({samples,refreshRates:[60,120],smoothSwitch:true,stableHitRegions:true,raisedHitRegion:true,reducedMotion:true,flightHandoff:true,hiddenData:false}));\n",str(p)],check=True)

"""Original procedural card foley, bounded voice pool and motion-linked cues."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]); raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='1be5357000a254e92134d451118cdf1ad7303ebf3911dfc2b38f62d703b25a87'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helper="""/* Original procedural card Foley: no external assets or gameplay RNG. */
const NoirFoley=(()=>{
 const durations={draw:.16,slide:.18,land:.115,pair:.24,shuffle:.36,deal:.085};
 const sat=x=>Math.max(0,Math.min(1,x));
 function render(kind,rate,variant){
  if(!Object.prototype.hasOwnProperty.call(durations,kind)||!Number.isFinite(rate)||rate<8000||rate>192000)throw Error('foley parameters');
  let seed=(0x91e10da5^((variant+1)*0x9e3779b9)^kind.charCodeAt(0))>>>0;
  const noise=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/2147483648-1;};
  const out=new Float32Array(Math.ceil(rate*durations[kind]));
  let low=0,prev=0;const lp=1-Math.exp(-2*Math.PI*1150/rate);
  const env=(t,start,attack,decay)=>{let x=t-start;return x<0?0:sat(x/attack)*Math.exp(-x/decay);};
  for(let i=0;i<out.length;i++){
   const t=i/rate,n=noise();low+=lp*(n-low);
   const fine=n-low,grain=.64*fine+.36*(n-prev);prev=n;
   const body=(f,d)=>Math.sin(2*Math.PI*f*t)*Math.exp(-t/d)*sat(t/.0015);
   let v=0;
   if(kind==='draw')v=grain*(.29*env(t,0,.004,.038)+.22*env(t,.055,.006,.028))+.10*low*env(t,.008,.004,.035);
   if(kind==='slide')v=(.25*grain+.1*low)*env(t,0,.016,.06)*(.64+.36*Math.sin(2*Math.PI*(28+variant*3)*t)**2);
   if(kind==='land'||kind==='deal')v=.32*low*env(t,0,.001,.014)+.16*grain*env(t,0,.0008,.008)+.13*body(185+variant*17,.019)+.06*body(460+variant*23,.012);
   if(kind==='pair')v=.25*low*(env(t,0,.002,.02)+env(t,.034,.001,.025))+.21*grain*(env(t,0,.001,.013)+env(t,.034,.001,.02))+.09*body(210+variant*11,.024)+.045*Math.sin(2*Math.PI*420*t)*env(t,.034,.002,.025);
   if(kind==='shuffle'){for(let j=0;j<12;j++){let st=j*.022+(j%3)*.002;v+=(.11*grain+.06*low)*env(t,st,.0018,.013);}}
   out[i]=v*sat(t/.001)*sat((out.length-1-i)/(rate*.008));
  }
  return out;
 }
 function cues(track,t,list,maxAge=.14){
  const prior=track.audioPhase??-1;track.audioPhase=Math.max(prior,t);
  return list.filter(c=>c.at>prior&&c.at<=t&&t-c.at<=maxAge);
 }
 function spatial(p){const x=p?.[0]??0,z=p?.[2]??0;return {pan:Math.max(-.85,Math.min(.85,x/3.7)),gain:1/(1+.11*Math.hypot(x,z-1.6))};}
 function flightCues(f,t){const split=f.paired?.65:1;return cues(f,t,[{at:.055*split,kind:'draw',p:f.from},{at:.38*split,kind:'slide',p:f.receive},{at:.92*split,kind:'land',p:f.receive},...(f.paired?[{at:.96,kind:'pair',p:f.to}]:[])],Math.min(.14,110/f.duration));}
 return {render,cues,spatial,flightCues,durations};
})();
"""
sub('let audio,musicBus,musicTimer;const soundBuffers=new Map();',helper+'let audio,musicBus,musicTimer,foleyBus,foleyVariant=0;const soundBuffers=new Map(),foleyVoices=new Set();const foleyStats={played:0,peakVoices:0,skipped:0};')
a=s.index("function sound(kind='draw')");b=s.index('let quoteTimer=null;',a)
s=s[:a]+"""function sound(kind='draw',p=[0,0,0]){
 if(!settings.sound||document.hidden||!audio||audio.state!=='running')return;
 if(foleyVoices.size>=8){foleyStats.skipped++;return;}
 try{
  if(!foleyBus){foleyBus=audio.createGain();foleyBus.gain.value=.52;foleyBus.connect(audio.destination);}
  const variant=foleyVariant++%4,key=kind+':'+variant;let n=soundBuffers.get(key);
  if(!n){const samples=NoirFoley.render(kind,audio.sampleRate,variant);n=audio.createBuffer(1,samples.length,audio.sampleRate);n.getChannelData(0).set(samples);soundBuffers.set(key,n);}
  const src=audio.createBufferSource(),g=audio.createGain(),sp=NoirFoley.spatial(p);g.gain.value=sp.gain;src.buffer=n;src.connect(g);
  const pan=typeof audio.createStereoPanner==='function'?audio.createStereoPanner():null;
  if(pan){pan.pan.value=sp.pan;g.connect(pan).connect(foleyBus);}else g.connect(foleyBus);
  const cleanup=()=>{foleyVoices.delete(src);src.disconnect();g.disconnect();if(pan)pan.disconnect();};
  src.onended=cleanup;foleyVoices.add(src);try{src.start();}catch(err){cleanup();throw err;}foleyStats.played++;foleyStats.peakVoices=Math.max(foleyStats.peakVoices,foleyVoices.size);
 }catch{}
}
function stopFoley(){for(const src of foleyVoices){try{src.stop();}catch{}}}
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopFoley();});
""" +s[b:]
sub("if(settings.sound)unlockAudio();persist();", "if(settings.sound)unlockAudio();else stopFoley();persist();")
sub("if(!flight.pickSound&&ch.phase>.06){flight.pickSound=true;sound('draw');}\nif(!flight.landSound&&(flight.paired?ch.discard>.95:ch.travel>.95)){flight.landSound=true;sound(flight.paired?'pair':'land');}", "for(const cue of NoirFoley.flightCues(flight,t))sound(cue.kind,cue.p);")
sub("layoutBuilds++;let n=0;targets=[];", """layoutBuilds++;let n=0;targets=[];
if(deal){const elapsed=now-deal.start,phase=elapsed/deal.shuffle,fast=settings.speed==='fast',landing=(fast?180:400)/deal.shuffle,stagger=(fast?10:28)/deal.shuffle;for(const cue of NoirFoley.cues(deal,phase,[{at:.04,kind:'shuffle',p:[0,0,0]},{at:.53,kind:'shuffle',p:[0,0,0]},{at:1+landing,kind:'deal',p:[0,0,1.6]},{at:1+landing+stagger,kind:'deal',p:[0,0,-1.5]},{at:1+landing+2*stagger,kind:'deal',p:[-2,0,0]},{at:1+landing+3*stagger,kind:'deal',p:[2,0,0]}]))sound(cue.kind,cue.p);}""")
sub("getCardPreview:()=>", "getFoleyStats:()=>({...foleyStats,active:foleyVoices.size,cached:soundBuffers.size}),getCardPreview:()=>")
p.write_bytes(s.encode());print('card foley candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8');\nconst a=html.indexOf('/* Original procedural card Foley'),b=html.indexOf('let audio,musicBus,musicTimer,foleyBus',a);\nconst api=new Function(html.slice(a,b)+';return NoirFoley')();\nlet samples=0,peak=0,clips=0,rendered=0;\nfor(const kind of Object.keys(api.durations))for(const rate of [22050,44100,48000,96000])for(let v=0;v<4;v++){\n const pcm=api.render(kind,rate,v),again=api.render(kind,rate,v),other=api.render(kind,rate,(v+1)%4);\n assert.deepEqual(pcm,again);assert.notDeepEqual(pcm,other);\n assert(pcm[0]===0);assert(pcm.at(-1)===0);\n let energy=0;for(const x of pcm){assert(Number.isFinite(x));peak=Math.max(Math.abs(x),peak);clips+=Math.abs(x)>=1;energy+=x*x;samples++;}\n assert(Math.sqrt(energy/pcm.length)>.005);rendered++;\n}\nassert.equal(clips,0);\nlet sequences=0;\nfor(const paired of [false,true])for(const duration of [240,580,950,1377.5])for(const hz of [30,60,120]){\n const f={paired,duration,from:[-2,0,0],receive:[2,0,0],to:[0,0,0]},kinds=[];\n for(let i=0;i<=Math.ceil(duration*hz/1000);i++)for(const q of api.flightCues(f,Math.min(1,i*1000/hz/duration)))kinds.push(q.kind);\n assert.deepEqual(kinds,paired?['draw','slide','land','pair']:['draw','slide','land']);sequences++;\n assert.deepEqual(api.flightCues(f,1),[]);\n}\nconst missed={paired:true,duration:950};assert.deepEqual(api.flightCues(missed,.85),[]);assert.deepEqual(api.flightCues(missed,1).map(c=>c.kind),['pair']);\nassert(api.spatial([-2,0,0]).pan<0);assert(api.spatial([2,0,0]).pan>0);assert(api.spatial([0,0,1.6]).gain>api.spatial([0,0,-1.6]).gain);\nassert.match(html,/if\\(!settings.sound\\|\\|document.hidden\\|\\|!audio\\|\\|audio.state!=='running'\\)return/);\nassert.match(html,/foleyVoices.size>=8/);\nassert.match(html,/else stopFoley\\(\\);persist\\(\\)/);\nassert.match(html,/for\\(const cue of NoirFoley.flightCues\\(flight,t\\)\\)sound\\(cue.kind,cue.p\\)/);\nconsole.log(JSON.stringify({rendered,samples,peak,clips,sequences,lateCueSuppression:true,stereoPan:true,voiceLimit:8}));\n// Execute the real sound() implementation against a minimal Web Audio contract.\nconst x=html.indexOf(\"function sound(kind='draw'\"),y=html.indexOf('let quoteTimer=null;',x);\nconst harness=new Function('NoirFoley',`\n const settings={sound:true},document={hidden:false,addEventListener(){}};\n const sources=[],soundBuffers=new Map(),foleyVoices=new Set(),foleyStats={played:0,peakVoices:0,skipped:0};\n let foleyBus,foleyVariant=0;\n const node=()=>({connect(n){return n;},disconnect(){}});\n const audio={state:'running',sampleRate:44100,destination:node(),createGain:()=>({...node(),gain:{value:1}}),\n createStereoPanner:()=>({...node(),pan:{value:0}}),\n createBuffer:(c,n)=>{const pcm=new Float32Array(n);return {getChannelData:()=>pcm};},\n createBufferSource:()=>{const s={...node(),start(){sources.push(this)},stop(){this.onended()}};return s;}};\n `+html.slice(x,y)+`;return {sound,stopFoley,settings,document,audio,foleyVoices,foleyStats,soundBuffers,sources};`)(api);\nfor(let i=0;i<10;i++)harness.sound('draw');\nassert.equal(harness.foleyVoices.size,8);assert.equal(harness.foleyStats.skipped,2);\nassert.equal(harness.soundBuffers.size,4);\nharness.stopFoley();assert.equal(harness.foleyVoices.size,0);\nharness.settings.sound=false;harness.sound();assert.equal(harness.foleyStats.played,8);\nharness.settings.sound=true;harness.document.hidden=true;harness.sound();assert.equal(harness.foleyStats.played,8);\nharness.document.hidden=false;harness.audio.state='suspended';harness.sound();assert.equal(harness.foleyStats.played,8);\nharness.audio.state='running';harness.sound('land');assert.equal(harness.foleyStats.played,9);harness.sources.at(-1).onended();assert.equal(harness.foleyVoices.size,0);\ndelete harness.audio.createStereoPanner;harness.sound('land');assert.equal(harness.foleyStats.played,10);harness.stopFoley();\nconsole.log(JSON.stringify({webAudioMock:true,voiceLimit:8,skipped:2,muted:true,hidden:true,suspended:true,cleanup:true,monoFallback:true}));\n",str(p)],check=True)

"""Public spatial attention, personality-specific gaze easing and bounded rig layers."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='fe0c9ce60d6012fe26e84b8f2b7370fdd4c4cf99016b9d0cbefdaa574adbae9e'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helper="""// Public spatial attention. Only positions, time and character identity are inputs.
const attentionProfiles={thief:[175,.28,.12],yuzuko:[115,.24,.15],tomao:[210,.32,.10],standard:[160,.27,.12]};
function attentionGoal(origin,rotation,point,profile='standard'){
 const [,limit,pitchLimit]=attentionProfiles[profile]||attentionProfiles.standard;
 if(!point)return {yaw:0,pitch:0};
 const dx=point[0]-origin[0],dz=point[2]-origin[2],distance=Math.hypot(dx,dz);
 if(distance<.18)return {yaw:0,pitch:0};
 return {yaw:clamp(lookYaw(origin,rotation,point),-limit,limit),
  pitch:clamp(Math.atan2(origin[1]-point[1],distance)*.36,-pitchLimit,pitchLimit)};
}
function attentionTracker(profile='standard'){
 const [tau]=attentionProfiles[profile]||attentionProfiles.standard;
 let last=null,yaw=0,pitch=0;
 return {
  step(goal,now){const dt=last===null?0:Math.max(0,Math.min(100,now-last));last=now;
   const a=1-Math.exp(-dt/tau);yaw+=(goal.yaw-yaw)*a;pitch+=(goal.pitch-pitch)*a;
   if(Math.abs(yaw-goal.yaw)<.0001)yaw=goal.yaw;
   if(Math.abs(pitch-goal.pitch)<.0001)pitch=goal.pitch;
   return {yaw,pitch};
  },
  reset(){last=null;yaw=0;pitch=0;}
 };
}
"""
sub('function motion(data,base,t,mode=',helper+'function motion(data,base,t,mode=')
# Preserve legacy contexts exactly; gaze replaces only head steering (arms still use target yaw).
sub('yaw=clamp(context.yaw,-.42,.42)*strength,c=Math.cos(yaw)', 'yaw=(context.gaze?0:clamp(context.yaw,-.42,.42)*strength),c=Math.cos(yaw)')
sub(" for(const part of data.parts){\n  let rx=0,rz=0;const g=part.group;", """ if(context?.gaze&&(idling||mode==='draw'||mode==='react')){
  // Layer on top of the existing expression / public tell, keeping original facial artwork.
  const gy=clamp(context.gaze.yaw,-.32,.32),gp=clamp(context.gaze.pitch,-.15,.15),c=Math.cos(gy),s=Math.sin(gy);
  hm=multiply([c,0,s,0,1,0,-s,0,c],multiply(matrix(gp,0),hm));
 }
 for(const part of data.parts){
  let rx=0,rz=0;const g=part.group;""")
sub('cardFlightPose,lookYaw,handTransition','cardFlightPose,lookYaw,attentionGoal,attentionTracker,handTransition')
sub('o.profile=key;o.base=verts;', 'o.profile=key;o.attention=NoirRig.attentionTracker(key);o.base=verts;')
sub('function updateFigures(t){for(let i=0;',"""function publicAttentionPoint(i){
 if(!active||state.loser!==null)return null;
 if(deal)return [0,.3,0];
 // Only public seating / turn information, never a hand or card identity.
 const turn=state.turn,q=turn===i+1?R.next(state,turn):turn;
 return q===0?[0,1.28,2.9]:q===1?[-.12,1.3,-3.07]:q===2?[-3.36,1.3,-.72]:q===3?[3.36,1.3,-.72]:[0,.3,0];
}
function updateFigures(t){
 const flightPoint=e.gl&&flight?NoirRig.cardFlightPose(flight,Math.max(0,Math.min(1,(t-flight.start)/flight.duration))).drawn.p:null;
 for(let i=0;""")
# Insert after all existing contexts but before the cache key. CPU gets fixed table gaze
# while cards are moving; keep its pose variants bounded with distinct cache keys.
sub("context={loopPhase:phase};}if(!e.gl){const key=mode+':'+time", """context={loopPhase:phase};}
 if(mode==='idle'||mode==='draw'||mode==='react'){
  const point=flightPoint||(flight?[0,.3,0]:publicAttentionPoint(i));
  const origin=[o.p[0],o.p[1]+o.s[1]*.43,o.p[2]],goal=NoirRig.attentionGoal(origin,o.ry,point,o.profile);
  o.gaze=o.attention.step(goal,t);
  const gaze=e.gl?o.gaze:{yaw:Math.round(goal.yaw/.15)*.15,pitch:Math.round(goal.pitch/.10)*.10};
  o.appliedGaze=gaze;context={...context,gaze}; 
 }else{o.attention.reset();o.appliedGaze=o.gaze={yaw:0,pitch:0};}
 if(!e.gl){const key=mode+':'+time""")
sub("+(context?.tellKey!==undefined?':tell:'+context.tellKey:'');if(o.poseKey===key)", "+(context?.tellKey!==undefined?':tell:'+context.tellKey:'')+(context?.gaze?':gaze:'+context.gaze.yaw+':'+context.gaze.pitch:'');if(o.poseKey===key)")
sub('getFoleyStats:()=>','getAttentionStats:()=>figures.map(o=>({name:o.profile,...o.appliedGaze})),getFoleyStats:()=>')
p.write_bytes(s.encode());print('public attention candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8');\nconst a=html.indexOf('/* Pure articulated part animation.'),b=html.indexOf('/* Screen-space card selection',a);\nconst rig=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nconst s=html.indexOf('globalThis.NoirCharacters=')+'globalThis.NoirCharacters='.length,z=html.indexOf('</script>',s);\nconst models=new Function('return '+html.slice(s,z).trim().replace(/;\\s*$/,''))();\nlet poses=0,steps=0,maxError=0,maxStep=0,components=0;\nfor(const [name,data] of Object.entries(models)){\n const left=rig.attentionGoal([0,1,0],0,[-3,.2,2],name),right=rig.attentionGoal([0,1,0],0,[3,.2,2],name);\n assert(left.yaw<0&&right.yaw>0&&left.pitch>0);\n assert.equal(rig.attentionGoal([0,1,0],Math.PI,[0,1,-3],name).yaw<1e-12,true);\n assert.deepEqual(rig.attentionGoal([0,1,0],0,null,name),{yaw:0,pitch:0});\n for(const hz of [30,60,120]){\n  const tracker=rig.attentionTracker(name);let old=tracker.step(left,0);\n  for(let i=1;i<=hz*2;i++){const g=tracker.step(i<=hz?left:right,i*1000/hz);assert(Math.abs(g.yaw)<=.32&&Math.abs(g.pitch)<=.15);const step=Math.abs(g.yaw-old.yaw);maxStep=Math.max(maxStep,step);assert(step<.17);old=g;steps++;}\n  assert(old.yaw>0);tracker.reset();assert.deepEqual(tracker.step(right,0),{yaw:0,pitch:0});\n }\n const get=hz=>{const t=rig.attentionTracker(name);let g=t.step(right,0);for(let i=1;i<=hz*.5;i++)g=t.step(right,i*1000/hz);return g;};\n assert(Math.abs(get(60).yaw-get(120).yaw)<1e-12);\n const base=rig.decode(data),palette=new Float32Array(data.parts.length*16);\n for(const mode of ['idle','draw','react'])for(const gaze of [left,right,{yaw:0,pitch:0}]){\n  const ctx=mode==='idle'?{loopPhase:.43}:mode==='react'?{loopPhase:.43,tell:rig.tellMotion(name,1,.5)}:{yaw:.3,gesture:.7};\n  const expected=rig.motion(data,base,.5,mode,name,{...ctx,gaze});\n  rig.motion(data,base,.5,mode,name,{...ctx,gaze},null,palette);\n  const baseline=rig.motion(data,base,.5,mode,name,ctx),different=expected.some((x,i)=>x!==baseline[i]);\n  if(gaze.yaw!==0)assert(different);\n  data.parts.forEach((part,j)=>{const m=palette.subarray(j*16,j*16+16);\n   for(let k=part.start*8;k<(part.start+part.count)*8;k+=8)for(let c=0;c<3;c++){\n    const v=m[c]*base[k]+m[c+4]*base[k+1]+m[c+8]*base[k+2]+m[c+12];\n    const e=Math.abs(v-expected[k+c]);assert(e<1e-6);maxError=Math.max(maxError,e);components++;\n    if(!['head','leaf'].includes(part.group))assert.equal(expected[k+c],baseline[k+c]);\n   }\n  });poses++;\n }\n}\nconst x=html.indexOf('function publicAttentionPoint'),y=html.indexOf('function updateFigures',x);\nassert(!/\\.hands|\\.card\\b|\\.seed|publicTells/.test(html.slice(x,y)));\nassert.match(html,/context\\?\\.gaze\\?':gaze:'/);\nassert.match(html,/NoirRig.cardFlightPose\\(flight,Math.max.*?\\.drawn\\.p/);\nconsole.log(JSON.stringify({models:3,poses,steps,components,maxError,maxStep,refreshRateIndependent:true,nonHeadGeometryUnchanged:true,publicPositionsOnly:true}));\n",str(p)],check=True)

"""Phase-synchronized character card gestures; preserve original rigid model parts."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='ae1a305c5a8b0fec75677b8ccc7b1f52b74d0b256298d8804bd1510de5c0f5a1'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helper="""// Use a continuous lateral weight rather than switching abruptly at yaw=0.
// These are gestures, not hand IK: existing short arms retain their exact length.
function reachMotion(profile,role,elapsed,paired,yaw){
 const u=clamp(elapsed),split=paired?.65:1,p=clamp(u/split);
 const pulse=(x,a,b,c,d)=>smooth((x-a)/(b-a))*(1-smooth((x-c)/(d-c)));
 const draw=role==='draw',take=draw?pulse(p,0,.20,.53,1):pulse(p,0,.13,.25,.56);
 const discard=draw&&paired?pulse(u,.65,.78,.86,1):0;
 const scale=profile==='yuzuko'?.85:profile==='tomao'?1.08:1;
 const side=smooth(clamp((yaw+.32)/.64));
 const arm=(left)=>{
  const w=left?1-side:side,sign=left?-1:1;
  const rx=-scale*((draw?.26+.40*w:.12+.25*w)*take+.43*discard);
  const rz=sign*scale*((.08+.14*w)*take+.12*discard);
  return {rx,rz};
 };
 return {left:arm(true),right:arm(false),bundle:(.045+.055*side)*take+.075*discard,gesture:Math.max(take,discard)};
}
"""
sub('function motion(data,base,t,mode=',helper+'function motion(data,base,t,mode=')
sub("  if(g==='leaf'||g==='propLeaf')rz=.045*Math.sin(loop?phase*2+.15:t*3.5);", """  if(context?.reach&&(g==='armL'||g==='armR')){
   const left=g==='armL',reach=left?context.reach.left:context.reach.right,idle=Math.sin((context.reachLoop??0)*Math.PI*2);
   rx=reach.rx;rz=(left?1:-1)*.045*idle+reach.rz;
  }
  if(g==='leaf'||g==='propLeaf')rz=.045*Math.sin(loop?phase*2+.15:t*3.5);""")
sub("  if(g==='bundle')rz=.06*Math.sin(loop?phase*2:t*3)+(mode==='draw'?.08*gesture:0);","""  if(g==='bundle')rz=context?.reach ? .06*Math.sin((context.reachLoop??0)*Math.PI*4)+context.reach.bundle:.06*Math.sin(loop?phase*2:t*3)+(mode==='draw'?.08*gesture:0);""")
sub('attentionGoal,attentionTracker,handTransition','attentionGoal,attentionTracker,reachMotion,handTransition')
sub("context={yaw,gesture};}if(watch)", """const total=clampFlightPhase((t-flight.start)/flight.duration),u=e.gl?total:Math.round(total*12)/12;
 const reachLoop=e.gl?NoirRig.idlePhase(t/1000+i*.48,0):(o.idlePhase??0);
 const reach=NoirRig.reachMotion(o.profile,actor?'draw':'offer',u,flight.paired,yaw);
 context={yaw,gesture,reach,reachLoop,reachKey:(actor?'draw':'offer')+':'+u+':'+flight.paired+':'+reachLoop};
 }if(watch)""")
sub('function updateFigures(t){\n', 'function clampFlightPhase(t){return Math.max(0,Math.min(1,t));}\nfunction updateFigures(t){\n')
sub("+(context?.gaze?':gaze:'+context.gaze.yaw+':'+context.gaze.pitch:'');if(o.poseKey===key)", "+(context?.gaze?':gaze:'+context.gaze.yaw+':'+context.gaze.pitch:'')+(context?.reachKey?':reach:'+context.reachKey:'');if(o.poseKey===key)")
p.write_bytes(s.encode());print('card gesture candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8'),a=html.indexOf('/* Pure articulated part animation.'),b=html.indexOf('/* Screen-space card selection',a);\nconst rig=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nconst s=html.indexOf('globalThis.NoirCharacters=')+'globalThis.NoirCharacters='.length,z=html.indexOf('</script>',s);\nconst models=new Function('return '+html.slice(s,z).trim().replace(/;\\s*$/,''))();\nconst values=g=>[g.left.rx,g.left.rz,g.right.rx,g.right.rz,g.bundle,g.gesture];\nconst diff=(a,b)=>Math.max(...values(a).map((x,i)=>Math.abs(x-values(b)[i])));\nlet trajectory=0,joins=0,poses=0,maxStep=0,maxJoin=0,maxError=0,components=0;\nfor(const [name,data] of Object.entries(models)){\n const base=rig.decode(data),palette=new Float32Array(data.parts.length*16);\n for(const role of ['draw','offer'])for(const paired of [false,true])for(const yaw of [-.42,0,.42]){\n  const get=t=>rig.reachMotion(name,role,t,paired,yaw);\n  let prev=get(0);\n  assert(values(prev).every(v=>v===0));assert(values(get(1)).every(v=>v===0));\n  for(let i=0;i<=1000;i++){\n   const g=get(i/1000);assert(values(g).every(v=>Number.isFinite(v)&&Math.abs(v)<=1));\n   const step=diff(g,prev);assert(step<.02);maxStep=Math.max(maxStep,step);prev=g;trajectory++;\n  }\n  if(paired){const d=diff(get(.65-1e-6),get(.65+1e-6));assert(d<1e-8);maxJoin=Math.max(maxJoin,d);joins++;}\n  const left=rig.reachMotion(name,role,.2,paired,-1e-6),right=rig.reachMotion(name,role,.2,paired,1e-6);\n  assert(diff(left,right)<1e-5);\n  for(const t of [.2,.8]){\n   const mode=role==='draw'?'draw':'react',ctx={yaw,gesture:.5,gaze:{yaw:.1,pitch:.05}},reach=get(t);\n   const actual=rig.motion(data,base,t,mode,name,{...ctx,reach,reachLoop:.3});\n   const old=rig.motion(data,base,t,mode,name,ctx);\n   rig.motion(data,base,t,mode,name,{...ctx,reach,reachLoop:.3},null,palette);\n   data.parts.forEach((part,j)=>{const m=palette.subarray(j*16,j*16+16);\n    for(let c=0;c<3;c++){let len=Math.hypot(m[c*4],m[c*4+1],m[c*4+2]);assert(Math.abs(len-1)<1e-6);}\n    for(let k=part.start*8;k<(part.start+part.count)*8;k+=8)for(let c=0;c<3;c++){\n     const v=m[c]*base[k]+m[c+4]*base[k+1]+m[c+8]*base[k+2]+m[c+12],e=Math.abs(v-actual[k+c]);assert(e<1e-6);maxError=Math.max(maxError,e);components++;\n     if(!['armL','armR','bundle'].includes(part.group))assert.equal(actual[k+c],old[k+c]);\n    }\n   });poses++;\n  }\n }\n assert(rig.reachMotion(name,'draw',.85,true,0).gesture>0);\n assert.equal(rig.reachMotion(name,'offer',.85,true,0).gesture,0);\n const l=rig.reachMotion(name,'draw',.3,false,-.42),r=rig.reachMotion(name,'draw',.3,false,.42);\n assert(Math.abs(l.left.rx)>Math.abs(l.right.rx));assert(Math.abs(r.right.rx)>Math.abs(r.left.rx));\n}\nassert.match(html,/reachMotion\\(o.profile,actor\\?'draw':'offer',u,flight.paired,yaw\\)/);\nassert.match(html,/context\\?\\.reachKey\\?':reach:'/);\nconsole.log(JSON.stringify({models:3,trajectory,joins,maxJoin,maxStep,poses,components,maxError,continuousArmSelection:true,rigidPartsPreserved:true,discardGesture:true}));\n",str(p)],check=True)

"""Character material refinement: stable tangent frames, mip normal variance and restrained sheen."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='1c318cbb603686fba80e2c842bf394f9744a9f2218c3730f8f90c4b99b41bfa1'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
# Avoid adding view-dependent pseudo-grain on top of already-authored character normals.
sub('if(uEconomy<.5&&uKind==7.){float grain=', 'if(uEconomy<.5&&uKind==7.&&uSurface<.5){float grain=')
old='float rough=uRough;if(uSurface>.5&&uEconomy<.5){rough=clamp(texture(uRoughMap,vUV).g,.22,.96);vec3 dp1=dFdx(vP),dp2=dFdy(vP);vec2 du1=dFdx(vUV),du2=dFdy(vUV);float det=du1.x*du2.y-du1.y*du2.x;if(abs(det)>1e-9){vec3 T=(dp1*du2.y-dp2*du1.y)/det;T-=N*dot(T,N);if(length(T)>1e-7){T=normalize(T);vec3 B=normalize(cross(N,T))*sign(det);vec3 nm=texture(uNormalMap,vUV).xyz*2.-1.;N=normalize(mat3(T,B,N)*nm);}}}'
new="""float rough=uRough,authoredRough=uRough;
 bool mappedCharacter=uSurface>.5&&uEconomy<.5;
 if(mappedCharacter){
  authoredRough=clamp(texture(uRoughMap,vUV).g,.22,.96);
  vec3 nm=texture(uNormalMap,vUV).xyz*2.-1.;
  // Mipmap averaging shortens mixed normals. Broaden highlights rather than letting subpixel detail sparkle.
  float variance=clamp(1.-dot(nm,nm),0.,.55);
  rough=sqrt(clamp(authoredRough*authoredRough+.35*variance,.0484,.9216));
  vec3 dp1=dFdx(vP),dp2=dFdy(vP);vec2 du1=dFdx(vUV),du2=dFdy(vUV);
  float det=du1.x*du2.y-du1.y*du2.x;
  if(abs(det)>1e-9){
   vec3 T=(dp1*du2.y-dp2*du1.y)/det;
   vec3 Braw=(dp2*du1.x-dp1*du2.x)/det;
   T-=N*dot(T,N);
   if(dot(T,T)>1e-14&&dot(Braw,Braw)>1e-14&&dot(nm,nm)>1e-8){
    T=normalize(T);vec3 crossNT=cross(N,T);
    // Handedness comes from the actual UV bitangent, including mirrored charts.
    float hand=dot(crossNT,Braw)<0.?-1.:1.;
    vec3 bumped=mat3(T,crossNT*hand,N)*nm;
    N=normalize(bumped);
   }
  }
 }"""
sub(old,new)
# Add a restrained stylized material lobe using existing roughness and albedo.
# No additional textures, passes, or shader variant.
anchor='if(uEconomy<.5){for(int j=0;j<2;j++)'
sub(anchor,"""if(mappedCharacter){
 // Rough cloth/fur receives a soft grazing sheen; smooth saturated fruit receives a small waxy reflection.
 // Modulated by the existing albedo and shadow, not a replacement face texture.
 float nv=clamp(dot(N,V),0.,1.),nl=max(dot(N,L),0.);
 float edge=1.-nv,edge2=edge*edge;
 float sheen=smoothstep(.63,.88,authoredRough)*edge2*edge*(.22+.78*nl)*.11;
 vec3 h=L+V;float nh=max(dot(N,h*inversesqrt(max(dot(h,h),1e-12))),0.);
 float spec=nh*nh;spec*=spec;spec*=spec;spec*=spec;spec*=spec;
 float chroma=max(base.r,max(base.g,base.b))-min(base.r,min(base.g,base.b));
 float coat=(1.-smoothstep(.28,.48,authoredRough))*smoothstep(.06,.28,chroma)*spec*nl*.10;
 col+=(base*sheen+vec3(coat))*sh;
 }
 if(uEconomy<.5){for(int j=0;j<2;j++)""")
p.write_bytes(s.encode());print('character material candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict'),crypto=require('node:crypto');\nconst html=fs.readFileSync(process.argv[1],'utf8');\nfunction models(s){const a=s.indexOf('globalThis.NoirCharacters=')+'globalThis.NoirCharacters='.length,b=s.indexOf('</script>',a);return new Function('return '+s.slice(a,b).trim().replace(/;\\s*$/,''))();}\nconst before={\"thief\":{\"vertices\":\"fcf9dd55c200fb02b5b8f7c2eca5e445972d342e37b3c2f06367b9b28449f80f\",\"texture\":\"705767dff59b2e9ff6e851b8be9509cfdc0895d7f93fbbc5eb9f83fb1672c390\",\"normalMap\":\"2e5624fadfea356aec52b423393a136aa6fc6c162d107514c95035dee409a937\",\"roughnessMap\":\"d4566320758424b5482b1f59ef56ff8a0e9309ecd1554bb284659e74254aba63\"},\"yuzuko\":{\"vertices\":\"c242cae152971e15d231f8b767feaaf1c2a1eee37dc8bb54b1a25fe4c2dfd3e4\",\"texture\":\"3c4265f7eed2c93a9e6520393ec8877b7092f111e48922ee80d665473a43c855\",\"normalMap\":\"8238dd2e8c3ccb2e81ebeba947f9213a6588104deea551cf125001f16769bb81\",\"roughnessMap\":\"b5fa0af3e68bf2a6c79761ea5a70a5a8be51473720717290756ef203825f4ce0\"},\"tomao\":{\"vertices\":\"9eb4cbd97bec4bc8760718ceff214cc419ae297c4fac0852e329f24f0dfb27d4\",\"texture\":\"b87c7be2bb04228b510845c08ab654eb4e95f4948565cbc757dccd3ac3fd481e\",\"normalMap\":\"af247eb40003842e35f69f4c05a5657d72e29f8dd8760cd7b97a1adff40a4a5c\",\"roughnessMap\":\"263638b47a2360ebc6429cbca055e514566e7b667e53c744e1e2a6b8068216e2\"}},after=models(html);\nconst hash=s=>crypto.createHash('sha256').update(s).digest('hex');\nlet preserved=0;\nfor(const key of Object.keys(before))for(const field of ['vertices','texture','normalMap','roughnessMap']){assert.equal(before[key][field],hash(after[key][field]));preserved++;}\nconst dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),mul=(a,k)=>a.map(x=>x*k),sub=(a,b)=>a.map((x,i)=>x-b[i]),add=(a,b)=>a.map((x,i)=>x+b[i]);\nconst cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];\nconst norm=a=>mul(a,1/Math.hypot(...a));\nconst clamp=(x,a,b)=>Math.max(a,Math.min(b,x));\nconst smooth=(a,b,x)=>{const u=clamp((x-a)/(b-a),0,1);return u*u*(3-2*u);};\nlet seed=42;const rnd=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/2**32);\nlet cases=0,mirrored=0,maxError=0,roughCases=0,accentCases=0,maxAccent=0;\nfor(let i=0;i<20000;i++){\n const N=norm([rnd()+.01,rnd()+.01,rnd()+.01]),T=norm(cross(N,[0,0,1])),sign=i%2?1:-1,B=mul(cross(N,T),sign);\n const du1=[.2+rnd(),rnd()-.5],du2=[rnd()-.5,.2+rnd()];if(i%4<2)du2[1]*=-1;\n const det=du1[0]*du2[1]-du1[1]*du2[0];if(Math.abs(det)<1e-6)continue;\n const p1=add(mul(T,du1[0]),mul(B,du1[1])),p2=add(mul(T,du2[0]),mul(B,du2[1]));\n let tx=mul(sub(mul(p1,du2[1]),mul(p2,du1[1])),1/det);\n const br=mul(sub(mul(p2,du1[0]),mul(p1,du2[0])),1/det);\n tx=norm(sub(tx,mul(N,dot(tx,N))));const nt=cross(N,tx),bx=mul(nt,dot(nt,br)<0?-1:1);\n const err=Math.max(...sub(tx,T).map(Math.abs),...sub(bx,B).map(Math.abs));maxError=Math.max(maxError,err);assert(err<1e-9);if(sign<0)mirrored++;cases++;\n const authored=.22+rnd()*.74,v=rnd()*.55,rough=Math.sqrt(clamp(authored*authored+.35*v,.0484,.9216));assert(rough>=authored-1e-12&&rough<=.96+1e-12);assert(Math.abs(Math.sqrt(clamp(authored*authored,.0484,.9216))-authored)<1e-12);roughCases++;\n const nv=rnd(),nl=rnd(),nh=rnd(),chroma=rnd(),albedo=rnd();\n const sheen=smooth(.63,.88,authored)*(1-nv)**3*(.22+.78*nl)*.11;\n const coat=(1-smooth(.28,.48,authored))*smooth(.06,.28,chroma)*nh**32*nl*.10;\n const accent=albedo*sheen+coat;assert(Number.isFinite(accent)&&accent>=0&&accent<=.11+1e-12);maxAccent=Math.max(maxAccent,accent);accentCases++;\n}\nconst frag=s=>s.slice(s.indexOf('const FS='),s.indexOf('const ECONOMY_FS='));\nconst f=frag(html);\nassert.equal((f.match(/texture\\(/g)||[]).length,6);\nassert.match(f,/dot\\(crossNT,Braw\\)<0\\./);assert.match(f,/authoredRough\\*authoredRough\\+\\.35\\*variance/);assert.match(f,/col\\+=\\(base\\*sheen\\+vec3\\(coat\\)\\)\\*sh/);\nconst economy=s=>s.slice(s.indexOf('const ECONOMY_FS='),s.indexOf('const DS='));\nassert.equal(hash(economy(html)),'5980fe30524e4a47d8510336fd88b2c17a6b6488bdf5be9094a73074cc2cf4dc');\nconsole.log(JSON.stringify({preservedAssets:preserved,tangentCases:cases,mirrored,roughCases,accentCases,maxError,maxAccent,textureSamplesAdded:0,economyShaderUnchanged:true,actualShaderExecution:false}));\n",str(p)],check=True)

"""Shorten unnecessary turn gaps and add privacy-local UX performance measurements."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='96c38b5ea31690f02846267bd21f2f82242e20440ccfd756cf39bc8d1b944c41'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helper="""/* Product performance: bounded local-only samples, no event uploads or identifiers. */
const NoirUX=(()=>{
 function ring(limit){let a=[],next=0;return {push(x){if(!Number.isFinite(x)||x<0)return;if(a.length<limit)a.push(x);else{a[next]=x;next=(next+1)%limit;}},values:()=>a.slice(),clear(){a=[];next=0;}};}
 function summary(values){if(!values.length)return {count:0,p50:null,p95:null,p99:null};const a=values.slice().sort((x,y)=>x-y),q=p=>a[Math.max(0,Math.ceil(a.length*p)-1)];return {count:a.length,p50:q(.5),p95:q(.95),p99:q(.99)};}
 function frames(values){const a=values.filter(x=>x>0&&Number.isFinite(x)).sort((x,y)=>x-y);if(!a.length)return {...summary([]),fps:null,onePercentLow:null};const slow=a.slice(-Math.max(1,Math.ceil(a.length*.01))),mean=v=>v.reduce((s,x)=>s+x,0)/v.length;return {...summary(a),fps:1000/mean(a),onePercentLow:1000/mean(slow)};}
 function monitor(){const frameRing=ring(600),inputRing=ring(128),dispatchRing=ring(128);let pending=null,last=null,dropped=0;return {
  draw(now){if(last!==null&&now>last)frameRing.push(now-last);last=now;},
  accept(token,handler,eventTime){if(pending)dropped++;pending={token,handler,eventTime:Number.isFinite(eventTime)&&eventTime>=0&&eventTime<=handler&&handler-eventTime<=5000?eventTime:handler};},
  submit(token,now){if(!pending)return;if(pending.token!==token){pending=null;dropped++;return;}if(now>=pending.handler){inputRing.push(now-pending.handler);dispatchRing.push(now-pending.eventTime);}else dropped++;pending=null;},
  reset(){frameRing.clear();inputRing.clear();dispatchRing.clear();last=null;if(pending)dropped++;pending=null;},
  report(){return {frameIntervals:frames(frameRing.values()),handlerToSubmitMs:summary(inputRing.values()),eventToSubmitMs:summary(dispatchRing.values()),discardedInputs:dropped,scope:'foreground successful draw submissions; not display latency'};}
 };}
 function turnDelay(speed,blocked=false,paired=false){return blocked?150:speed==='fast'?(paired?0:80):speed==='slow'?100:90;}
 return {ring,summary,frames,monitor,turnDelay};
})();
const uxMonitor=NoirUX.monitor();
document.addEventListener('visibilitychange',()=>uxMonitor.reset());
"""
sub("function take(i){if(modalOpen()||!active||state.turn!==0||state.loser!==null||flight||deal)return;perform(i);}",helper+"""function take(i,ev){if(modalOpen()||!active||state.turn!==0||state.loser!==null||flight||deal)return;const handler=performance.now();perform(i);if(flight&&!document.hidden)uxMonitor.accept(flight,handler,ev?.timeStamp);}""")
sub('b.onclick=()=>take(i);','b.onclick=ev=>take(i,ev);')
sub('if(i>=0&&playable())take(i);','if(i>=0&&playable())take(i,ev);')
sub('function finishFlight(expected){if(!expected||flight!==expected)return false;flight=null;refresh();return true;}','function finishFlight(expected){if(!expected||flight!==expected)return false;flight=null;refresh();schedule(expected.paired);return true;}')
a=s.index('refresh();schedule();}\nfunction schedule(){',s.index('function perform(i)'))
b=s.index('\nfunction newGame(',a)
s=s[:a]+"""refresh();}
function schedule(previousPaired=false){
 clearTimeout(timer);if(!active||state.loser!==null||state.turn===0)return;
 // Schedule CPU thinking only after the previous flight ends. No second full animation wait.
 const blocked=!!(flight||deal||modalOpen());
 timer=setTimeout(()=>{if(!active||state.loser!==null||state.turn===0)return;if(flight||deal||modalOpen()){schedule(previousPaired);return;}let v=R.view(state),random=R.rng((state.seed^Math.imul(state.steps+1,0x9e3779b9))>>>0);perform(R.choose(v,random,settings.difficulty));},NoirUX.turnDelay(settings.speed,blocked,previousPaired));
}"""+s[b:]
sub('metricQuality=e.quality;samples=[];submitSamples=[];updateSamples=[];','metricQuality=e.quality;samples=[];submitSamples=[];updateSamples=[];uxMonitor.reset();')
sub('const updateStart=performance.now();layout();','const updateStart=performance.now(),frameFlight=flight;layout();')
sub('const submitEnd=performance.now();if(drawn){','const submitEnd=performance.now();if(drawn){if(!document.hidden){uxMonitor.draw(measureNow);uxMonitor.submit(frameFlight,submitEnd);}')
sub('window.noirMetrics={fps,p95,drawCalls:', 'window.noirMetrics={fps,p95,ux:uxMonitor.report(),drawCalls:')
sub('getFoleyStats:()=>','getUXMetrics:()=>uxMonitor.report(),getFoleyStats:()=>')
p.write_bytes(s.encode());print('product pacing and telemetry candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8'),a=html.indexOf('/* Product performance'),b=html.indexOf('const uxMonitor=NoirUX.monitor();',a);\nconst ux=new Function(html.slice(a,b)+';return NoirUX')();\nconst regular=ux.frames(Array(600).fill(1000/60));assert(Math.abs(regular.fps-60)<1e-10&&Math.abs(regular.onePercentLow-60)<1e-10);\nconst stress=ux.frames([...Array(594).fill(10),...Array(6).fill(100)]);\nassert.equal(stress.onePercentLow,10);assert.equal(stress.p99,10);assert(stress.fps>90);\nconst ring=ux.ring(3);[1,2,3,4,5,NaN,-1].forEach(x=>ring.push(x));assert.deepEqual(ring.values().sort(),[3,4,5]);ring.clear();assert.equal(ring.values().length,0);\nconst m=ux.monitor(),token={};m.draw(100);m.draw(116);\nm.accept(token,120,113);m.submit(token,144);assert.equal(m.report().handlerToSubmitMs.p95,24);assert.equal(m.report().eventToSubmitMs.p95,31);\nm.accept(token,160,999);m.submit(token,170);assert.equal(m.report().eventToSubmitMs.count,2);\nm.accept(token,180,170);m.submit({},200);assert.equal(m.report().discardedInputs,1);\nm.accept(token,210,209);m.reset();assert.equal(m.report().discardedInputs,2);assert.equal(m.report().frameIntervals.count,0);assert.equal(m.report().handlerToSubmitMs.count,0);\nfor(let i=0;i<1000;i++){m.draw(i*16);m.accept(token,i*16,i*16);m.submit(token,i*16+5);}\nassert.equal(m.report().frameIntervals.count,600);assert.equal(m.report().handlerToSubmitMs.count,128);\nconst start=html.indexOf('function schedule(previousPaired=false){',html.indexOf('function perform(i)')),end=html.indexOf('function newGame(',start);\nconst f=html.slice(html.indexOf('function finishFlight(expected)'),html.indexOf('function perform(i)'));\nconst sim=new Function('NoirUX',`\n let timer,active=true,state={loser:null,turn:1,steps:1,seed:1},flight={},deal=null,modal=false,refreshes=0,moves=0,settings={speed:'normal',difficulty:'normal'};\n let queued=null,delay=null;function setTimeout(fn,ms){queued=fn;delay=ms;return 1;}function clearTimeout(){queued=null;}\n function modalOpen(){return modal;}function refresh(){refreshes++;}function perform(i){moves++;flight={};}\n const R={view:()=>({}),rng:()=>()=>.5,choose:()=>0};\n `+html.slice(start,end)+f+`\n return {schedule,finishFlight,token:()=>flight,run(){const q=queued;queued=null;q?.();},status:()=>({delay,queued:!!queued,moves,refreshes}),setModal:x=>modal=x,setTurn:x=>state.turn=x};\n `)(ux);\nconst t=sim.token();assert(sim.finishFlight(t));assert.equal(sim.status().delay,90);assert(!sim.finishFlight(t));sim.setModal(true);sim.run();assert.equal(sim.status().delay,150);assert.equal(sim.status().moves,0);sim.setModal(false);sim.run();assert.equal(sim.status().moves,1);sim.setTurn(0);sim.finishFlight(sim.token());assert(!sim.status().queued);\nconst cases=[];for(const [speed,d] of [['fast',240],['normal',580],['slow',950]])for(const paired of [false,true]){\n const flight=d*(paired?1.45:1),old=Math.ceil(flight/(d+120))*(d+120),candidate=flight+ux.turnDelay(speed,false,paired);\n // The old timer polled on duration+120. Compare actual arithmetic, not claim universal savings.\n assert(candidate<=old);cases.push({speed,paired,oldTurnMs:old,newTurnMs:candidate,deltaMs:candidate-old});\n}\nassert.match(html,/if\\(flight&&!document.hidden\\)uxMonitor.accept\\(flight,handler,ev\\?\\.timeStamp\\)/);\nassert.match(html,/uxMonitor.submit\\(frameFlight,submitEnd\\)/);\nassert(!/fetch\\(|XMLHttpRequest|sendBeacon|localStorage/.test(html.slice(a,b)));\nconsole.log(JSON.stringify({ringLimit:600,inputLimit:128,onePercentLow:true,percentiles:true,simulatedScheduler:true,localOnly:true,cases}));\n",str(p)],check=True)

"""Opt-in, data-driven story integration; no canonical narrative authored here."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='e773a111a268fd9cd7aa8d13487f113f69080f29c846d55836506cdc622bc311'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helper="""<script type="application/json" id="noirStoryData">null</script><script>/* NOIR Story Pack v1: narrative only, no rule mutation or network. */
(function(root){'use strict';
 const ids=['player','thief','yuzuko','tomao','narrator'],events=['draw','pair','out','end'];
 const names={player:'あなた',thief:'ゆずドロボー',yuzuko:'ユズ子',tomao:'トマ男',narrator:'語り手'};
 const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
 const obj=x=>!!x&&Object.getPrototypeOf(x)===Object.prototype;
 const id=x=>typeof x==='string'&&/^[a-z][a-z0-9_-]{0,47}$/.test(x)&&!['constructor','prototype','__proto__'].includes(x);
 const str=(x,n)=>typeof x==='string'&&x.trim().length>0&&x.length<=n;
 const count=x=>Number.isInteger(x)&&x>=0&&x<=100000;
 const keys=(o,allowed)=>obj(o)&&Object.keys(o).every(k=>allowed.includes(k));
 function check(ok,where){if(!ok)throw Error('Story pack: '+where);}
 function compile(raw){
  if(raw===null)return null;
  check(keys(raw,['schema','id','revision','world','cast','dialogue','chapters'])&&raw.schema===1&&id(raw.id)&&count(raw.revision),'header');
  const world=raw.world??{},cast=raw.cast??{},dialogue=raw.dialogue??{},chapters=raw.chapters??[];
  check(keys(world,['subtitle','intro'])&&(!own(world,'subtitle')||str(world.subtitle,100))&&(!own(world,'intro')||str(world.intro,1000)),'world');
  check(keys(cast,ids),'cast');
  for(const [k,v] of Object.entries(cast))check(keys(v,['name','bio'])&&(!own(v,'name')||str(v.name,40))&&(!own(v,'bio')||str(v.bio,2000)),'cast '+k);
  check(keys(dialogue,ids.slice(1,4)),'dialogue');
  for(const [k,v] of Object.entries(dialogue)){check(keys(v,events),'dialogue '+k);for(const [event,lines] of Object.entries(v))check(Array.isArray(lines)&&lines.length>0&&lines.length<=50&&lines.every(t=>str(t,200)),event);}
  check(Array.isArray(chapters)&&chapters.length<=100,'chapters');
  const prior=new Map();
  for(const c of chapters){
   check(keys(c,['id','title','unlock','start','nodes'])&&id(c.id)&&!prior.has(c.id)&&str(c.title,100)&&id(c.start)&&Array.isArray(c.nodes)&&c.nodes.length>0&&c.nodes.length<=250,'chapter');
   const u=c.unlock??{};check(keys(u,['games','wins','requires','choices'])&&(!own(u,'games')||count(u.games))&&(!own(u,'wins')||count(u.wins)),'unlock '+c.id);
   const requires=u.requires??[],choices=u.choices??[];
   check(Array.isArray(requires)&&requires.length<=100&&requires.every(x=>prior.has(x)),'prerequisite '+c.id);
   check(Array.isArray(choices)&&choices.length<=100,'choice prerequisites');
   for(const r of choices){check(keys(r,['chapter','node','option'])&&prior.has(r.chapter)&&id(r.node)&&id(r.option),'choice prerequisite');const n=prior.get(r.chapter).nodes.find(n=>n.id===r.node);check(!!n?.choices?.some(o=>o.id===r.option),'unknown prerequisite choice');}
   const byId=new Map();
   for(const n of c.nodes){
    check(keys(n,['id','speaker','text','next','choices'])&&id(n.id)&&!byId.has(n.id)&&ids.includes(n.speaker)&&str(n.text,2000),'node '+c.id);
    if(own(n,'choices')){check(!own(n,'next')&&Array.isArray(n.choices)&&n.choices.length>=2&&n.choices.length<=6,'choices '+n.id);const seen=new Set();for(const o of n.choices){check(keys(o,['id','label','next'])&&id(o.id)&&!seen.has(o.id)&&str(o.label,120)&&(o.next===null||id(o.next)),'option');seen.add(o.id);}}
    else check(own(n,'next')&&(n.next===null||id(n.next)),'next '+n.id);
    byId.set(n.id,n);
   }
   const visited=new Set(),stack=new Set();
   function visit(k){if(k===null)return;check(byId.has(k)&&!stack.has(k),'unknown/cyclic path '+c.id);if(visited.has(k))return;stack.add(k);const n=byId.get(k);for(const t of n.choices?n.choices.map(o=>o.next):[n.next])visit(t);stack.delete(k);visited.add(k);}
   visit(c.start);check(visited.size===byId.size,'unreachable node '+c.id);prior.set(c.id,c);
  }
  // Clone the validated JSON so external mutation cannot change the compiled data.
  const pack=JSON.parse(JSON.stringify({schema:1,id:raw.id,revision:raw.revision,world,cast,dialogue,chapters}));
  function freeze(x){if(x&&typeof x==='object'){Object.values(x).forEach(freeze);Object.freeze(x);}return x;}
  return freeze(pack);
 }
 function speaker(pack,k){return pack?.cast[k]?.name??names[k]??'';}
 function line(pack,actor,event,seed,step){
  const k=ids[actor];if(actor<1||actor>3||!events.includes(event))return '';
  const list=pack?.dialogue[k]?.[event];if(!list?.length)return '';
  let h=(seed^Math.imul(step+1,0x9e3779b9)^Math.imul(actor,0x85ebca6b))>>>0;h=Math.imul(h^(h>>>16),0x7feb352d)>>>0;
  return speaker(pack,k)+'「'+list[h%list.length]+'」';
 }
 function cursor(chapter,path){
  let node=chapter.start;
  for(const item of path){
   const n=chapter.nodes.find(n=>n.id===node);if(!n||!obj(item)||item.node!==node)return undefined;
   if(n.choices){const o=n.choices.find(o=>o.id===item.option);if(!o)return undefined;node=o.next;}
   else{if(item.option!==null)return undefined;node=n.next;}
  }
  return node;
 }
 function clean(pack,raw){
  const paths=Object.create(null);if(!pack||!obj(raw)||raw.schema!==1||raw.pack!==pack.id||!obj(raw.paths))return {schema:1,pack:pack?.id??null,paths};
  for(const c of pack.chapters){const path=raw.paths[c.id];if(!Array.isArray(path)||path.length>c.nodes.length)continue;
   // Keep the valid prefix when a later revision edits a node, never grant a completion from an invalid suffix.
   const valid=[];for(const step of path){if(!obj(step))break;const item={node:step.node,option:step.option};if(cursor(c,[...valid,item])===undefined)break;valid.push(item);}if(valid.length)paths[c.id]=valid;
  }
  return {schema:1,pack:pack.id,paths};
 }
 function session(pack,raw=null){
  let state=clean(pack,raw);
  const chapter=k=>pack?.chapters.find(c=>c.id===k);
  const path=k=>state.paths[k]??[];
  const done=k=>{const c=chapter(k);return !!c&&cursor(c,path(k))===null;};
  function unlocked(k,stats={}){const c=chapter(k);if(!c)return false;const u=c.unlock??{};return (stats.games??0)>=(u.games??0)&&(stats.wins??0)>=(u.wins??0)&&(u.requires??[]).every(done)&&(u.choices??[]).every(r=>done(r.chapter)&&path(r.chapter).some(x=>x.node===r.node&&x.option===r.option));}
  return {
   list(stats){return (pack?.chapters??[]).map(c=>({id:c.id,title:c.title,unlocked:unlocked(c.id,stats),done:done(c.id)}));},
   current(k,stats){if(!unlocked(k,stats)||done(k))return null;const c=chapter(k);return c.nodes.find(n=>n.id===cursor(c,path(k)))??null;},
   advance(k,option,stats){if(!unlocked(k,stats)||done(k))return false;const c=chapter(k),n=c.nodes.find(n=>n.id===cursor(c,path(k)));if(!n||(n.choices?!n.choices.some(o=>o.id===option):option!==null))return false;state.paths[k]=[...path(k),{node:n.id,option}];return true;},
   snapshot(){return JSON.parse(JSON.stringify(state));}
  };
 }
 const api={compile,speaker,line,session};if(typeof module!=='undefined')module.exports=api;else root.NoirStory=api;
})(globalThis);</script>"""
sub('<script>/* NOIR dialogue:',helper+'<script>/* NOIR dialogue:')
sub('<div>柚子と真夜中の遊戯室</div><p>蝋燭の灯る遊戯室で、最後のジョーカーを巡る一夜。','<div id="storySubtitle">柚子と真夜中の遊戯室</div><p><span id="storyIntro">蝋燭の灯る遊戯室で、最後のジョーカーを巡る一夜。</span>')
sub('<button class="ghost" id="resume" hidden>', '<button class="ghost" id="storyOpen" hidden>物語を読む</button><button class="ghost" id="resume" hidden>')
sub('<button class="ghost" id="closeResult">', '<button class="ghost" id="storyResultOpen" hidden>物語を読む</button><button class="ghost" id="closeResult">')
sub('<div id="recordsPanel" class="modal" hidden>',"""<div id="storyPanel" class="modal" hidden><section class="dialog" role="dialog" aria-modal="true" aria-labelledby="storyTitle"><h2 id="storyTitle">物語</h2><div id="storyChapterList"></div><p id="storySpeaker" class="detail" hidden></p><p id="storyText" style="white-space:pre-wrap;text-align:left;overflow-wrap:anywhere" hidden></p><div id="storyChoices"></div><p id="storyNotice" class="muted" role="status"></p><button class="ghost" id="storyClose">閉じる</button></section></div><div id="recordsPanel" class="modal" hidden>""")
runtime="""// Pack remains inactive unless a validated authored JSON document is embedded.
let storyPack=null,storyRuntime=null,storyStorage=true,storyError=null,storyChapter=null,storyReturnFocus=null;
try{storyPack=NoirStory.compile(JSON.parse($('noirStoryData').textContent));}catch(err){storyError=String(err.message||err);}
const storyKey=storyPack?'noir.story.v1.'+storyPack.id:null;
if(storyPack){
 let progress=null;try{progress=JSON.parse(localStorage.getItem(storyKey)||'null');}catch{storyStorage=false;}
 storyRuntime=NoirStory.session(storyPack,progress);
 if(storyPack.world.subtitle)$('storySubtitle').textContent=storyPack.world.subtitle;
 if(storyPack.world.intro)$('storyIntro').textContent=storyPack.world.intro;
 $('storyOpen').hidden=$('storyResultOpen').hidden=!storyPack.chapters.length;
}
function storySave(){try{localStorage.setItem(storyKey,JSON.stringify(storyRuntime.snapshot()));}catch{storyStorage=false;}}
function storyRender(){
 if(!storyRuntime)return;const stats=NoirRecords.summary(book),list=$('storyChapterList'),speaker=$('storySpeaker'),text=$('storyText'),choices=$('storyChoices');
 list.replaceChildren();choices.replaceChildren();speaker.hidden=text.hidden=true;$('storyNotice').textContent=storyStorage?'':'物語の進行を保存できません。';
 const button=(parent,label,action,disabled=false)=>{const b=document.createElement('button');b.type='button';b.className='ghost';b.textContent=label;b.disabled=disabled;b.onclick=action;parent.append(b);return b;};
 if(storyChapter){const n=storyRuntime.current(storyChapter,stats);if(n){
  $('storyTitle').textContent=storyPack.chapters.find(c=>c.id===storyChapter).title;
  speaker.hidden=text.hidden=false;speaker.textContent=NoirStory.speaker(storyPack,n.speaker);text.textContent=n.text;
  const advance=option=>{if(storyRuntime.advance(storyChapter,option,stats)){storySave();storyRender();}};
  if(n.choices)for(const o of n.choices)button(choices,o.label,()=>advance(o.id));else button(choices,n.next===null?'章を終える':'次へ',()=>advance(null));
  button(choices,'章一覧へ',()=>{storyChapter=null;storyRender();});choices.querySelector('button')?.focus();return;
 }}
 storyChapter=null;$('storyTitle').textContent='物語';
 for(const c of storyRuntime.list(stats))button(list,c.title+(c.done?'（読了）':c.unlocked?'':'（未解放）'),()=>{storyChapter=c.id;storyRender();},c.done||!c.unlocked);
}
function storyOpen(ev){if(!storyRuntime||!storyPack.chapters.length)return;storyReturnFocus=ev.currentTarget;storyChapter=null;$('storyPanel').hidden=false;storyRender();$('storyClose').focus();}
$('storyOpen').onclick=storyOpen;$('storyResultOpen').onclick=storyOpen;
$('storyClose').onclick=()=>{$('storyPanel').hidden=true;storyReturnFocus?.focus();};
"""
sub('function renderDaily(){',runtime+'function renderDaily(){')
sub('const text=NoirDialogue.line(state.seed,state.steps,actor,event);','const text=NoirStory.line(storyPack,actor,event,state.seed,state.steps)||NoirDialogue.line(state.seed,state.steps,actor,event);')
sub("'directorPanel','recordsPanel'].some(id=>!$(id).hidden);}", "'directorPanel','recordsPanel','storyPanel'].some(id=>!$(id).hidden);}")
sub('getUXMetrics:()=>','getStoryStatus:()=>({active:!!storyPack,chapters:storyPack?.chapters.length??0,error:storyError}),getUXMetrics:()=>')
p.write_bytes(s.encode());print('story integration candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8'),a=html.indexOf('/* NOIR Story Pack v1:'),b=html.indexOf('</script>',a);\nconst api=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nconst sample={schema:1,id:'test_only',revision:1,world:{intro:'TEST <b>literal</b>'},cast:{thief:{name:'TEST A'}},dialogue:{thief:{draw:['TEST line']}},chapters:[\n {id:'one',title:'TEST 1',start:'first',nodes:[{id:'first',speaker:'narrator',text:'TEST',choices:[{id:'left',label:'TEST A',next:'end_a'},{id:'right',label:'TEST B',next:'end_b'}]},{id:'end_a',speaker:'thief',text:'TEST A',next:null},{id:'end_b',speaker:'yuzuko',text:'TEST B',next:null}]},\n {id:'two',title:'TEST 2',unlock:{games:2,wins:1,requires:['one'],choices:[{chapter:'one',node:'first',option:'left'}]},start:'end',nodes:[{id:'end',speaker:'player',text:'TEST',next:null}]}\n]};\nconst S=api.compile(sample),stats={games:2,wins:1},zero={games:0,wins:0};\nassert.equal(api.compile(null),null);assert.equal(api.line(null,1,'draw',1,0),'');assert.equal(api.line(S,1,'draw',5,3),'TEST A「TEST line」');assert.equal(api.line(S,2,'draw',5,3),'');assert(Object.isFrozen(S.chapters[0].nodes[0]));\nconst session=api.session(S);assert.deepEqual(session.list(zero).map(x=>x.unlocked),[true,false]);assert.equal(session.current('one',stats).id,'first');\nassert(!session.advance('two',null,stats));assert(!session.advance('one','invalid',stats));assert(session.advance('one','left',stats));\nassert.equal(session.current('one',stats).id,'end_a');const resumed=api.session(S,session.snapshot());assert.equal(resumed.current('one',stats).id,'end_a');assert(resumed.advance('one',null,stats));assert(!resumed.advance('one',null,stats));assert.deepEqual(resumed.list(zero).map(x=>x.unlocked),[true,false]);assert.deepEqual(resumed.list(stats).map(x=>x.unlocked),[true,true]);assert(resumed.advance('two',null,stats));assert(resumed.list(stats).every(x=>x.done));\nconst other=api.session(S);assert(other.advance('one','right',stats));assert(other.advance('one',null,stats));assert(!other.list(stats)[1].unlocked);\nconst revision=structuredClone(sample);revision.revision=2;revision.chapters[0].nodes[0].choices[0].next='end_b';revision.chapters[0].nodes[0].choices[1].next='end_a';const revised=api.session(api.compile(revision),session.snapshot());assert.equal(revised.current('one',stats).id,'end_b');\nconst invalid=api.session(S,{schema:1,pack:'test_only',paths:{one:[{node:'first',option:'bad'},{node:'end_a',option:null}]}});assert.equal(invalid.current('one',stats).id,'first');\nlet rejected=0;\nfor(const mutate of [\n p=>p.schema=2,p=>p.id='constructor',p=>p.revision=-1,p=>p.world.intro='x'.repeat(1001),p=>p.cast.fake={},p=>p.dialogue.thief.draw=[],p=>p.chapters[0].id='two',p=>p.chapters[0].start='missing',p=>p.chapters[0].nodes[0].choices[0].next='first',p=>p.chapters[0].nodes[0].choices[0].next='missing',p=>p.chapters[0].nodes[0].choices[0].id='right',p=>p.chapters[1].unlock.requires=['two'],p=>p.chapters[1].unlock.choices[0].option='missing',p=>p.chapters[0].nodes.push({id:'unused',speaker:'player',text:'TEST',next:null}),p=>p.chapters[0].nodes[0].next=null,p=>p.chapters[0].nodes[0].speaker='other',\n]){const p=structuredClone(sample);mutate(p);assert.throws(()=>api.compile(p));rejected++;}\nconst noPack=api.session(null);assert.deepEqual(noPack.list(stats),[]);\nassert.match(html,/<script type=\"application\\/json\" id=\"noirStoryData\">null<\\/script>/);\nassert.match(html,/id=\"storyOpen\" hidden/);assert.match(html,/id=\"storyResultOpen\" hidden/);assert.match(html,/id=\"storyPanel\" class=\"modal\" hidden/);\nassert.match(html,/text.textContent=n.text/);assert.match(html,/NoirStory.line\\(storyPack,actor,event,state.seed,state.steps\\)\\|\\|NoirDialogue.line/);\nassert(!/\\bfetch\\(|\\.hands|localStorage|NoirRules/.test(html.slice(a,b)));\nconsole.log(JSON.stringify({schemaRejections:rejected,paths:2,roundTrip:true,revisionPrefixMigration:true,unlockByWinsAndChoice:true,originalDialogueFallback:true,noPackDormant:true,noRuleAccess:true}));\n// Exercise the actual DOM integration through a minimal DOM/storage test double.\nconst r0=html.indexOf('// Pack remains inactive unless'),r1=html.indexOf('function renderDaily(){',r0);\nconst mk=()=>({hidden:true,textContent:'',children:[],replaceChildren(){this.children=[]},append(x){this.children.push(x)},querySelector(){return this.children[0]},focus(){this.focused=true}});\nconst elements=Object.fromEntries(['noirStoryData','storySubtitle','storyIntro','storyOpen','storyResultOpen','storyChapterList','storySpeaker','storyText','storyChoices','storyNotice','storyTitle','storyPanel','storyClose'].map(k=>[k,mk()]));\nelements.noirStoryData.textContent=JSON.stringify(sample);const saved=new Map();\nconst runtime=new Function('NoirStory','elements','saved',`\n const $=id=>elements[id],localStorage={getItem:k=>saved.get(k)??null,setItem:(k,v)=>saved.set(k,v)},document={createElement:()=>({textContent:'',focus(){}})},book={},NoirRecords={summary:()=>({games:2,wins:1})};\n `+html.slice(r0,r1)+`;return {storyPack,storyRuntime};`)(api,elements,saved);\nassert(runtime.storyPack);assert(!elements.storyOpen.hidden);assert.equal(elements.storyIntro.textContent,'TEST <b>literal</b>');\nelements.storyOpen.onclick({currentTarget:elements.storyOpen});assert(!elements.storyPanel.hidden);\nelements.storyChapterList.children[0].onclick();assert.equal(elements.storyText.textContent,'TEST');elements.storyChoices.children[0].onclick();assert.equal(elements.storyText.textContent,'TEST A');elements.storyChoices.children[0].onclick();assert(elements.storyChapterList.children[0].disabled);assert(!elements.storyChapterList.children[1].disabled);assert(saved.has('noir.story.v1.test_only'));\nelements.storyClose.onclick();assert(elements.storyPanel.hidden&&elements.storyOpen.focused);\nconsole.log(JSON.stringify({domMockIntegration:true,branchButtons:true,unlockUI:true,storageWrite:true,closeFocus:true}));\n",str(p)],check=True)

"""Improve high-quality shadow sampling and ambient bounce, without extra depth taps."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='1f6cd968d9138d119c189218eac07abf6dc5c459dde5caf238dd2f4a6711c3d7'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
old='float shadow(vec3 N,vec3 L){vec3 p=vShadow.xyz/vShadow.w*.5+.5;if(p.x<0.||p.x>1.||p.y<0.||p.y>1.||p.z>1.)return 1.;float a=0.;vec2 sz=1./vec2(textureSize(uDepth,0));float bias=max(.0015*(1.-dot(N,L)),.0006);for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++)a+=p.z-bias<=texture(uDepth,p.xy+vec2(x,y)*sz).r?1.:0.;return mix(.28,1.,a/9.);}'
new="""// NOIR shadow v2: fractionally weighted PCF, continuous across texel boundaries.
float shadow(vec3 Ng,vec3 L){
 if(vShadow.w<=0.)return 1.;
 vec3 p=vShadow.xyz/vShadow.w*.5+.5;
 if(any(lessThan(p,vec3(0.)))||any(greaterThan(p,vec3(1.))))return 1.;
 vec2 sz=1./vec2(textureSize(uDepth,0)),q=p.xy/sz,center=floor(q)+.5,f=q-center;
 vec2 lo=.5-f,hi=.5+f;
 float bias=max(.0015*(1.-clamp(dot(Ng,L),0.,1.)),.0006),a=0.;
 for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++){
  float wx=x<0?lo.x:x>0?hi.x:1.,wy=y<0?lo.y:y>0?hi.y:1.;
  a+=wx*wy*(p.z-bias<=texture(uDepth,(center+vec2(x,y))*sz).r?1.:0.);
 }
 float edge=min(min(q.x,q.y),min(1./sz.x-q.x,1./sz.y-q.y));
 float coverage=smoothstep(0.,2.,edge)*smoothstep(0.,.008,p.z)*smoothstep(0.,.008,1.-p.z);
 return mix(1.,mix(.28,1.,a*.25),coverage);
}"""
sub(old,new)
sub('void main(){vec3 base=uColor,N=normalize(vN),V=normalize(uEye-vP);','void main(){vec3 base=uColor,N=normalize(vN),V=normalize(uEye-vP);vec3 Ng=N;')
sub('shadow(N,L):1.;vec3 col=base*(vec3(.12,.13,.17)+vec3(.15,.12,.08)*max(N.y,0.))','shadow(Ng,L):1.;vec3 ambient=vec3(.12,.13,.17)+vec3(.15,.12,.08)*max(Ng.y,0.)+vec3(.065,.032,.012)*max(-Ng.y,0.);vec3 col=base*ambient')
p.write_bytes(s.encode());print('lighting candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict'),crypto=require('node:crypto');\nconst html=fs.readFileSync(process.argv[1],'utf8');\nconst shader=html.match(/const FS=`([\\s\\S]*?)`;/)[1],low=html.match(/const ECONOMY_FS=`([\\s\\S]*?)`;/)[1];\nassert.equal(crypto.createHash('sha256').update(low).digest('hex'),'c44eb83c22b066b0ab43a6ccd375e0a4dc613d8a149afb9df6a5ffca077a2d8e');\nfor(const token of ['center=floor(q)+.5,f=q-center','lo=.5-f,hi=.5+f','a+=wx*wy','a*.25','shadow(Ng,L)','vec3 Ng=N','max(-Ng.y,0.)','smoothstep(0.,2.,edge)','clamp(dot(Ng,L),0.,1.)'])assert(shader.includes(token),token);\nconst shadow=shader.slice(shader.indexOf('float shadow('),shader.indexOf('// Material-invariant'));\nassert.equal((shadow.match(/texture\\(uDepth/g)||[]).length,1);\nassert(shadow.includes('for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++)'));\nconst weights=q=>{const c=Math.floor(q)+.5,f=q-c;return [.5-f,1,.5+f]};\nfunction pcf(x,y,sample){let sum=0,wx=weights(x),wy=weights(y);for(let i=-1;i<=1;i++)for(let j=-1;j<=1;j++)sum+=wx[i+1]*wy[j+1]*sample(Math.floor(x)+i,Math.floor(y)+j);return sum/4;}\nlet cases=0,maxJump=0;\nconst sample=(x,y)=>((Math.imul(x,73856093)^Math.imul(y,19349663))>>>0)%7<3?1:0;\nfor(let i=0;i<128;i++)for(let j=0;j<128;j++){\n const x=i/16,y=j/16,v=pcf(x,y,sample),eps=1e-7;\n assert(v>=0&&v<=1);assert.equal(pcf(x,y,()=>0),0);assert.equal(pcf(x,y,()=>1),1);\n assert(Math.abs(weights(x).reduce((a,b)=>a+b)-2)<1e-12);\n if(i%16===0)maxJump=Math.max(maxJump,Math.abs(pcf(x-eps,y,sample)-pcf(x+eps,y,sample)));\n if(j%16===0)maxJump=Math.max(maxJump,Math.abs(pcf(x,y-eps,sample)-pcf(x,y+eps,sample)));\n cases++;\n}\nassert(maxJump<1e-6);\nconst bias=d=>Math.max(.0015*(1-Math.min(1,Math.max(0,d))),.0006);\nfor(let i=-100;i<100;i++)assert(bias(i/100)>=bias((i+1)/100));\nconst smooth=(e,x)=>{let t=Math.max(0,Math.min(1,x/e));return t*t*(3-2*t)};\nassert.equal(smooth(2,0),0);assert.equal(smooth(2,2),1);\nassert(smooth(2,1e-6)<1e-10);\nconsole.log(JSON.stringify({test:'shadow sampling numeric model + shader source assertions',cases,maxJump,depthTaps:9,economyUnchanged:true,realGpuVisualVerified:false}));\n",str(p)],check=True)

"""Card/table contact constraints, continuous two-card pile, visible-point reach."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='70cfd6ca09a8e0d824a53aa245b9d0ce6894c00c09a268d1d751c99c974e606e'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helper="""// Table contact is derived from the actual 0.80 x 0.018 card mesh and felt surface y=.1215.
// Smooth positive-part preserves the original curve away from contact and avoids a sharp velocity change.
function cardContactHeight(y,rx,bend){
 const c=Math.cos(rx),sn=Math.sin(rx),floor=.1215+.003+.011*Math.abs(c)+.4*Math.abs(sn)+Math.max(0,-bend*c);
 const d=floor-y,e=.012;
 return y+(d<=-e?0:d>=e?d:(d+e)*(d+e)/(4*e));
}
function pileSlot(i,top=false){
 return {p:[.02+i*.007,.15+i*.046+(top?.023:0),.04],rot:i*.10};
}
function contactFlightPose(f,t){
 const pose=cardFlightPose(f,t),u=clamp(t);
 if(f.paired&&u>=.65){
  const q=clamp((u-.65)/.35);
  // Turn player-visible artwork down while travelling; CPU backs remain concealed throughout.
  if(f.player===0){
   pose.drawn.rx+=Math.PI*smooth((q-.04)/.75);
   pose.mate.rx+=Math.PI*smooth((q-.15)/.72);
  }
 }
 for(const d of [pose.drawn,pose.mate])if(d)d.p[1]=cardContactHeight(d.p[1],d.rx,d.bend);
 return pose;
}
"""
sub('function lookYaw(origin,rotation,target){',helper+'function lookYaw(origin,rotation,target){')
sub('choreography,cardFlightPose,lookYaw','choreography,cardFlightPose,contactFlightPose,cardContactHeight,pileSlot,lookYaw')
sub('NoirRig.cardFlightPose(flight,Math.max(0,Math.min(1,(t-flight.start)/flight.duration))).drawn.p','NoirRig.contactFlightPose(flight,Math.max(0,Math.min(1,(t-flight.start)/flight.duration))).drawn.p')
sub('actor?flight.from:flight.receive),gesture=ch.gesture','flightPoint||(actor?flight.from:flight.receive)),gesture=ch.gesture')
sub('db=.055*Math.sin(Math.PI*t);','db=.055*Math.sin(Math.PI*t);dp[1]=NoirRig.cardContactHeight(dp[1],dx,db);')
sub('let pile=Math.min(12,state.discard.length/2-(flight?.paired?1:0));for(let i=0;i<pile;i++)place(pool[n++],[.02+i*.007,.15+i*.019,.04],i*.10,-1);','let pile=Math.min(flight?.paired?11:12,state.discard.length/2-(flight?.paired?1:0));for(let i=0;i<pile;i++)for(const top of [false,true]){const sl=NoirRig.pileSlot(i,top);place(pool[n++],sl.p,sl.rot,-1);}')
sub('pose=NoirRig.cardFlightPose(flight,t),ch=pose.ch','pose=NoirRig.contactFlightPose(flight,t),ch=pose.ch')
sub('to:[.02+pileIndex*.007,.15+pileIndex*.019,.04],pileRot:pileIndex*.10','to:NoirRig.pileSlot(pileIndex).p,pileRot:NoirRig.pileSlot(pileIndex).rot')
p.write_bytes(s.encode());print('card contact candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');const html=fs.readFileSync(process.argv[1],'utf8'),a=html.indexOf('/* Pure articulated part animation.'),b=html.indexOf('/* Screen-space card selection',a);\nconst rig=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nlet frames=0,vertices=0,minClearance=Infinity,maxStep=0;\nfor(let player=0;player<4;player++)for(const paired of [false,true])for(const pile of [0,5,11]){\n const target=rig.pileSlot(pile),f={from:[-2.48,.16,-.4],receive:[1.1,.16,1.7],to:target.p,rot:3.1,endRot:-2.8,pileRot:target.rot,mateRot:1.9,mateFrom:[.8,.16,1.6],player,card:17,paired,mate:30};\n let prev;\n for(let j=0;j<=1000;j++){\n  const pose=rig.contactFlightPose(f,j/1000);frames++;\n  for(const d of [pose.drawn,pose.mate])if(d){\n   for(let k=0;k<=24;k++)for(const y of [-.011,.011]){\n    const z=k/24-.5,wy=d.p[1]+Math.cos(d.rx)*(y+d.bend*(1-4*z*z))-.8*z*Math.sin(d.rx);\n    minClearance=Math.min(minClearance,wy-.1215);assert(wy>=.1245-1e-9);vertices++;\n   }\n   if(player!==0)assert.equal(d.face,-1);\n  }\n  if(prev){const step=Math.hypot(...pose.drawn.p.map((x,i)=>x-prev.drawn.p[i]));assert(step<.04);maxStep=Math.max(step,maxStep);}prev=pose;\n }\n const end=rig.contactFlightPose(f,1);\n assert(Math.hypot(...end.drawn.p.map((x,i)=>x-(paired?f.to:f.receive)[i]))<1e-10);\n if(paired){assert(Math.hypot(...end.mate.p.map((x,i)=>x-rig.pileSlot(pile,true).p[i]))<1e-10);assert.equal(end.drawn.rx,player===0?Math.PI:0);assert(Math.abs(end.mate.rx-(player===0?Math.PI:0))<1e-10);}\n}\nfor(let p=0;p<12;p++){assert(Math.abs(rig.pileSlot(p,true).p[1]-rig.pileSlot(p).p[1]-.023)<1e-12);if(p<11)assert(rig.pileSlot(p+1).p[1]-rig.pileSlot(p,true).p[1]>.018);}\nlet capacityCases=0;for(let pairs=0;pairs<=26;pairs++){let handCards=53-2*pairs;assert(handCards+2*Math.min(12,pairs)<=54);if(pairs>0)assert(handCards+2+2*Math.min(11,pairs-1)<=54);capacityCases++;}\nassert.match(html,/NoirRig\\.contactFlightPose\\(flight,t\\)/);assert.match(html,/NoirRig\\.cardContactHeight\\(dp\\[1\\],dx,db\\)/);assert.match(html,/flightPoint\\|\\|\\(actor\\?flight.from:flight.receive\\)/);\nconsole.log(JSON.stringify({frames,vertices,minClearance,maxStep,capacityCases,concealedCPUArtwork:true,meshContactModel:true,realGPU:false}));\n",str(p)],check=True)

"""Two-bone arm skinning for existing meshes; no source geometry or textures changed."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2528d8166905c5372f615960536e78d3fd85e5e248491d78591d91069d4b02ef'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
helper="""// Derive elbow pivots and smooth skin weights from existing arm geometry at load only.
function armSkin(data,base){
 const indices=new Uint8Array(base.length/4),arms=new Map();let count=data.parts.length;
 for(let j=0;j<data.parts.length;j++){
  const p=data.parts[j],start=p.start*8,end=(p.start+p.count)*8;
  const arm=(p.group==='armL'||p.group==='armR')&&count<12;
  let lo=p.pivot[1],hi=lo;
  if(arm)for(let k=start;k<end;k+=8){lo=Math.min(lo,base[k+1]);hi=Math.max(hi,base[k+1]);}
  const length=hi-lo;
  let child=null;
  if(arm&&length>.0001){
   let x=0,z=0,n=0;
   for(let k=start;k<end;k+=8)if(base[k+1]<lo+.28*length){x+=base[k];z+=base[k+2];n++;}
   if(n){child={index:count++,pivot:[(p.pivot[0]+x/n)*.5,hi-.52*length,(p.pivot[2]+z/n)*.5]};arms.set(p,child);}
  }
  for(let k=start;k<end;k+=8){
   const i=k/4;indices[i]=j+16*(child?.index??j);
   indices[i+1]=child?Math.round(255*smooth(((hi-base[k+1])/length-.32)/.43)):0;
  }
 }
 return {indices,arms,count};
}
"""
sub("function motion(data,base,t,mode=",helper+"function motion(data,base,t,mode=")
sub("palette.length!==data.parts.length*16","palette.length!==(context?.skin?.count??data.parts.length)*16")
sub("const out=palette?null:target||new Float32Array(base.length);let jointIndex=0;","const out=palette?null:target||new Float32Array(base.length);let jointIndex=0;const skin=context?.skin;")
sub("if(palette){palette.set([r[0],r[3],r[6],0,r[1],r[4],r[7],0,r[2],r[5],r[8],0,tx,ty,tz,1],jointIndex++*16);continue;}","""// Forearm follows the shoulder hierarchy. Only active card gestures bend the elbow.
  const child=skin?.arms.get(part),bend=child&&context?.reach?-.32*clamp(Math.abs((g==='armL'?context.reach.left:context.reach.right).rx)/.65):0;
  let rr=r,xx=tx,yy=ty,zz=tz;
  if(child&&bend!==0){
   const e=matrix(bend,0),q=child.pivot;
   rr=multiply(r,e);
   xx+=r[0]*q[0]+r[1]*q[1]+r[2]*q[2]-rr[0]*q[0]-rr[1]*q[1]-rr[2]*q[2];
   yy+=r[3]*q[0]+r[4]*q[1]+r[5]*q[2]-rr[3]*q[0]-rr[4]*q[1]-rr[5]*q[2];
   zz+=r[6]*q[0]+r[7]*q[1]+r[8]*q[2]-rr[6]*q[0]-rr[7]*q[1]-rr[8]*q[2];
  }
  if(palette){
   palette.set([r[0],r[3],r[6],0,r[1],r[4],r[7],0,r[2],r[5],r[8],0,tx,ty,tz,1],jointIndex++*16);
   if(child)palette.set([rr[0],rr[3],rr[6],0,rr[1],rr[4],rr[7],0,rr[2],rr[5],rr[8],0,xx,yy,zz,1],child.index*16);
   continue;
  }""")
sub("if(r[0]===1&&r[4]===1","if(!bend&&r[0]===1&&r[4]===1")
sub("out[k+6]=base[k+6];out[k+7]=base[k+7];}","""if(child&&bend!==0){
    const w=skin.indices[k/4+1]/255;
    if(w){
     out[k]+=(rr[0]*x+rr[1]*y+rr[2]*z+xx-out[k])*w;
     out[k+1]+=(rr[3]*x+rr[4]*y+rr[5]*z+yy-out[k+1])*w;
     out[k+2]+=(rr[6]*x+rr[7]*y+rr[8]*z+zz-out[k+2])*w;
     out[k+3]+=(rr[0]*nx+rr[1]*ny+rr[2]*nz-out[k+3])*w;
     out[k+4]+=(rr[3]*nx+rr[4]*ny+rr[5]*nz-out[k+4])*w;
     out[k+5]+=(rr[6]*nx+rr[7]*ny+rr[8]*nz-out[k+5])*w;
     const len=Math.hypot(out[k+3],out[k+4],out[k+5])||1;
     out[k+3]/=len;out[k+4]/=len;out[k+5]/=len;
    }
   }
   out[k+6]=base[k+6];out[k+7]=base[k+7];}""")
sub("const api={decode,motion,","const api={decode,armSkin,motion,")
sub("layout(location=7) in float aPart;","layout(location=7) in vec2 aPart;")
sub("mat4 joint=uRig[int(aPart+.5)];position=(joint*vec4(aP,1.)).xyz;normal=mat3(joint)*aN;","mat4 joint=uRig[int(mod(aPart.x,16.))];position=(joint*vec4(aP,1.)).xyz;normal=mat3(joint)*aN;if(aPart.y>0.){mat4 child=uRig[int(floor(aPart.x/16.))];float w=aPart.y/255.;position=mix(position,(child*vec4(aP,1.)).xyz,w);normal=mix(normal,mat3(child)*aN,w);}")
sub("""enableRig(o,parts){
 if(!this.rigGPU||!parts.length||parts.length>12)return false;
 const indices=new Uint8Array(o.mesh.count);let cursor=0;
 for(let i=0;i<parts.length;i++){const q=parts[i];if(q.start!==cursor||!Number.isInteger(q.count)||q.count<=0||cursor+q.count>indices.length)return false;indices.fill(i,cursor,cursor+q.count);cursor+=q.count;}
 if(cursor!==indices.length)return false;""","""enableRig(o,parts){
 const skin=o.skin;
 if(!this.rigGPU||!parts.length||!skin||skin.count>12)return false;
 const indices=skin.indices;let cursor=0;
 for(let i=0;i<parts.length;i++){const q=parts[i];if(q.start!==cursor||!Number.isInteger(q.count)||q.count<=0||cursor+q.count>o.mesh.count)return false;cursor+=q.count;}
 if(cursor!==o.mesh.count||indices.length!==cursor*2)return false;""")
sub("g.vertexAttribPointer(7,1,g.UNSIGNED_BYTE,false,1,0)","g.vertexAttribPointer(7,2,g.UNSIGNED_BYTE,false,2,0)")
sub("o.rigPalette=new Float32Array(parts.length*16);for(let i=0;i<parts.length;i++)","o.rigPalette=new Float32Array(skin.count*16);for(let i=0;i<skin.count;i++)")
sub("o.base=verts;o.mode='idle'","o.base=verts;o.skin=NoirRig.armSkin(a,verts);o.mode='idle'")
sub("if(!e.gl){const key=mode+':'+time","context={...context,skin:o.skin};\n if(!e.gl){const key=mode+':'+time")
p.write_bytes(s.encode());print('skin candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict'),crypto=require('node:crypto');\nconst html=fs.readFileSync(process.argv[1],'utf8'),a=html.indexOf('/* Pure articulated part animation.'),b=html.indexOf('/* Screen-space card selection',a);\nconst rig=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nconst s=html.indexOf('globalThis.NoirCharacters=')+'globalThis.NoirCharacters='.length,z=html.indexOf('</script>',s),models=new Function('return '+html.slice(s,z).trim().replace(/;\\s*$/,''))();\nlet joints=0,poses=0,values=0,maxError=0,maxNormalError=0,changed=0,paletteBytes=0,weightBytes=0,restChecks=0;\nconst mul=(m,v,dir=false)=>[0,1,2].map(c=>m[c]*v[0]+m[c+4]*v[1]+m[c+8]*v[2]+(dir?0:m[c+12]));\nconst norm=v=>{const l=Math.hypot(...v)||1;return v.map(x=>x/l)};\nfor(const [name,data] of Object.entries(models)){\n const base=rig.decode(data),sha=crypto.createHash('sha256').update(Buffer.from(base.buffer)).digest('hex'),skin=rig.armSkin(data,base),palette=new Float32Array(skin.count*16);\n assert.equal(skin.count,data.parts.length+(name==='thief'?0:2));assert(skin.count<=12);joints+=skin.count;paletteBytes+=palette.byteLength;weightBytes+=skin.indices.byteLength;\n for(const part of data.parts){const seen=new Map();for(let k=part.start*8;k<(part.start+part.count)*8;k+=8){const packed=skin.indices[k/4],w=skin.indices[k/4+1];assert((packed&15)<skin.count&&(packed>>4)<skin.count);if(!skin.arms.has(part))assert.equal(w,0);const key=base.slice(k,k+3).join(',');if(seen.has(key))assert.equal(seen.get(key),w);else seen.set(key,w);}}\n for(const t of [0,.2,.4,.65,.82,1])for(const yaw of [-.42,0,.42])for(const role of ['draw','offer']){\n  const reach=rig.reachMotion(name,role,t,true,yaw),ctx={yaw,gesture:reach.gesture,reach,reachLoop:.3},mode=role==='draw'?'draw':'react';\n  const original=rig.motion(data,base,t,mode,name,ctx),actual=rig.motion(data,base,t,mode,name,{...ctx,skin});\n  rig.motion(data,base,t,mode,name,{...ctx,skin},null,palette);\n  for(const part of data.parts)for(let k=part.start*8;k<(part.start+part.count)*8;k+=8){\n   const packed=skin.indices[k/4],w=skin.indices[k/4+1]/255,m=palette.subarray((packed&15)*16,(packed&15)*16+16),n=palette.subarray((packed>>4)*16,(packed>>4)*16+16);\n   const va=mul(m,base.subarray(k,k+3)),vb=mul(n,base.subarray(k,k+3)),na=mul(m,base.subarray(k+3,k+6),true),nb=mul(n,base.subarray(k+3,k+6),true),nn=norm(na.map((v,i)=>v+(nb[i]-v)*w)),an=norm(actual.subarray(k+3,k+6));\n   for(let i=0;i<3;i++){\n    const err=Math.abs(va[i]+(vb[i]-va[i])*w-actual[k+i]);assert(err<1e-6);maxError=Math.max(maxError,err);values++;\n    const ne=Math.abs(nn[i]-an[i]);assert(ne<1e-6);maxNormalError=Math.max(maxNormalError,ne);\n    if(!skin.arms.has(part)||t===0||t===1){assert.equal(actual[k+i],original[k+i]);restChecks++;}\n    else if(Math.abs(actual[k+i]-original[k+i])>1e-5)changed++;\n   }\n   assert.equal(actual[k+6],base[k+6]);assert.equal(actual[k+7],base[k+7]);\n  }\n  poses++;\n }\n assert.equal(crypto.createHash('sha256').update(Buffer.from(base.buffer)).digest('hex'),sha);\n}\nassert(changed>0);\nassert.match(html,/layout\\(location=7\\) in vec2 aPart/);\nassert.match(html,/vertexAttribPointer\\(7,2,g.UNSIGNED_BYTE,false,2,0\\)/);\nassert.match(html,/context=\\{\\.\\.\\.context,skin:o.skin\\}/);\nconsole.log(JSON.stringify({models:3,extraElbowJoints:4,joints,poses,values,restChecks,changed,maxError,maxNormalError,paletteBytes,weightBytes,sourceMeshAndUVPreserved:true,actualGpu:false}));\n",str(p)],check=True)

"""Data-driven cast pack: separate roster, presentation, rig, assets and rule seats."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='601da75701b6b0964fc56dff9039318f3247a670607c0ecc2a18c3621f17fe93'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a))
 s=s.replace(a,b)
module=r"""/* NOIR Cast Pack v1. Seat identities are stable; models and presentation are replaceable data. */
(function(root){'use strict';
 const ids=['thief','yuzuko','tomao'],events=['pair','draw','out','loss','win','start','end'];
 const archetypes={mischievous:'thief',expressive:'yuzuko',reserved:'tomao'},profiles=['standard',...ids,...Object.keys(archetypes)],groups=['head','body','leaf','prop','propLeaf','bundle','armL','armR','legL','legR','static'];
 const defaults=[
  {id:'thief',name:'ゆずドロボー',model:'thief',profile:'thief',position:[-.12,.88,-3.07],yaw:.06,scale:1.74},
  {id:'yuzuko',name:'ユズ子',model:'yuzuko',profile:'yuzuko',position:[-3.36,.88,-.72],yaw:.33,scale:1.77},
  {id:'tomao',name:'トマ男',model:'tomao',profile:'tomao',position:[3.36,.88,-.72],yaw:-.33,scale:1.77}
 ];
 const own=(o,k)=>Object.hasOwn(o,k),obj=o=>o!==null&&typeof o==='object'&&Object.getPrototypeOf(o)===Object.prototype;
 const keys=(o,a)=>obj(o)&&Object.keys(o).every(k=>a.includes(k));
 const id=x=>typeof x==='string'&&/^[a-z][a-z0-9_-]{0,47}$/.test(x)&&!['constructor','prototype','__proto__'].includes(x);
 const str=(x,n)=>typeof x==='string'&&x.trim().length>0&&x.length<=n;
 const range=(x,a,b)=>Number.isFinite(x)&&x>=a&&x<=b;
 const vec=(x,n,a,b)=>Array.isArray(x)&&x.length===n&&x.every(v=>range(v,a,b));
 const image=x=>typeof x==='string'&&x.length<=8000000&&/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}$/.test(x);
 function check(ok,why){if(!ok)throw Error('Cast pack: '+why);}
 function asset(a){
  check(keys(a,['vertices','parts','texture','normalMap','roughnessMap','surfaceProfiles','blink'])&&image(a.texture),'asset texture');
  for(const k of ['normalMap','roughnessMap','blink'])if(own(a,k))check(image(a[k]),k);
  if(own(a,'surfaceProfiles'))check(Array.isArray(a.surfaceProfiles)&&a.surfaceProfiles.length<=128&&a.surfaceProfiles.every(x=>range(x,0,1)),'surface profiles');
  check(typeof a.vertices==='string'&&a.vertices.length<=8600000&&/^[A-Za-z0-9+/]+={0,2}$/.test(a.vertices),'vertex encoding');
  const bytes=Uint8Array.from(atob(a.vertices),x=>x.charCodeAt(0));
  check(bytes.length>0&&bytes.length%96===0&&bytes.length/32<=200000,'vertex count');
  const view=new DataView(bytes.buffer);
  for(let i=0;i<bytes.length;i+=4)check(range(view.getFloat32(i,true),-100,100),'nonfinite or unbounded geometry');
  check(Array.isArray(a.parts)&&a.parts.length>0&&a.parts.length<=64,'parts');
  let cursor=0;
  for(const p of a.parts){
   check(keys(p,['start','count','group','pivot'])&&p.start===cursor&&Number.isInteger(p.count)&&p.count>0&&p.count%3===0&&groups.includes(p.group)&&vec(p.pivot,3,-100,100),'part range or semantic group');cursor+=p.count;
  }
  check(cursor*32===bytes.length,'incomplete mesh coverage');
  return a;
 }
 function compile(raw,builtin,faces={}){
  const custom=raw!==null,models=Object.assign(Object.create(null),builtin),blink=Object.assign(Object.create(null),faces);
  if(custom){
   check(keys(raw,['schema','roster','assets'])&&raw.schema===1&&Array.isArray(raw.roster)&&raw.roster.length===3,'header');
   const assets=raw.assets??{};check(obj(assets)&&Object.keys(assets).length<=12,'assets');
   for(const [k,v] of Object.entries(assets)){check(id(k)&&!own(models,k),'asset id');models[k]=asset(v);if(v.blink)blink[k]=v.blink;}
  }
  const roster=(custom?raw.roster:defaults).map((r,i)=>{
   check(keys(r,['id','name','model','profile','position','yaw','scale','dialogue','blink'])&&id(r.id)&&str(r.name,40)&&id(r.model)&&own(models,r.model),'roster entry');
   const base=defaults[i],profile=r.profile??'standard',position=r.position??base.position,yaw=r.yaw??base.yaw,scale=r.scale??base.scale;
   check(profiles.includes(profile)&&vec(position,3,-8,8)&&range(yaw,-6.3,6.3)&&range(scale,.1,5),'pose or profile');
   if(own(r,'blink'))check(typeof r.blink==='boolean','blink preference');
   const dialogue=r.dialogue??{};check(keys(dialogue,events),'dialogue');
   for(const lines of Object.values(dialogue))check(Array.isArray(lines)&&lines.length>0&&lines.length<=50&&lines.every(t=>str(t,200)),'dialogue lines');
   return {id:r.id,name:r.name,model:r.model,profile:own(archetypes,profile)?archetypes[profile]:profile,position:position.slice(),yaw,scale,dialogue,asset:models[r.model],blink:r.blink===false?null:blink[r.model]??null};
  });
  check(new Set(roster.map(r=>r.id)).size===3,'duplicate character id');
  return {custom,roster,names:['あなた',...roster.map(r=>r.name)]};
 }
 function line(cast,actor,event,seed,step){
  const r=cast.roster[actor-1];if(!r)return '';
  const lines=r.dialogue[event];if(!lines?.length)return '';
  let h=(seed^Math.imul(step+1,0x9e3779b9)^Math.imul(actor,0x85ebca6b))>>>0;h=Math.imul(h^(h>>>16),0x7feb352d)>>>0;
  return r.name+'「'+lines[h%lines.length]+'」';
 }
 const api={compile,line};if(typeof module!=='undefined')module.exports=api;else root.NoirCast=api;
})(globalThis);
"""
# Keep the editable JSON separate from executable code.
sub('<script type="application/json" id="noirStoryData">null</script>','<script type="application/json" id="noirStoryData">null</script><script type="application/json" id="noirCastData">null</script>')
sub("(function(){'use strict';\nconst R=NoirRules",module+"\n(function(){'use strict';\nconst R=NoirRules")
sub("e.tableLens=true;","""e.tableLens=true;
let castError=null,cast;
try{cast=NoirCast.compile(JSON.parse($('noirCastData').textContent),NoirCharacters,globalThis.NoirFaces);}catch(err){castError=String(err.message||err);cast=NoirCast.compile(null,NoirCharacters,globalThis.NoirFaces);}
const castNames=cast.names;
for(let i=1;i<=3;i++){$('seat'+i).querySelector('b').textContent=castNames[i];$('meter'+i).parentElement.parentElement.querySelector('span').textContent=castNames[i];}
""")
start=s.index('function loadFigure(key,x,z,y,angle,scale)')
end=s.index('function observing(t,i)',start)
s=s[:start]+"""function loadFigure(entry,seat){
 const key='cast-seat-'+seat,a=entry.asset,verts=NoirRig.decode(a);e.register(key,verts);
 let m=M([.95,.95,.95],.72,0,7,.14);NoirEngine.attachMaterialMaps?.(e,m,a);
 e.layer=e.gl?3.16:5.8;let o=add(key,entry.position.slice(),[entry.scale,entry.scale,entry.scale],m,entry.yaw);
 const setFace=im=>{o.openFace={tex:e.texture(im),image:im};m.tex=o.openFace.tex;m.modelTex=im;o.raster=null;if(!e.gl)e.cacheKey=null;};
 let im=new Image();im.onload=()=>setFace(im);im.onerror=()=>{const fallback=document.createElement('canvas');fallback.width=fallback.height=2;const g=fallback.getContext('2d');g.fillStyle='#c7b9a0';g.fillRect(0,0,2,2);setFace(fallback);o.assetError=true;};im.src=a.texture;
 if(entry.blink){let blink=new Image();blink.onload=()=>{o.closedFace={tex:e.texture(blink),image:blink};};blink.src=entry.blink;}
 figures.push(o);o.source=a;o.castId=entry.id;o.profile=entry.profile;o.attention=NoirRig.attentionTracker(entry.profile);o.base=verts;o.skin=NoirRig.armSkin(a,verts);o.mode='idle';o.poseTime=-Infinity;if(e.gl)e.enableRig(o,a.parts);return o;
}
cast.roster.forEach(loadFigure);
"""+s[end:]
sub("return q===0?[0,1.28,2.9]:q===1?[-.12,1.3,-3.07]:q===2?[-3.36,1.3,-.72]:q===3?[3.36,1.3,-.72]:[0,.3,0];","const f=figures[q-1];return q===0?[0,1.28,2.9]:f?[f.p[0],f.p[1]+f.s[1]*.24,f.p[2]]:[0,.3,0];")
# Replace display names only, not rule engine constants or rule state.
i=s.index('const R=NoirRules')
s=s[:i]+s[i:].replace('R.NAMES','castNames')
sub("const text=NoirStory.line(storyPack,actor,event,state.seed,state.steps)||NoirDialogue.line(state.seed,state.steps,actor,event);","""const authored=NoirStory.line(storyPack,actor,event,state.seed,state.steps);
 const text=authored?(cast.custom?castNames[actor]+authored.slice(authored.indexOf('「')):authored):NoirCast.line(cast,actor,event,state.seed,state.steps)||(!cast.custom?NoirDialogue.line(state.seed,state.steps,actor,event):'');""")
sub("setMessage('ゆずドロボー「ようこそ、真夜中の遊戯室へ。」');","setMessage(cast.custom?'対戦を開始します。':'ゆずドロボー「ようこそ、真夜中の遊戯室へ。」');")
sub("setMessage('ゆずドロボー「さあ、始めよう。」');","setMessage(cast.custom?'配札完了。':'ゆずドロボー「さあ、始めよう。」');")
sub("speaker.textContent=NoirStory.speaker(storyPack,n.speaker);","speaker.textContent=cast.custom&&['thief','yuzuko','tomao'].includes(n.speaker)?castNames[['thief','yuzuko','tomao'].indexOf(n.speaker)+1]:NoirStory.speaker(storyPack,n.speaker);")
sub("getStoryStatus:()=>","getCastStatus:()=>({custom:cast.custom,error:castError,roster:cast.roster.map((r,i)=>({id:r.id,name:r.name,model:r.model,profile:r.profile,assetError:!!figures[i]?.assetError}))}),getStoryStatus:()=>")
p.write_bytes(s.encode());print('cast candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8'),a=html.indexOf('/* NOIR Cast Pack v1.'),b=html.indexOf(\"(function(){'use strict';\\nconst R=NoirRules\",a);\nconst api=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nconst builtin={thief:{},yuzuko:{},tomao:{}},normal=api.compile(null,builtin);\nassert.deepEqual(normal.names,['あなた','ゆずドロボー','ユズ子','トマ男']);assert.deepEqual(normal.roster.map(r=>r.profile),['thief','yuzuko','tomao']);\nconst asset={vertices:Buffer.from(new Float32Array(24).buffer).toString('base64'),parts:[{start:0,count:3,group:'static',pivot:[0,0,0]}],texture:'data:image/png;base64,AAAA'};\nconst pack={schema:1,assets:{newmodel:asset},roster:[{id:'new_a',name:'新キャラA',model:'newmodel',profile:'expressive',dialogue:{draw:['テスト台詞']}},{id:'new_b',name:'新キャラB',model:'newmodel',profile:'reserved'},{id:'new_c',name:'新キャラC',model:'thief',profile:'mischievous',blink:false}]};\nconst c=api.compile(pack,builtin,{thief:'oldblink'});assert(c.custom);assert.equal(c.roster[0].asset,c.roster[1].asset);assert.equal(c.roster[2].blink,null);assert.equal(c.roster[0].profile,'yuzuko');assert.equal(api.line(c,1,'draw',1,5),'新キャラA「テスト台詞」');assert.equal(api.line(c,2,'draw',1,5),'');\nconst reject=[p=>p.schema=2,p=>p.roster.pop(),p=>p.roster[2].id=p.roster[0].id,p=>p.roster[0].model='missing',p=>p.roster[0].id='__proto__',p=>p.roster[0].profile='unknown',p=>p.roster[0].position=[1,2],p=>p.roster[0].scale=0,p=>p.roster[0].dialogue={draw:[]},p=>p.assets.newmodel.texture='https://example.com/a.png',p=>p.assets.newmodel.parts[0].start=1,p=>p.assets.newmodel.parts[0].count=6,p=>p.assets.newmodel.parts[0].group='unknown',p=>p.assets.newmodel.vertices='AA==',p=>p.assets.newmodel.vertices=Buffer.from(new Float32Array(24).fill(NaN).buffer).toString('base64'),p=>p.assets.thief=p.assets.newmodel,p=>p.roster[0].blink='yes',p=>p.roster[0].name=''];\nfor(const f of reject){const bad=structuredClone(pack);f(bad);assert.throws(()=>api.compile(bad,builtin));}\nassert.match(html,/cast.roster.forEach\\(loadFigure\\)/);assert.match(html,/const key='cast-seat-'\\+seat/);assert.match(html,/castError=String\\(err.message\\|\\|err\\);cast=NoirCast.compile\\(null/);assert.match(html,/getCastStatus:/);\nconsole.log(JSON.stringify({defaultRosterPreserved:true,customRoster:3,customAssets:1,sharedAssetIndependentSeat:true,archetypeAliases:true,invalidPacksRejected:reject.length,ruleStateNotChanged:true,realGpu:false}));\n",str(p)],check=True)

"""Enable imported PBR maps without changing legacy material packing."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='08fc00604e951d7a3b1d7538d1c5e59f495fbccde5784787d574f4a5d24944e4'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a));s=s.replace(a,b)
sub("uSurface,uEconomy;out vec4 frag;","uSurface,uEconomy,uImportedPBR;out vec4 frag;")
sub("float rough=uRough,authoredRough=uRough;","float rough=uRough,authoredRough=uRough,materialMetal=uMetal;")
sub("authoredRough=clamp(texture(uRoughMap,vUV).g,.22,.96);","vec2 mr=texture(uRoughMap,vUV).gb;authoredRough=uImportedPBR>.5?clamp(mr.x,.045,1.):clamp(mr.x,.22,.96);if(uImportedPBR>.5)materialMetal=mr.y;")
sub("rough=sqrt(clamp(authoredRough*authoredRough+.35*variance,.0484,.9216));","rough=sqrt(clamp(authoredRough*authoredRough+.35*variance,uImportedPBR>.5?.002025:.0484,uImportedPBR>.5?1.:.9216));")
sub("float metal=clamp(uMetal,0.,1.),r2=rough*rough","float metal=clamp(materialMetal,0.,1.),r2=rough*rough")
sub("col+=base*uEmit;if(mappedCharacter){","col+=base*uEmit;if(mappedCharacter&&uImportedPBR<.5){") if "col+=base*uEmit;if(mappedCharacter){" in s else sub("+base*uEmit;if(mappedCharacter){","+base*uEmit;if(mappedCharacter&&uImportedPBR<.5){")
sub("this.uni(p,'uSurface','uniform1f',m.normalMap&&m.roughMap?1:0);","this.uni(p,'uSurface','uniform1f',m.normalMap&&m.roughMap?1:0);this.uni(p,'uImportedPBR','uniform1f',m.importedPBR?1:0);")
sub("function attachMaterialMaps(e,m,a){m.surfaceProfiles=a.surfaceProfiles;","function attachMaterialMaps(e,m,a){m.surfaceProfiles=a.surfaceProfiles;if(a.materialPacking==='gltf-mr-v1'){m.importedPBR=true;m.rough=a.meanRoughness;m.metal=a.meanMetallic;m.color=[1,1,1];m.emit=0;m.kind=0;}")
sub("rough=.74+((profiles?.[idx]??.74)-.74)*t*t*(3-2*t);","rough=o.mat.importedPBR?o.mat.rough:.74+((profiles?.[idx]??.74)-.74)*t*t*(3-2*t);")
sub("'surfaceProfiles','blink'])&&image(a.texture)","'surfaceProfiles','blink','materialPacking','meanRoughness','meanMetallic'])&&image(a.texture)")
sub("if(own(a,'surfaceProfiles'))check(","if(own(a,'materialPacking'))check(a.materialPacking==='gltf-mr-v1'&&image(a.normalMap)&&image(a.roughnessMap)&&range(a.meanRoughness,0,1)&&range(a.meanMetallic,0,1),'PBR packing');else check(!own(a,'meanRoughness')&&!own(a,'meanMetallic'),'PBR factors without packing');\n  if(own(a,'surfaceProfiles'))check(")
p.write_bytes(s.encode());print('imported PBR candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict'),crypto=require('node:crypto');\nconst html=fs.readFileSync(process.argv[1],'utf8'),shader=html.match(/const FS=`([\\s\\S]*?)`;/)[1],low=html.match(/const ECONOMY_FS=`([\\s\\S]*?)`;/)[1];\nassert.equal(crypto.createHash('sha256').update(low).digest('hex'),'c44eb83c22b066b0ab43a6ccd375e0a4dc613d8a149afb9df6a5ffca077a2d8e');\nfor(const token of ['vec2 mr=texture(uRoughMap,vUV).gb','if(uImportedPBR>.5)materialMetal=mr.y','clamp(mr.x,.22,.96)','mappedCharacter&&uImportedPBR<.5','float metal=clamp(materialMetal,0.,1.)'])assert(shader.includes(token),token);\nassert.equal((shader.match(/texture\\(uRoughMap/g)||[]).length,1);\nconst a=html.indexOf('/* NOIR Cast Pack v1.'),b=html.indexOf(\"(function(){'use strict';\\nconst R=NoirRules\",a);\nconst api=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nconst image='data:image/png;base64,AAAA',asset={vertices:Buffer.from(new Float32Array(24).buffer).toString('base64'),parts:[{start:0,count:3,group:'static',pivot:[0,0,0]}],texture:image,normalMap:image,roughnessMap:image,materialPacking:'gltf-mr-v1',meanRoughness:.4,meanMetallic:.8};\nconst pack={schema:1,assets:{m:asset},roster:[0,1,2].map(i=>({id:'id'+i,name:'T'+i,model:'m'}))};\nconst cast=api.compile(pack,{});assert.equal(cast.roster[0].asset.meanMetallic,.8);\nfor(const f of [a=>delete a.normalMap,a=>delete a.roughnessMap,a=>a.meanMetallic=2,a=>a.meanRoughness=-1,a=>a.materialPacking='bad',a=>delete a.materialPacking]){const p=structuredClone(pack);f(p.assets.m);assert.throws(()=>api.compile(p,{}));}\nconsole.log(JSON.stringify({legacyEconomyUnchanged:true,roughnessTextureSamples:1,isolatedPBRPacking:true,invalidMaterialCasesRejected:6,realShaderExecution:false}));\n",str(p)],check=True)

"""Imported multi-weight skeleton playback; CPU skinning with WebGL upload."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='cfbfd04fa13f1cbc7c32046e8dea049d2199e946d002fa86c426f80a366a02c2'
s=raw.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:100],s.count(a));s=s.replace(a,b)
module=r"""/* NOIR Imported Skin v1: four-weight skeletal clips, independent of legacy parts. */
(function(root){'use strict';
 const modes=['idle','draw','react','win','loss'],clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x));
 const bytes=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
 function check(ok,why){if(!ok)throw Error('Skin: '+why);}
 function validate(r,vertices){
  check(r&&r.schema===1&&Array.isArray(r.joints)&&r.joints.length>=2&&r.joints.length<=64&&r.joints[0]==='identity'&&new Set(r.joints).size===r.joints.length&&r.joints.every(x=>typeof x==='string'&&x.length>0&&x.length<=128),'joints');
  check(Number.isInteger(vertices)&&vertices>0&&vertices<=50000&&typeof r.weights==='string'&&r.weights.length<=540000,'weight budget');
  const w=bytes(r.weights);check(w.length===vertices*8,'weights length');
  for(let i=0;i<w.length;i+=8){let total=0;for(let j=0;j<4;j++){check(w[i+j]<r.joints.length,'joint index');total+=w[i+j+4];}check(total===255,'weight sum');}
  check(r.clips&&Object.getPrototypeOf(r.clips)===Object.prototype&&Object.keys(r.clips).length>0&&Object.keys(r.clips).every(k=>modes.includes(k)),'clips');
  const clips={};let total=0;
  for(const [name,c] of Object.entries(r.clips)){
   check(c&&Number.isFinite(c.duration)&&c.duration>0&&c.duration<=60&&Number.isInteger(c.frames)&&c.frames>=2&&c.frames<=601&&typeof c.matrices==='string','clip header');
   total+=c.matrices.length;check(total<=12000000,'clip budget');
   const raw=bytes(c.matrices);check(raw.byteLength===c.frames*r.joints.length*64,'clip length');
   const m=new Float32Array(raw.buffer);for(let i=0;i<m.length;i+=16){
    for(let j=0;j<16;j++)check(Number.isFinite(m[i+j])&&Math.abs(m[i+j])<=100,'matrix value');
    check(Math.abs(m[i+3])+Math.abs(m[i+7])+Math.abs(m[i+11])+Math.abs(m[i+15]-1)<1e-5,'affine matrix');
    if(i%(r.joints.length*16)===0)for(let j=0;j<16;j++)check(Math.abs(m[i+j]-(j%5===0?1:0))<1e-5,'identity joint');
   }
   clips[name]={duration:c.duration,frames:c.frames,m};
  }
  return {w,clips,count:r.joints.length};
 }
 function create(r,base){
  const d=validate(r,base.length/8),stride=d.count*16,palette=new Float32Array(stride),previous=new Float32Array(stride),normal=new Float32Array(d.count*9);let active=null,start=0,changedAt=0,initialized=false;
  function sample(mode,now,phase){
   const key=d.clips[mode]?mode:d.clips.idle?'idle':null,clip=key?d.clips[key]:null;
   if(key!==active||!initialized){previous.set(palette);active=key;start=now;changedAt=now;}
   if(!clip){for(let i=0;i<stride;i++)palette[i]=i%16%5===0?1:0;}
   else{
    const t=key==='idle'?((Math.max(0,now-start)/1000)%clip.duration)/clip.duration:phase!=null?clamp(phase):clamp((now-start)/1000/clip.duration);
    const f=t*(clip.frames-1),i=Math.floor(f),j=Math.min(clip.frames-1,i+1),q=f-i;
    for(let k=0;k<stride;k++)palette[k]=clip.m[i*stride+k]+(clip.m[j*stride+k]-clip.m[i*stride+k])*q;
   }
   if(initialized){let f=clamp((now-changedAt)/150);f=f*f*(3-2*f);if(f<1)for(let i=0;i<stride;i++)palette[i]=previous[i]+(palette[i]-previous[i])*f;}
   else {previous.set(palette);initialized=true;changedAt=now-150;}
   // Inverse-transpose normal transforms, calculated once per joint.
   for(let i=0;i<d.count;i++){
    const k=i*16,x=palette[k],y=palette[k+1],z=palette[k+2],a=palette[k+4],b=palette[k+5],c=palette[k+6],u=palette[k+8],v=palette[k+9],w=palette[k+10];
    const X=b*w-c*v,Y=c*u-a*w,Z=a*v-b*u,D=x*X+y*Y+z*Z,j=i*9;
    if(Math.abs(D)>1e-8){normal.set([X/D,Y/D,Z/D,(v*z-w*y)/D,(w*x-u*z)/D,(u*y-v*x)/D,(y*c-z*b)/D,(z*a-x*c)/D,(x*b-y*a)/D],j);}
    else normal.set([x,y,z,a,b,c,u,v,w],j);
   }
  }
  function apply(mode,now,phase,target=null){
   if(target&&(target.length!==base.length||target.buffer===base.buffer))throw Error('Skin: invalid target');
   sample(mode,now,phase);const out=target||new Float32Array(base.length);
   for(let i=0;i<base.length;i+=8){
    const x=base[i],y=base[i+1],z=base[i+2],nx=base[i+3],ny=base[i+4],nz=base[i+5];let px=0,py=0,pz=0,ax=0,ay=0,az=0;
    for(let j=0;j<4;j++){const w=d.w[i+j+4]/255;if(!w)continue;const k=d.w[i+j]*16,l=d.w[i+j]*9;
     px+=(palette[k]*x+palette[k+4]*y+palette[k+8]*z+palette[k+12])*w;
     py+=(palette[k+1]*x+palette[k+5]*y+palette[k+9]*z+palette[k+13])*w;
     pz+=(palette[k+2]*x+palette[k+6]*y+palette[k+10]*z+palette[k+14])*w;
     ax+=(normal[l]*nx+normal[l+3]*ny+normal[l+6]*nz)*w;
     ay+=(normal[l+1]*nx+normal[l+4]*ny+normal[l+7]*nz)*w;
     az+=(normal[l+2]*nx+normal[l+5]*ny+normal[l+8]*nz)*w;
    }
    const len=Math.hypot(ax,ay,az)||1;out[i]=px;out[i+1]=py;out[i+2]=pz;out[i+3]=ax/len;out[i+4]=ay/len;out[i+5]=az/len;out[i+6]=base[i+6];out[i+7]=base[i+7];
   }
   return out;
  }
  return {apply,count:d.count,clips:Object.keys(d.clips)};
 }
 const api={validate,create};if(typeof module!=='undefined')module.exports=api;else root.NoirSkin=api;
})(globalThis);
"""
sub('/* NOIR Cast Pack v1.',module+'\n/* NOIR Cast Pack v1.')
sub("'meanRoughness','meanMetallic'])&&image(a.texture)","'meanRoughness','meanMetallic','rig'])&&image(a.texture)")
sub("check(cursor*32===bytes.length,'incomplete mesh coverage');","check(cursor*32===bytes.length,'incomplete mesh coverage');if(own(a,'rig'))NoirSkin.validate(a.rig,cursor);")
sub("o.base=verts;o.skin=NoirRig.armSkin(a,verts);o.mode='idle';o.poseTime=-Infinity;if(e.gl)e.enableRig(o,a.parts);","o.base=verts;o.importedRig=a.rig?NoirSkin.create(a.rig,verts):null;o.skin=o.importedRig?null:NoirRig.armSkin(a,verts);o.mode='idle';o.poseTime=-Infinity;if(e.gl&&!o.importedRig)e.enableRig(o,a.parts);")
sub("if(!changed&&e.gl&&mode==='loss'&&o.poseTime!==-Infinity)","if(!o.importedRig&&!changed&&e.gl&&mode==='loss'&&o.poseTime!==-Infinity)")
sub("if(!changed&&t-o.poseTime<interval)continue;let context=null,","""if(!changed&&t-o.poseTime<(o.importedRig&&!e.gl?Math.max(66,interval):interval))continue;
 if(o.importedRig){const phase=(actor||recipient)?clampFlightPhase((t-flight.start)/flight.duration):null;
  if(e.gl)o.poseScratch??=new Float32Array(o.base.length);
  e.update(o,o.importedRig.apply(mode,t,phase,e.gl?o.poseScratch:null));o.rigUploads=(o.rigUploads||0)+1;o.mode=mode;o.poseTime=t;continue;}
 let context=null,""")
sub("getRigBufferStats:()=>figures.map(o=>({name:o.profile,gpu:","getRigBufferStats:()=>figures.map(o=>({name:o.profile,importedJoints:o.importedRig?.count||0,importedClips:o.importedRig?.clips||[],gpu:")
p.write_bytes(s.encode());print('imported skeleton candidate',hashlib.sha256(p.read_bytes()).hexdigest())

subprocess.run(["node","-e","const fs=require('node:fs'),assert=require('node:assert/strict');\nconst html=fs.readFileSync(process.argv[1],'utf8'),a=html.indexOf('/* NOIR Imported Skin v1:'),b=html.indexOf('/* NOIR Cast Pack v1.',a);\nconst api=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});\nglobalThis.NoirSkin=api;\nconst castEnd=html.indexOf(\"(function(){'use strict';\\nconst R=NoirRules\",b),cast=new Function('module',html.slice(b,castEnd)+';return module.exports')({exports:{}});\nconst base=new Float32Array([0,0,0,0,1,0,.2,.3,1,0,0,0,1,0,.3,.4,0,1,0,0,1,0,.4,.5]);\nconst identity=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],shift=identity.slice();shift[12]=2;\nconst rig={schema:1,joints:['identity','root'],weights:Buffer.from([0,0,0,0,255,0,0,0,1,0,0,0,128,127,0,0,1,0,0,0,255,0,0,0]).toString('base64'),clips:{idle:{frames:2,duration:1,matrices:Buffer.from(new Float32Array([...identity,...identity,...identity,...shift]).buffer).toString('base64')}}};\nconst runtime=api.create(rig,base);runtime.apply('idle',0,null);let pose=runtime.apply('idle',500,null);\nassert(Math.abs(pose[8]-(1+128/255))<1e-6);assert.equal(pose[16],1);assert.equal(pose[6],base[6]);assert(Math.abs(Math.hypot(...pose.slice(3,6))-1)<1e-6);assert.equal(base[8],1);\nconst invalid=[r=>r.joints.push('root'),r=>r.weights='AAAA',r=>r.clips.idle.frames=3,r=>r.clips.idle.duration=0,r=>r.clips.foo=r.clips.idle,r=>r.joints[0]='bad'];\nfor(const f of invalid){const bad=structuredClone(rig);f(bad);assert.throws(()=>api.validate(bad,3));}\nlet blender=null;\nif(process.argv[2]&&process.argv[3]){\n const asset=JSON.parse(fs.readFileSync(process.argv[2])),ref=JSON.parse(fs.readFileSync(process.argv[3])),base=new Float32Array(Uint8Array.from(Buffer.from(asset.vertices,'base64')).buffer),rt=api.create(asset.rig,base);let max=0,values=0;\n for(let j=0;j<5;j++){const t=j*ref.duration*250- (j===4?.001:0),out=rt.apply('idle',t,null);assert.equal(out.length/8,ref.positions[j].length);for(let i=0;i<out.length;i+=8)for(let k=0;k<3;k++){const e=Math.abs(out[i+k]-ref.positions[j][i/8][k]);max=Math.max(max,e);values++;}}\n assert(max<.006,max);blender={maxPositionError:max,componentChecks:values,joints:rt.count,clips:rt.clips};\n const p={schema:1,assets:{imported:asset},roster:[0,1,2].map(i=>({id:'id'+i,name:'T'+i,model:'imported'}))};assert.equal(cast.compile(p,{}).roster[0].asset.rig.joints.length,rt.count);\n}\nassert.match(html,/o.importedRig.apply\\(mode,t,phase/);assert.match(html,/if\\(e.gl&&!o.importedRig\\)e.enableRig/);\nconsole.log(JSON.stringify({syntheticSkin:true,invalidCasesRejected:invalid.length,blender,actualGpu:false}));\n",str(p)],check=True)
