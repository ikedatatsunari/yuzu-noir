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
