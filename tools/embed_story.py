"""Embed a validated story JSON into a generated single-file YUZU NOIR build.
Usage: python tools/embed_story.py generated/index.html world.json output/index.html
No network access. Source HTML is left unchanged. Output must not exist.
"""
import json,re,subprocess,sys
from pathlib import Path
if len(sys.argv)!=4:raise SystemExit(__doc__)
source,pack_path,out=map(Path,sys.argv[1:])
if out.exists() or source.resolve()==out.resolve():raise SystemExit('Choose a new output path.')
if pack_path.stat().st_size>2_000_000:raise SystemExit('Story pack too large (2MB maximum).')
pack=json.loads(pack_path.read_text(encoding='utf-8'))
html=source.read_text(encoding='utf-8')
start=html.index('/* NOIR Story Pack v1:')
end=html.index('</script>',start)
script=html[start:end]
validator="const fs=require('node:fs');const api=new Function('module',fs.readFileSync(0,'utf8')+';return module.exports')({exports:{}});api.compile(JSON.parse(fs.readFileSync(process.argv[1],'utf8')));"
subprocess.run(['node','-e',validator,str(pack_path)],input=script,text=True,check=True)
payload=json.dumps(pack,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
pattern=r'(<script type="application/json" id="noirStoryData">).*?(</script>)'
html,n=re.subn(pattern,lambda m:m.group(1)+payload+m.group(2),html,flags=re.S)
if n!=1:raise SystemExit('Story slot not found exactly once.')
out.parent.mkdir(parents=True,exist_ok=True)
with out.open('x',encoding='utf-8') as f:f.write(html)
print('Validated story embedded:',out)
