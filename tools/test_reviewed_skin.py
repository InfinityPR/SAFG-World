"""Keep the deployed PR #41 release immutable without relaxing upload limits."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import publish

ROOT=Path(__file__).resolve().parents[1]
KEY='igundenisse195'
DEPLOYED_FINGERPRINT='4f2b34ef235c61626879fbbcff5c271ec708df943a601cdc885de411aea7f807'


class ReviewedSkin(unittest.TestCase):
    def setUp(self):
        self.source=ROOT/'shaders'/KEY
        if not self.source.is_dir():
            self.skipTest('The source release exists in the public repository, not the seed template.')

    def test_exact_reviewed_source_preserves_published_fingerprint(self):
        original=(self.source/'denisse.png').read_bytes()
        release,files,fingerprint=publish.read_release(self.source)
        self.assertEqual(fingerprint,DEPLOYED_FINGERPRINT)
        self.assertEqual(release['github'],'https://github.com/InfinityPR/SAFG-World/pull/41')
        self.assertEqual(hashlib.sha256(files['denisse.png']).hexdigest(),
                         'c9c9e3541bc7f21e58b29c12f0186ea5f1ed2afb1ad2102aa08d882128dae75d')
        with Image.open(io.BytesIO(files['denisse.png'])) as image:
            self.assertEqual(image.size,(256,256))
        self.assertEqual((self.source/'denisse.png').read_bytes(),original)

    def test_other_oversized_sources_and_changed_model_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder=Path(temporary)/KEY
            shutil.copytree(self.source,folder)
            Image.new('RGB',(283,565),(20,30,40)).save(folder/'denisse.png')
            with self.assertRaisesRegex(ValueError,'256x256'):
                publish.read_release(folder)
            shutil.copyfile(self.source/'denisse.png',folder/'denisse.png')
            spec=json.loads((folder/'request.json').read_text())
            spec['model']=194
            (folder/'request.json').write_text(json.dumps(spec))
            with self.assertRaisesRegex(ValueError,'256x256'):
                publish.read_release(folder)

    def test_merge_verification_pins_original_upload_and_exact_repair(self):
        release,files,_=publish.read_release(self.source)
        metadata={'merged':True,'merged_by':{'login':'InfinityPR'},'base':{'ref':'main',
            'repo':{'full_name':publish.REPOSITORY}},'changed_files':2}
        records=[]
        for name in ('request.json','denisse.png'):
            source=(self.source/name).read_bytes()
            records.append({'filename':'shaders/'+KEY+'/'+name,'status':'added',
                'sha':hashlib.sha1(b'blob '+str(len(source)).encode()+b'\0'+source).hexdigest()})
        with patch.object(publish,'github',side_effect=lambda path:records if '/files?' in path else metadata):
            publish.verify_merge(ROOT,KEY,release,files)
            with self.assertRaisesRegex(ValueError,'derived exactly'):
                publish.verify_merge(ROOT,KEY,release,{'denisse.png':b'changed'})
            records[-1]['sha']='0'*40
            with self.assertRaisesRegex(ValueError,'exact asset bytes'):
                publish.verify_merge(ROOT,KEY,release,files)


if __name__=='__main__':
    unittest.main()
