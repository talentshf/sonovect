"""Safety gates must reject plausible deployment drift before publication."""
import copy
import re
from sonovect import __version__
import json
import importlib.util
import sys
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from check_release import ROLES, validate, validate_configuration


class ReleaseConfigurationTests(unittest.TestCase):
    def test_release_and_local_build_defaults_agree(self):
        import check_release
        self.assertEqual(check_release.source_version(), __version__)
        files = [ROOT / "Dockerfile", ROOT / "deploy/Dockerfile.wyoming",
                 *(ROOT / "providers/speech").glob("*/Dockerfile"), *(ROOT / "deploy").glob("compose*.yml")]
        for file in files:
            for value in re.findall(r"(?:ARG VERSION=|ARG CORE_BASE=sonovect:|SONOVECT_VERSION:-|:-sonovect(?:-worker)?:)([0-9][^}\s]*)", file.read_text()):
                self.assertEqual(value, __version__, file.name)
        for name in ["docs/agent-setup.md", "docs/agent-setup.zh-CN.md", "docs/mcp.md",
                     "docs/configuration.md", "docs/configuration.zh-CN.md", "skills/sonovect/SKILL.md"]:
            text = (ROOT / name).read_text()
            self.assertIn(__version__, text)
            self.assertIn("sonovect_diagnostics", text)
        self.assertEqual(json.loads((ROOT / "contracts/capabilities.example.json").read_text())["version"], __version__)

    def test_source_distribution_includes_wyoming_build_inputs(self):
        import fnmatch
        lines = (ROOT / "MANIFEST.in").read_text().splitlines()
        patterns = [item for line in lines if line.startswith("recursive-include deploy ") for item in line.split()[2:]]
        for name in ("Dockerfile.wyoming", "requirements.wyoming.lock"):
            self.assertTrue((ROOT / "deploy" / name).is_file())
            self.assertTrue(any(fnmatch.fnmatchcase(name, pat) for pat in patterns), name)

    def test_release_requires_the_optional_wyoming_image_too(self):
        roles = ROLES - {'wyoming'}
        with self.assertRaisesRegex(ValueError, 'incomplete_or_duplicate_image_roles'):
            validate(ROOT, [{'role': role} for role in roles], 'revision', __version__)

    def test_duplicate_role_cannot_replace_a_missing_image(self):
        roles = [role for role in ROLES if role != 'wyoming'] + ['core']
        with self.assertRaisesRegex(ValueError, 'incomplete_or_duplicate_image_roles'):
            validate(ROOT, [{'role': role} for role in roles], 'revision', __version__)

    def config(self):
        s={'user':'10001:10001','cap_drop':['ALL'],'security_opt':['no-new-privileges:true']}
        return {'services':{'api':copy.deepcopy(s),'worker':copy.deepcopy(s),'speech-measurements':copy.deepcopy(s)}}

    def test_reject_privilege_escalation_and_private_port_exposure(self):
        for patch in [{'privileged':True},{'cap_drop':[]},{'security_opt':[]},{'user':'0'},{'ports':['8086:8086']}]:
            config=self.config();config['services']['speech-measurements'].update(patch)
            with self.assertRaises(ValueError):validate_configuration(config)
        self.assertTrue(validate_configuration(self.config()))

    def test_queue_and_weights_cannot_share_one_storage_source(self):
        for volumes in [['shared:/data','shared:/models'],[{'source':'shared','target':'/data'},{'source':'shared','target':'/models/cache'}]]:
            config=self.config();config['services']['worker']['volumes']=volumes
            with self.assertRaisesRegex(ValueError,'storage_overlap'):validate_configuration(config)

    def test_cross_service_queue_model_storage_overlap_rejected(self):
        config=self.config()
        config['services']['api']['volumes']=['shared:/data']
        config['services']['speech-measurements']['volumes']=['shared:/models']
        with self.assertRaisesRegex(ValueError,'across_services'):validate_configuration(config)


if __name__=='__main__':unittest.main()
