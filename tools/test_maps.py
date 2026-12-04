import json,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from maps import parse_map,validate_maps,publish_maps,LIMITS
from publish import read_release
class Maps(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.world=Path(self.tmp.name)/'world';self.world.mkdir();(self.world/'bases').mkdir();self.folder=self.world/'bases'/'test-v1';self.folder.mkdir()
  self.spec={'organization':'Example Gang','github':'https://github.com/InfinityPR/SAFG-World/pull/1','level':2,'map':'base.lua'}
  self.source=b'local objects={{16396,1339.6,285,18.5,0,0,-114,1,false,false,true,255,0,0}}\nlocal removals={{12847,33,1320,266,22,-1}}\nexecuteAnything()'
  self.write()
 def write(self):
  (self.folder/'request.json').write_text(json.dumps(self.spec));(self.folder/'base.lua').write_bytes(self.source)
 def test_converter_wrappers_are_data_only(self):
  d=parse_map(self.source);self.assertEqual(d['objects'][0][0],16396);self.assertFalse(d['objects'][0][8]);self.assertEqual(len(d['removals']),1)
 def test_rejects_dynamic_or_malformed_literals(self):
  for bad in [b'local objects={{foo(),1,2,3,0,0,0}}',b'local objects={{1,0/0,2,3,0,0,0}}',b'local objects={{1,1,2,3,0,0,0,true}}',b'local objects={{{1}}}',b'local objects={{1,1,2,3,0,0,0}} local objects={}']:
   with self.subTest(bad=bad),self.assertRaises((ValueError,OverflowError)):parse_map(bad)
 def test_limits_every_level(self):
  for level,kb in LIMITS.items():
   self.spec['level']=level;self.source=self.source.split(b'\n--padding')[0]+b'\n--padding'+b' '*(kb*1024)
   self.write()
   with self.subTest(level=level),self.assertRaisesRegex(ValueError,'size limit'):validate_maps(self.world)
 def test_only_same_repository_prs(self):
  self.spec['github']='https://github.com/attacker/repo/pull/1';self.write()
  with self.assertRaises(ValueError):validate_maps(self.world)
 def test_invalid_removals_models_worlds(self):
  for source in [b'local objects={{0,1,2,3,0,0,0}}',b'local objects={{1,4000,2,3,0,0,0}}',b'local objects={{1,1,2,3,0,0,0}} local removals={{1,-1,0,0,0,-1}}']:
   with self.assertRaises(ValueError):parse_map(source)
 def test_publish_immutable_data_and_pr_verification(self):
  resource=Path(self.tmp.name)/'resource';resource.mkdir();(resource/'meta.xml').write_text('<meta><script src="existing.lua" type="client"/></meta>')
  with patch('maps.subprocess.check_output',return_value='a'*40),patch('maps.verify_merge')as verify:
   publish_maps(self.world,resource,True);verify.assert_called_once()
  output=(resource/'world_bases/test-v1.json').read_text();self.assertNotIn('executeAnything',output);self.assertIn('16396',output)
  self.assertIn('existing.lua',(resource/'meta.xml').read_text());self.assertNotIn('base.lua"',(resource/'meta.xml').read_text())
  before=(resource/'world_bases_catalog.lua').read_bytes();self.source+=b'\n-- changed';self.write()
  with self.assertRaisesRegex(ValueError,'immutable'):publish_maps(self.world,resource)
  self.assertEqual(before,(resource/'world_bases_catalog.lua').read_bytes())
 def test_boundaries_accept_exact_source_size(self):
  self.source+=b'\n--'+b' '*(75*1024-len(self.source)-3);self.write();self.assertEqual(validate_maps(self.world)['test-v1'][0]['bytes'],75*1024)
 def material(self):
  from PIL import Image
  Image.new('RGBA',(128,256),(140,120,100,255)).save(self.folder/'wall.png')
  self.spec['materials']=[{'objects':[1],'texture':'wall_original','image':'wall.png'}];self.write()
 def test_material_publish_includes_exact_images_and_optional_downloads(self):
  self.material();resource=Path(self.tmp.name)/'resource';resource.mkdir();(resource/'meta.xml').write_text('<meta/>')
  image=(self.folder/'wall.png').read_bytes()
  with patch('maps.subprocess.check_output',return_value='a'*40),patch('maps.verify_merge')as verify:
   publish_maps(self.world,resource,True)
  self.assertEqual(verify.call_args.args[3],{'base.lua':self.source,'wall.png':image})
  self.assertEqual((resource/'world_bases/test-v1/wall.png').read_bytes(),image)
  self.assertIn('materialAssets',(resource/'world_bases_catalog.lua').read_text())
  self.assertIn('src="world_bases/test-v1/wall.png" download="false"',(resource/'meta.xml').read_text())
  from PIL import Image
  Image.new('RGBA',(128,256),(0,0,0,255)).save(self.folder/'wall.png')
  with self.assertRaisesRegex(ValueError,'immutable'):publish_maps(self.world,resource)
 def test_material_rejects_global_invalid_and_duplicate_targets(self):
  self.material()
  for field,value in [('objects',[0]),('objects',[2]),('objects',[True]),('objects',[1,1]),('texture','*'),('texture','wall?'),('image','../wall.png')]:
   with self.subTest(field=field,value=value):
    self.spec['materials']=[{'objects':[1],'texture':'wall_original','image':'wall.png'}]
    self.spec['materials'][0][field]=value;self.write()
    with self.assertRaises(ValueError):validate_maps(self.world)
  self.spec['materials']=[{'objects':[1],'texture':'wall_original','image':'wall.png'},{'objects':[1],'texture':'WALL_ORIGINAL','image':'wall.png'}];self.write()
  with self.assertRaisesRegex(ValueError,'Duplicate'):validate_maps(self.world)
 def test_material_image_limits_and_no_code(self):
  self.material()
  from PIL import Image
  Image.new('RGB',(513,256)).save(self.folder/'wall.png')
  with self.assertRaisesRegex(ValueError,'512x512'):validate_maps(self.world)
  self.material();self.spec['materials'][0]['fx']='custom.fx';self.write()
  with self.assertRaisesRegex(ValueError,'Each material'):validate_maps(self.world)
 def test_legacy_fingerprint_is_unchanged(self):
  import hashlib
  expected={**self.spec,'bytes':len(self.source),'sha256':hashlib.sha256(self.source).hexdigest()}
  result=validate_maps(self.world)['test-v1']
  self.assertEqual(result[0],expected)
  self.assertEqual(result[3],hashlib.sha256(json.dumps(expected,sort_keys=True).encode()).hexdigest())
 def test_merge_verification_checks_exact_base_blobs_and_reviewer(self):
  import hashlib
  from publish import verify_merge
  metadata={'merged':True,'merged_by':{'login':'InfinityPR'},'base':{'ref':'main','repo':{'full_name':'InfinityPR/SAFG-World'}},'changed_files':2}
  records=[]
  for name in ('request.json','base.lua'):
   content=(self.folder/name).read_bytes();sha=hashlib.sha1(b'blob '+str(len(content)).encode()+b'\0'+content).hexdigest()
   records.append({'filename':'bases/test-base/'+name,'status':'added','sha':sha})
  renamed=self.folder.parent/'test-base';self.folder.rename(renamed);self.folder=renamed
  def api(path):return records if '/files?'in path else metadata
  with patch('publish.github',side_effect=api):
   verify_merge(self.world,'test-base',self.spec,{'base.lua':self.source},'bases')
   records[1]['sha']='f'*40
   with self.assertRaisesRegex(ValueError,'exact asset bytes'):verify_merge(self.world,'test-base',self.spec,{'base.lua':self.source},'bases')
   metadata['merged_by']['login']='outsider'
   with self.assertRaisesRegex(ValueError,'InfinityPR'):verify_merge(self.world,'test-base',self.spec,{'base.lua':self.source},'bases')
if __name__=='__main__':unittest.main()
