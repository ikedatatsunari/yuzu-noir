"""Local Blender-to-engine skeletal acceptance test. No render/FPS claim."""
import json,subprocess,sys,tempfile
from pathlib import Path
tools=Path(__file__).resolve().parent;base=Path(sys.argv[1]).resolve()
def blender(script,*args):
    subprocess.run(['blender','-b','--factory-startup','--python-exit-code','1','--python',str(tools/script),'--',*map(str,args)],check=True)
with tempfile.TemporaryDirectory() as d:
    t=Path(d);glb=t/'rig.glb';asset=t/'rig.json';ref=t/'reference.json'
    blender('test_skin_fixture_blender.py',glb)
    blender('import_character_blender.py',glb,asset,'--skin','--fps',30)
    blender('test_skin_reference_blender.py',glb,ref)
    subprocess.run(['node',str(tools/'test_skeletal.cjs'),str(base),str(asset),str(ref)],check=True)
    model=json.loads(asset.read_text())
    pack={'schema':1,'assets':{'rig_fixture':model},'roster':[{'id':f'fixture{i}','name':f'Fixture {i}','model':'rig_fixture'} for i in range(3)]}
    path=t/'pack.json';path.write_text(json.dumps(pack))
    subprocess.run([sys.executable,str(tools/'embed_cast.py'),str(base),str(path),str(t/'demo.html')],check=True)
    print('SKIN_PIPELINE_PASS')
