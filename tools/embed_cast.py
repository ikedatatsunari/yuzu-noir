"""Usage: python tools/embed_cast.py built.html cast.json custom.html
The custom output stays separate from the default build. Assets must use normalized
triangle meshes (Float32 xyz/normal/uv, little endian), semantic parts and data-URI images.
"""
import argparse,json,re,subprocess
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('base',type=Path);p.add_argument('pack',type=Path);p.add_argument('output',type=Path)
a=p.parse_args()
if a.base.resolve()==a.output.resolve() or a.output.exists():p.error('choose an unused output path')
if a.pack.stat().st_size>64*1024*1024:p.error('pack exceeds 64 MiB')
html=a.base.read_text(encoding='utf-8')
payload=json.loads(a.pack.read_text(encoding='utf-8'))
if not isinstance(payload,dict):p.error('pack must be an object')
start=html.index('/* NOIR Cast Pack v1.')
end=html.index("(function(){'use strict';\nconst R=NoirRules",start)
skin_start=html.find('/* NOIR Imported Skin v1:')
skin=html[skin_start:start]+"\nglobalThis.NoirSkin=module.exports;\n" if skin_start>=0 else ""
validator=skin+html[start:end]+"""
const fs=require('node:fs');
module.exports.compile(JSON.parse(fs.readFileSync(0,'utf8')),{thief:{},yuzuko:{},tomao:{}});
"""
subprocess.run(['node','-e',validator],input=json.dumps(payload,ensure_ascii=False,allow_nan=False),text=True,check=True)
encoded=json.dumps(payload,ensure_ascii=False,separators=(',',':'),allow_nan=False)
for char,escape in [('<',r'\u003c'),('>',r'\u003e'),('&',r'\u0026')]:encoded=encoded.replace(char,escape)
pattern=r'(<script type="application/json" id="noirCastData">)[\s\S]*?(</script>)'
out,n=re.subn(pattern,lambda m:m[1]+encoded+m[2],html)
if n!=1:raise ValueError('cast data slot missing or duplicated')
a.output.write_text(out,encoding='utf-8')
print('Validated and embedded:',a.output)
