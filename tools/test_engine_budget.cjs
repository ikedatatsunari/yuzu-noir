const fs=require('node:fs'),assert=require('node:assert/strict');
const html=fs.readFileSync(process.argv[2],'utf8');
const start=html.indexOf('function cachedModel(o)'),end=html.indexOf('class Engine{',start);
let calls=0;
const {cachedModel,budgetStep}=new Function('model',html.slice(start,end)+';return {cachedModel,budgetStep};')((...args)=>({id:++calls,args}));
let o={p:[0,1,2],s:[1,2,3],rx:0,ry:0,rz:0};
const m=cachedModel(o);
for(let i=0;i<1000;i++)assert.equal(cachedModel(o),m);
assert.equal(calls,1);o.p[1]++;assert.notEqual(cachedModel(o),m);assert.equal(calls,2);
let b={scale:1,economy:false,good:0,bad:0};
for(let i=0;i<20;i++){b=budgetStep(b,15,70);assert(b.scale>=.45);}
assert.equal(b.economy,true);assert.equal(b.scale,.45);
b=budgetStep(b,60,16);b=budgetStep(b,60,16);assert(b.economy);b=budgetStep(b,60,16);assert(!b.economy);
for(let i=0;i<100;i++)b=budgetStep(b,60,16);assert.equal(b.scale,1.4);
assert.equal(budgetStep({scale:1,economy:false,good:0,bad:0},60,17).scale,1);
// Independent cofactor normal reference vs orthogonal-column shortcut
const dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const scale=(a,s)=>a.map(x=>x*s),add=(a,b,c)=>a.map((x,i)=>x+b[i]+c[i]);
let max=0;
for(let i=0;i<10000;i++){
 const t=i*.123,u=i*.231,v=i*.019;
 const c=Math.cos(t),s=Math.sin(t),e=Math.cos(u),f=Math.sin(u),g=Math.cos(v),h=Math.sin(v);
 const R=[[c* g+s*f*h,e*h,-s*g+c*f*h],[-c*h+s*f*g,e*g,s*h+c*f*g],[s*e,-f,c*e]];
 const [X,Y,Z]=R.map((a,j)=>scale(a,.01+((i*(j+1)+j*77)%1000)/100));
 const n=[Math.sin(i),Math.cos(i),Math.cos(i*.3)],det=dot(X,cross(Y,Z));
 const ref=add(scale(cross(Y,Z),n[0]/det),scale(cross(Z,X),n[1]/det),scale(cross(X,Y),n[2]/det));
 const fast=add(scale(X,n[0]/dot(X,X)),scale(Y,n[1]/dot(Y,Y)),scale(Z,n[2]/dot(Z,Z)));
 const err=Math.max(...ref.map((x,j)=>Math.abs(x-fast[j])));max=Math.max(max,err);assert(err<1e-9);
}
console.log(JSON.stringify({matrixCacheCalls:calls,stableCacheHits:1000,adaptiveBounds:[.45,1.4],normalCases:10000,maxAbsoluteError:max}));

/* Test the actual renderer method across separate lexical scopes, as in the app. */
assert(start>=0&&end>start,'renderer helper scope missing');
const method=html.match(/class Engine\{(stepBudget\(b,fps,p95\)\{return budgetStep\(b,fps,p95\);\})constructor\(canvas\)/);
assert(method,'engine budget bridge missing');
const engine=new Function(html.slice(start,end)+';return new (class Engine{'+method[1]+'})();')();
const app=new Function('e','b','fps','p95','return e.stepBudget(b,fps,p95);');
let actual={scale:1,economy:false,good:0,bad:0};
for(let i=0;i<20;i++)actual=app(engine,actual,15,70);
assert.equal(actual.scale,.45);assert.equal(actual.economy,true);
assert.match(html,/e\.autoBudget=e\.stepBudget\(e\.autoBudget\|\|/);
assert(!html.includes('e.autoBudget=budgetStep('));
console.log('cross-scope adaptive budget regression: PASS');

// Overload response: one critical window, two sustained slow windows, no single spike downgrade.
const initial=()=>({scale:1,economy:false,good:0,bad:0});
let overload=app(engine,initial(),8,150);assert(overload.economy);assert.equal(overload.scale,.65);
overload=app(engine,initial(),24,72);assert(!overload.economy);
overload=app(engine,overload,24,72);assert(overload.economy);assert.equal(overload.scale,.65);
overload=app(engine,initial(),59,150);assert(!overload.economy);assert.equal(overload.scale,1);
overload=app(engine,initial(),8,150);for(let i=0;i<2;i++)overload=app(engine,overload,60,16);assert(overload.economy);
overload=app(engine,overload,60,16);assert(!overload.economy);
console.log('critical and sustained overload response: PASS');
