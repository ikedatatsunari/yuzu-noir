const fs=require('node:fs'),assert=require('node:assert/strict');
const html=fs.readFileSync(process.argv[2],'utf8'),a=html.indexOf('/* NOIR Imported Skin v1:'),b=html.indexOf('/* NOIR Cast Pack v1.',a);
const api=new Function('module',html.slice(a,b)+';return module.exports')({exports:{}});
globalThis.NoirSkin=api;
const castEnd=html.indexOf("(function(){'use strict';\nconst R=NoirRules",b),cast=new Function('module',html.slice(b,castEnd)+';return module.exports')({exports:{}});
const base=new Float32Array([0,0,0,0,1,0,.2,.3,1,0,0,0,1,0,.3,.4,0,1,0,0,1,0,.4,.5]);
const identity=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],shift=identity.slice();shift[12]=2;
const rig={schema:1,joints:['identity','root'],weights:Buffer.from([0,0,0,0,255,0,0,0,1,0,0,0,128,127,0,0,1,0,0,0,255,0,0,0]).toString('base64'),clips:{idle:{frames:2,duration:1,matrices:Buffer.from(new Float32Array([...identity,...identity,...identity,...shift]).buffer).toString('base64')}}};
const runtime=api.create(rig,base);runtime.apply('idle',0,null);let pose=runtime.apply('idle',500,null);
assert(Math.abs(pose[8]-(1+128/255))<1e-6);assert.equal(pose[16],1);assert.equal(pose[6],base[6]);assert(Math.abs(Math.hypot(...pose.slice(3,6))-1)<1e-6);assert.equal(base[8],1);
const invalid=[r=>r.joints.push('root'),r=>r.weights='AAAA',r=>r.clips.idle.frames=3,r=>r.clips.idle.duration=0,r=>r.clips.foo=r.clips.idle,r=>r.joints[0]='bad'];
for(const f of invalid){const bad=structuredClone(rig);f(bad);assert.throws(()=>api.validate(bad,3));}
let blender=null;
if(process.argv[3]&&process.argv[4]){
 const asset=JSON.parse(fs.readFileSync(process.argv[3])),ref=JSON.parse(fs.readFileSync(process.argv[4])),base=new Float32Array(Uint8Array.from(Buffer.from(asset.vertices,'base64')).buffer),rt=api.create(asset.rig,base);let max=0,values=0;
 for(let j=0;j<5;j++){const t=j*ref.duration*250- (j===4?.001:0),out=rt.apply('idle',t,null);assert.equal(out.length/8,ref.positions[j].length);for(let i=0;i<out.length;i+=8)for(let k=0;k<3;k++){const e=Math.abs(out[i+k]-ref.positions[j][i/8][k]);max=Math.max(max,e);values++;}}
 assert(max<.006,max);blender={maxPositionError:max,componentChecks:values,joints:rt.count,clips:rt.clips};
 const p={schema:1,assets:{imported:asset},roster:[0,1,2].map(i=>({id:'id'+i,name:'T'+i,model:'imported'}))};assert.equal(cast.compile(p,{}).roster[0].asset.rig.joints.length,rt.count);
}
assert.match(html,/o.importedRig.apply\(mode,t,phase/);assert.match(html,/if\(e.gl&&!o.importedRig\)e.enableRig/);
console.log(JSON.stringify({syntheticSkin:true,invalidCasesRejected:invalid.length,blender,actualGpu:false}));
