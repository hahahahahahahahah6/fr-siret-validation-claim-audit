import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from fr_siret_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('SIRET', 'French SIRET', 'France SIRET', 'FR SIRET', 'fr.siret', 'French establishment identification number'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        self.assertEqual(claims('We validate establishment number'), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate SIRET\n```\n~~~\ncheck fr.siret\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.fr.siret\nstdnum.fr.siret.validate(x)', 'import stdnum.fr.siret as c\nc.is_valid(x)', 'from stdnum.fr import siret as c\nc.validate(x)', 'from stdnum.fr.siret import validate as v\nv(x)', 'validate_fr_siret(x)', 'is_valid_french_siret(x)', 'check_france_siret(x)', 'validate_siret(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.fr.siret import validate as v\nv = other\nv(x)', 'from stdnum.fr import siret as c\nc = other\nc.validate(x)', 'validate_siret = other\nvalidate_siret(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.fr.siren', 'stdnum.fr.accise', 'stdnum.fr.nif', 'stdnum.fr.nir', 'stdnum.fr.rcs', 'stdnum.fr.tva'):
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_siret\nvalidate_siret(x)', f'from stdnum.fr import {module.rsplit(".", 1)[1]} as c\nc.validate(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate SIRET.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.fr.siret import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'fr_siret_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-fr-siret-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate SIRET.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.fr.siret import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-fr-siret-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check SIRET.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'fr_siret_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'fr_siret_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        import pkgutil
        import stdnum.fr
        from stdnum.fr import siret
        self.assertTrue({'accise', 'nif', 'nir', 'rcs', 'siren', 'siret', 'tva'}.issubset({m.name for m in pkgutil.iter_modules(stdnum.fr.__path__)}))
        for name in ('compact', 'validate', 'is_valid', 'format', 'to_siren', 'to_tva'):
            self.assertTrue(callable(getattr(siret, name)))
        for name in ('calc_check_digit', 'calc_check_digits', 'checksum', 'info', 'split', 'mask', 'get_type'):
            self.assertFalse(hasattr(siret, name), name)

    def test_valid_and_errors(self):
        from stdnum.fr import siret
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for value, expected in (('73282932000074', '73282932000074'), ('732 829 320 00074', '73282932000074'), ('732.829.320.00074', '73282932000074'), (' 73282932000074\n', '73282932000074'), ('７３２８２９３２００００７４', '73282932000074'), ('00000000000000', '00000000000000'), ('35600000000001', '35600000000001'), ('35600000000048', '35600000000048')):
            self.assertEqual(siret.validate(value), expected)
            self.assertTrue(siret.is_valid(value))
        for error, values in ((InvalidFormat, ('', ' ', '732-829-320-00074', '7328293200007A', '73282932000074 extra')), (InvalidLength, ('7328293200007', '732829320000740')), (InvalidChecksum, ('73282932000079', '73282932100072', '35600000000002', '35600000012345'))):
            for value in values:
                with self.subTest(value=value), self.assertRaises(error):
                    siret.validate(value)
                self.assertFalse(siret.is_valid(value))

    def test_helpers(self):
        from stdnum.fr import siret
        for value, expected in (('', ''), ('abc', 'abc'), ('732-829-320-00074', '732-829-320-00074'), ('732.829 320.00074', '73282932000074')):
            self.assertEqual(siret.compact(value), expected)
        for value, expected in (('73282932000074', '732 829 320 00074'), ('73282932000079', '732 829 320 00079'), ('', '   '), ('123', '123   '), ('abcdefghijklmn', 'abc def ghi jklmn')):
            self.assertEqual(siret.format(value), expected)
        self.assertEqual(siret.format('73282932000074', '-'), '732-829-320-00074')
        for value, expected in (('732 829 320 00074', '732 829 320'), ('', ''), ('123', '123'), ('abc73282932000074', 'abc732829320')):
            self.assertEqual(siret.to_siren(value), expected)
        for value, expected in (('73282932000074', '44732829320'), ('732 829 320 00074', '44 732 829 320'), ('', '12'), ('123', '90123')):
            self.assertEqual(siret.to_tva(value), expected)
        with self.assertRaises(ValueError):
            siret.to_tva('abc73282932000074')
