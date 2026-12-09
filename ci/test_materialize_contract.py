import pathlib, shutil, tempfile, unittest
import materialize
ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE_FORM = (ROOT/'charts'/'cluster-worker').is_dir()

class MaterializeContract(unittest.TestCase):
    def test_archive_free_checkout_has_materializer(self):
        self.assertTrue((ROOT/'ci/materialize.py').is_file())

    @unittest.skipUnless(SOURCE_FORM, 'materialized form contains verified archives, not source dirs')
    def test_two_clean_builds_match_pinned_archive_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=materialize.materialize(ROOT, pathlib.Path(tmp)/'a')
            b=materialize.materialize(ROOT, pathlib.Path(tmp)/'b')
            left={p.name:p.read_bytes() for p in (a/'charts').glob('*.tgz')}
            right={p.name:p.read_bytes() for p in (b/'charts').glob('*.tgz')}
            self.assertEqual(len(left),4); self.assertEqual(left,right)

    @unittest.skipUnless(SOURCE_FORM, 'materialized form contains verified archives, not source dirs')
    def test_tampered_leaf_is_rejected_and_leaves_no_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp=pathlib.Path(tmp); source=temp/'source'; out=temp/'out'
            shutil.copytree(ROOT,source,ignore=shutil.ignore_patterns('.git','__pycache__','*.pyc'))
            with (source/'charts/postgresql/Chart.yaml').open('a') as f:f.write('\n# tampered\n')
            with self.assertRaisesRegex(ValueError,'checksum mismatch'): materialize.materialize(source,out)
            self.assertFalse(out.exists())

    @unittest.skipUnless(SOURCE_FORM, 'materialized form contains verified archives, not source dirs')
    def test_unexpected_leaf_and_symlink_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp=pathlib.Path(tmp); source=temp/'source'
            shutil.copytree(ROOT,source,ignore=shutil.ignore_patterns('.git','__pycache__','*.pyc'))
            (source/'charts/unexpected').mkdir()
            with self.assertRaisesRegex(ValueError,'exactly the four'): materialize.materialize(source,temp/'out')
            (source/'charts/unexpected').rmdir()
            (source/'charts/postgresql/unsafe-link').symlink_to('/etc/passwd')
            with self.assertRaisesRegex(ValueError,'symlinks'): materialize.materialize(source,temp/'out')
            self.assertFalse((temp/'out').exists())
if __name__=='__main__': unittest.main()
