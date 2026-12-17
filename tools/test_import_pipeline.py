"""Run with python tools/test_import_pipeline.py path/to/built.html [existing.glb ...].
Requires local Blender 4.x and Node. No network, fixture generated in temp directory."""
import base64,json,math,struct,subprocess,tempfile,zlib,sys
from pathlib import Path
tools=Path(__file__).resolve().parent
base=Path(sys.argv[1]).resolve()
def blender(script,*args):
    subprocess.run(['blender','-b','--factory-startup','--python-exit-code','1','--python',str(tools/script),'--',*map(str,args)],check=True)
def validate(asset,fixture=False):
    v=list(struct.iter_unpack('<8f',base64.b64decode(asset['vertices'])))
    assert abs(max(r[1] for r in v)-min(r[1] for r in v)-1)<1e-6
    assert all(0<=r[6]<=1 and 0<=r[7]<=1 for r in v)
    assert all(abs(math.sqrt(sum(x*x for x in r[3:6]))-1)<1e-5 for r in v)
    assert sum(p['count'] for p in asset['parts'])==len(v)
    if fixture:
        for i in range(0,len(v),3):
            a,b,c=v[i:i+3];u=[b[j]-a[j] for j in range(3)];w=[c[j]-a[j] for j in range(3)]
            cross=[u[1]*w[2]-u[2]*w[1],u[2]*w[0]-u[0]*w[2],u[0]*w[1]-u[1]*w[0]]
            if math.hypot(*cross)>1e-9:assert sum(cross[j]*a[j+3] for j in range(3))>=-1e-8
    png=base64.b64decode(asset['texture'].split(',')[1]);assert png[:8]==b'\x89PNG\r\n\x1a\n'
    i=8;payload=b''
    while i<len(png):
        n=struct.unpack('>I',png[i:i+4])[0];k=png[i+4:i+8];d=png[i+8:i+8+n]
        assert struct.unpack('>I',png[i+8+n:i+12+n])[0]==zlib.crc32(k+d)&0xffffffff
        if k==b'IHDR':w,h=struct.unpack('>II',d[:8])
        if k==b'IDAT':payload+=d
        i+=12+n
    raw=zlib.decompress(payload);assert len(raw)==h*(1+w*3)
    if fixture:
        assert (w,h)==(520,520)
        def pixel(x,y):i=y*(w*3+1)+1+x*3;return tuple(raw[i:i+3])
        assert pixel(10,270)==(0,0,255) and pixel(250,270)==(255,255,0)
        assert pixel(10,510)==(255,0,0) and pixel(250,510)==(0,255,0)
        assert {p['group'] for p in asset['parts']}=={'head','body','prop'}
    assert asset['materialPacking']=='gltf-mr-v1'
    assert 0<=asset['meanRoughness']<=1 and 0<=asset['meanMetallic']<=1
    for key in ('normalMap','roughnessMap'):
        blob=base64.b64decode(asset[key].split(',')[1]);j=8;data=b''
        while j<len(blob):
            n=struct.unpack('>I',blob[j:j+4])[0];k=blob[j+4:j+8];d=blob[j+8:j+8+n]
            assert struct.unpack('>I',blob[j+8+n:j+12+n])[0]==zlib.crc32(k+d)&0xffffffff
            if k==b'IHDR':assert struct.unpack('>II',d[:8])==(w,h)
            if k==b'IDAT':data+=d
            j+=n+12
        decoded=zlib.decompress(data);assert len(decoded)==h*(w*3+1)
        if fixture:
            pos=390*(w*3+1)+1+130*3;rgb=tuple(decoded[pos:pos+3])
            if key=='roughnessMap':assert rgb==(255,64,154),rgb
            else:assert all(abs(x-y)<=1 for x,y in zip(rgb,(128,179,244))),rgb
    return len(v)
with tempfile.TemporaryDirectory() as tmp:
    t=Path(tmp);fixture=t/'fixture.glb';groups=t/'groups.json'
    blender('test_import_fixture.py',fixture)
    pbrfixture=t/'pbrfixture.glb';subprocess.run([sys.executable,str(tools/'test_import_pbr_fixture.py'),str(fixture),str(pbrfixture)],check=True);fixture=pbrfixture
    groups.write_text(json.dumps({'unknown_head':{'group':'head','pivot':[0,.2,0]},'unknown_body':'body','unknown_prop':'prop'}))
    assets={};counts=[]
    for i,source in enumerate([fixture,*map(Path,sys.argv[2:])]):
        path=t/f'asset{i}.json';extra=['--groups',groups,'--tile',256] if i==0 else ['--tile',1024]
        blender('import_character_blender.py',source.resolve(),path,*extra)
        a=json.loads(path.read_text());counts.append(validate(a,i==0));assets[f'asset{i}']=a
    pack={'schema':1,'assets':assets,'roster':[{'id':f'cast{i}','name':f'Fixture {i}','model':f'asset{min(i,len(assets)-1)}'} for i in range(3)]}
    f=t/'pack.json';f.write_text(json.dumps(pack))
    subprocess.run([sys.executable,str(tools/'embed_cast.py'),str(base),str(f),str(t/'demo.html')],check=True)
    print(json.dumps({'assets':len(counts),'vertexCounts':counts,'textureOrientation':True,'packedPBRFactors':True,'normalStrength':True,'negativeScaleWinding':True,'manifestEmbed':True,'realBrowser':False}))
