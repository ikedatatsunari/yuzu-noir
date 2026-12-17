"""Inject known glTF metallic-roughness/normal textures into generated fixture GLB."""
import base64,json,struct,sys,zlib
from pathlib import Path
src,out=map(Path,sys.argv[1:3])
raw=src.read_bytes();assert raw[:4]==b'glTF'
n,kind=struct.unpack_from('<I4s',raw,12);assert kind==b'JSON'
g=json.loads(raw[20:20+n]);tail=raw[20+n:]
def uri(rgb):
 def chunk(k,v):return struct.pack('>I',len(v))+k+v+struct.pack('>I',zlib.crc32(k+v)&0xffffffff)
 p=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>2I5B',2,2,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+bytes(rgb)*2)*2))+chunk(b'IEND',b'')
 return 'data:image/png;base64,'+base64.b64encode(p).decode()
def texture(rgb):
 i=len(g.setdefault('images',[]));g['images'].append({'uri':uri(rgb),'mimeType':'image/png'})
 t=len(g.setdefault('textures',[]));g['textures'].append({'source':i});return {'index':t}
m=next(m for m in g['materials'] if m['name']=='fixture-image');pbr=m.setdefault('pbrMetallicRoughness',{})
pbr['metallicRoughnessTexture']=texture((255,128,192));pbr['roughnessFactor']=.5;pbr['metallicFactor']=.8
m['normalTexture']=texture((128,192,238));m['normalTexture']['scale']=.75
j=json.dumps(g,separators=(',',':')).encode();j+=b' '*((-len(j))%4)
out.write_bytes(b'glTF'+struct.pack('<II',2,20+len(j)+len(tail))+struct.pack('<I4s',len(j),b'JSON')+j+tail)
