"""Deterministic v0.44 candidate patch. Run against an exact v0.43 index.html."""
from pathlib import Path
import sys, hashlib
p=Path(sys.argv[1] if len(sys.argv)>1 else 'index.html')
raw=p.read_bytes()
expected='16b95c0840854acb37e97047ad3a67dbe9734913fff0bbc0200272cf117e3b7a'
assert hashlib.sha256(raw).hexdigest()==expected, 'unexpected base version; refusing to patch'
s=raw.decode('utf-8')
def replace(a,b):
    global s
    assert s.count(a)==1, (a[:100],s.count(a))
    s=s.replace(a,b)
# At phone widths each row must be contained, with controls independently reachable.
replace('</style>', '''
/* v0.44: dedicated control rows, no hand/observation overlap. */
@media(max-width:650px){
.app{grid-template-rows:auto minmax(0,1fr) min(306px,50dvh)}
.footer{display:grid;grid-template-columns:minmax(0,1fr);grid-template-rows:auto auto auto;gap:6px;overflow-y:auto;overflow-x:hidden;align-content:start;padding:8px 10px max(8px,env(safe-area-inset-bottom))}
.footer>div:nth-child(1){grid-column:1;grid-row:1;display:grid;grid-template-columns:auto minmax(0,1fr);align-items:center;gap:7px}
.footer>div:nth-child(1) .eyebrow{display:none}
.footer>div:nth-child(2){grid-column:1;grid-row:2;display:grid;grid-template-columns:minmax(0,auto) minmax(0,1fr);gap:3px 8px;align-items:center;overflow:visible}
.footer>div:nth-child(2) .eyebrow,.footer #choices{grid-column:1/-1}
.footer #observeCard{grid-column:1;min-height:44px;padding:5px 9px;font-size:12px;white-space:nowrap}
.footer #tellHint{grid-column:2;overflow-wrap:anywhere;line-height:1.25}
.footer>div:nth-child(3){grid-column:1;grid-row:3;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:3px 8px;align-items:center;overflow:visible}
.footer>div:nth-child(3) .eyebrow{grid-column:1/-1}
.footer #hand,.footer #choices{min-width:0;max-height:none;overflow-x:auto;overflow-y:hidden;flex-wrap:nowrap;margin:0;padding:2px 0 4px}
.footer #shuffleHand{min-height:44px!important;white-space:nowrap;font-size:11px;padding:5px 7px}
.footer .pick,.footer .mini{flex:none;min-height:44px;min-width:44px}
.footer #instruction{line-height:1.25}
.left .footer #tellHint{direction:ltr}
}
</style>''')
# Explicit low quality shader reduces procedural detail and dynamic lighting complexity.
replace('uniform float uSurface;out vec4 frag;', 'uniform float uSurface,uEconomy;out vec4 frag;')
for kind in [1,2,3,4,5,6,7]:
    a=f'if(uKind=={kind}.){{'
    replace(a, f'if(uEconomy<.5&&uKind=={kind}.){{')
replace('if(uSurface>.5){rough=', 'if(uSurface>.5&&uEconomy<.5){rough=')
replace('for(int j=0;j<2;j++){vec3 lp=', 'if(uEconomy<.5){for(int j=0;j<2;j++){vec3 lp=')
replace('rough,uMetal);col=clamp((col*(2.51', 'rough,uMetal);}else{col+=base*(.08+.035*uFire);}col=clamp((col*(2.51')
replace("this.uni(p,'uShadowOn','uniform1f',shadows?1:0);", "this.uni(p,'uShadowOn','uniform1f',shadows?1:0);this.uni(p,'uEconomy','uniform1f',this.quality==='low'?1:0);")
# Do not carry old resolution/quality FPS samples into new measurement.
replace("let samples=[],last=0,lastUpdate=0,frames=0,warmStart=performance.now();function frame(t){", "let samples=[],last=0,lastUpdate=0,frames=0,warmStart=performance.now(),metricQuality=e.quality;function frame(t){if(metricQuality!==e.quality){metricQuality=e.quality;samples=[];last=0;warmStart=t;lastUpdate=t;window.noirMetrics=null;}")
# Preserve previous game state schema and assets exactly; version labels only.
s=s.replace('0.43.0','0.44.0')
p.write_bytes(s.encode('utf-8'))
print('v0.44 candidate applied:', hashlib.sha256(p.read_bytes()).hexdigest())
