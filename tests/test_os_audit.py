import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('os_audit', Path(__file__).parents[1] / 'scripts/check_os_audit.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class OSAuditTests(unittest.TestCase):
    def fixture(self, advisory='CVE-2026-78408', name='util-linux', version='2.42.4-1~sonovect13.1'):
        packages = [{'package': name, 'version': version, 'source': name, 'source_version': version}]
        packages += [{'package': 'fixture'+str(i), 'version': '1', 'source': 'fixture', 'source_version': '1'} for i in range(50)]
        facts = dict(packages=packages, systemd_homed_paths=[], archive_tar_paths=[], setid_paths=[])
        audit = {'Metadata': {'OS': {'Family': 'debian', 'Name': '13.7'}}, 'Results': [{'Type': 'debian',
                 'Packages': [{'Name': p['package'], 'Version': p['version']} for p in packages],
                 'Vulnerabilities': [{'VulnerabilityID': advisory, 'PkgName': name, 'InstalledVersion': version, 'Severity': 'HIGH'}]}]}
        return audit, facts

    def test_exact_backport_is_reviewed_but_raw_match_is_retained(self):
        audit, facts = self.fixture()
        value = module.classify(audit, facts)
        self.assertEqual(value['raw_matches'], 1)
        self.assertEqual(value['reviewed_high_critical'][0]['status'], 'fixed-by-source-backport')
        self.assertEqual(value['unresolved_high_critical'], [])

    def test_unknown_or_drifted_high_fails(self):
        for kwargs in ({'advisory': 'CVE-2099-unknown'}, {'version': '2.41.5-0+deb13u1'}):
            audit, facts = self.fixture(**kwargs)
            self.assertEqual(len(module.classify(audit, facts)['unresolved_high_critical']), 1)

    def test_scanner_epoch_and_debian_revision_are_not_lost(self):
        audit, facts = self.fixture()
        facts['packages'][0]['version'] = '1:2.42.4-1~sonovect13.1'
        audit['Results'][0]['Packages'][0].update(Version='2.42.4', Epoch=1, Release='1~sonovect13.1')
        self.assertFalse(module.classify(audit, facts)['unresolved_high_critical'])
        audit['Results'][0]['Packages'][0]['Epoch'] = 2
        with self.assertRaises(ValueError):
            module.classify(audit, facts)

    def test_missing_component_exception_requires_exact_package_and_absence(self):
        audit, facts = self.fixture('CVE-2026-16742', 'systemd', '257.13-1~deb13u1')
        self.assertEqual(module.classify(audit, facts)['reviewed_high_critical'][0]['justification'], 'vulnerable_code_not_present')
        for key in ('systemd_homed_paths', 'setid_paths'):
            changed = copy.deepcopy(facts)
            changed[key] = ['/unexpected/file']
            self.assertTrue(module.classify(audit, changed)['unresolved_high_critical'])

    def test_incomplete_scan_and_inventory_mismatch_fail_closed(self):
        audit, facts = self.fixture()
        for changed in ({}, {**audit, 'Results': []}):
            with self.assertRaises(ValueError):
                module.classify(changed, facts)
        facts['packages'][0]['version'] = 'another'
        with self.assertRaises(ValueError):
            module.classify(audit, facts)

    def test_medium_findings_are_preserved_not_silently_marked_fixed(self):
        audit, facts = self.fixture()
        audit['Results'][0]['Vulnerabilities'][0]['Severity'] = 'MEDIUM'
        value = module.classify(audit, facts)
        self.assertEqual(value['residual_lower_severity'][0]['severity'], 'MEDIUM')
        self.assertEqual(value['reviewed_high_critical'], [])
        self.assertEqual(len(value['unresolved_lower_severity']), 1)

    def test_low_absence_is_not_accepted_without_observed_file_evidence(self):
        audit, facts = self.fixture('CVE-2026-82560', 'perl', '5.40.1-6+deb13u1')
        audit['Results'][0]['Vulnerabilities'][0]['Severity'] = 'MEDIUM'
        self.assertTrue(module.classify(audit, facts)['unresolved_lower_severity'])
        facts['residual'] = {'commands': {'perl': [], 'pod2text': []}, 'modules': {'pod_text': []}}
        self.assertFalse(module.classify(audit, facts)['unresolved_lower_severity'])
        facts['residual']['modules']['pod_text'] = ['/usr/lib/perl/Pod/Text.pm']
        self.assertTrue(module.classify(audit, facts)['unresolved_lower_severity'])

    def test_library_patch_version_must_match_current_policy(self):
        audit, facts = self.fixture('CVE-2026-27171', 'zlib', '1:1.3.dfsg+really1.3.1-1+deb13u1+sonovect13.2')
        audit['Results'][0]['Vulnerabilities'][0]['Severity'] = 'MEDIUM'
        self.assertFalse(module.classify(audit, facts)['unresolved_lower_severity'])
        facts['packages'][0]['source_version'] = '1:1.3.dfsg+really1.3.1-1'
        self.assertTrue(module.classify(audit, facts)['unresolved_lower_severity'])

    def test_reviewed_boundary_remains_explicit_and_requires_supported_profile(self):
        audit, facts = self.fixture('CVE-2019-1010022', 'glibc', '2.44-7~sonovect13.1')
        audit['Results'][0]['Vulnerabilities'][0]['Severity'] = 'LOW'
        facts['residual'] = {'uid': 10001, 'effective_capabilities': '0000000000000000',
                             'no_new_privileges': '1', 'commands': {x: [] for x in ['sh', 'bash', 'dash', 'perl']}}
        value = module.classify(audit, facts)
        self.assertEqual(value['reviewed_lower_severity'][0]['status'], 'reviewed-service-boundary')
        facts['residual']['uid'] = 0
        self.assertTrue(module.classify(audit, facts)['unresolved_lower_severity'])

    def test_specific_loader_entry_requires_actual_ldd_absence(self):
        audit, facts = self.fixture('CVE-2019-1010023', 'glibc', '2.44-7~sonovect13.1')
        audit['Results'][0]['Vulnerabilities'][0]['Severity'] = 'LOW'
        facts['residual'] = {'uid':10001,'effective_capabilities':'0000000000000000',
                             'no_new_privileges':'1','commands':{x:[] for x in ['sh','bash','dash','perl']}}
        self.assertTrue(module.classify(audit,facts)['unresolved_lower_severity'])
        facts['residual']['commands']['ldd'] = []
        self.assertFalse(module.classify(audit,facts)['unresolved_lower_severity'])
        facts['residual']['commands']['ldd'] = ['/usr/bin/ldd']
        self.assertTrue(module.classify(audit,facts)['unresolved_lower_severity'])


class NewRuntimeBoundaryTests(unittest.TestCase):
    fixture = OSAuditTests.fixture

    def test_sqlite_fixed_source_cannot_qualify_an_older_library(self):
        cid = 'CVE-2026-119373'
        audit, facts = self.fixture(cid, 'sqlite3', '3.55.0-1~sonovect13.1')
        accepted = module.classify(audit, facts)
        self.assertFalse(accepted['unresolved_high_critical'])
        self.assertEqual(accepted['reviewed_high_critical'][0]['status'], 'fixed-by-source-backport')
        facts['packages'][0]['source_version'] = '3.53.4-2~sonovect13.1'
        self.assertTrue(module.classify(audit, facts)['unresolved_high_critical'])

    def test_apt_absence_requires_downloaders_and_shared_libraries_absent(self):
        audit, facts = self.fixture('CVE-2026-109518', 'apt', '3.0.3')
        facts['residual'] = {'commands': {key: [] for key in ('apt', 'apt-get', 'apt-cache')},
                             'modules': {'apt_methods': [], 'apt_libraries': []}}
        self.assertFalse(module.classify(audit, facts)['unresolved_high_critical'])
        for key in facts['residual']['commands']:
            bad = copy.deepcopy(facts); bad['residual']['commands'][key] = ['/usr/bin/' + key]
            self.assertTrue(module.classify(audit, bad)['unresolved_high_critical'])
        for key in facts['residual']['modules']:
            bad = copy.deepcopy(facts); bad['residual']['modules'][key] = ['/usr/lib/affected']
            self.assertTrue(module.classify(audit, bad)['unresolved_high_critical'])
            del bad['residual']['modules'][key]
            self.assertTrue(module.classify(audit, bad)['unresolved_high_critical'])

    def test_current_apt_key_record_requires_exact_version_and_observed_absence(self):
        audit, facts = self.fixture('CVE-2011-3374', 'apt', '3.0.4')
        audit['Results'][0]['Vulnerabilities'][0]['Severity'] = 'LOW'
        self.assertTrue(module.classify(audit, facts)['unresolved_lower_severity'])
        facts['residual'] = {'commands': {'apt-key': []}}
        self.assertFalse(module.classify(audit, facts)['unresolved_lower_severity'])
        facts['residual']['commands']['apt-key'] = ['/usr/bin/apt-key']
        self.assertTrue(module.classify(audit, facts)['unresolved_lower_severity'])
        facts['residual']['commands']['apt-key'] = []
        facts['packages'][0]['source_version'] = '3.0.5'
        self.assertTrue(module.classify(audit, facts)['unresolved_lower_severity'])

    def test_pod_text_absence_requires_formatter_and_interpreter_absent(self):
        audit, facts = self.fixture('CVE-2026-82560', 'perl', '5.40.1-6+deb13u1')
        audit['Results'][0]['Vulnerabilities'][0]['Severity'] = 'MEDIUM'
        facts['residual'] = {'commands': {'perl': [], 'pod2text': []}, 'modules': {'pod_text': []}}
        self.assertFalse(module.classify(audit, facts)['unresolved_lower_severity'])
        facts['residual']['modules']['pod_text'] = ['/usr/lib/Pod/Text.pm']
        self.assertTrue(module.classify(audit, facts)['unresolved_lower_severity'])

    def test_cpp_parser_residual_requires_exact_identity_and_observed_restrictions(self):
        cid = 'CVE-2026-115456'
        audit, facts = self.fixture(cid, 'gcc-14', '14.2.0-19')
        audit['Results'][0]['Vulnerabilities'][0]['Severity'] = 'LOW'
        proof = module.POLICY[cid]['proof']
        facts['residual'] = {'uid': 10001, 'effective_capabilities': '0000000000000000',
            'no_new_privileges': '1', 'compiler_headers_present': False,
            'commands': {key: [] for key in ('sh', 'bash', 'dash', 'perl', 'gcc', 'g++')},
            'libraries': {'libstdc++.so.6': {'sha256': proof['library_sha256']}}}
        result = module.classify(audit, facts)
        self.assertEqual(result['reviewed_lower_severity'][0]['status'], 'reviewed-service-boundary')
        self.assertEqual(result['raw_matches'], 1)
        mutations = [lambda f: f['residual'].update(uid=0),
            lambda f: f['residual'].update(no_new_privileges='0'),
            lambda f: f['residual'].update(effective_capabilities='0000000000000001'),
            lambda f: f['residual'].update(compiler_headers_present=True),
            lambda f: f['residual']['commands'].update(gcc=['/usr/bin/gcc']),
            lambda f: f['residual']['commands'].pop('sh'),
            lambda f: f['residual']['libraries']['libstdc++.so.6'].update(sha256='changed'),
            lambda f: f.update(setid_paths=['/usr/bin/su']),
            lambda f: f['packages'][0].update(source_version='14.2.0-20')]
        for mutate in mutations:
            bad = copy.deepcopy(facts); mutate(bad)
            self.assertTrue(module.classify(audit, bad)['unresolved_lower_severity'])

    def test_cpp_header_review_also_requires_actual_exports_and_exact_library(self):
        cid = 'CVE-2026-114690'
        audit, facts = self.fixture(cid, 'gcc-14', '14.2.0-19')
        audit['Results'][0]['Vulnerabilities'][0]['Severity'] = 'MEDIUM'
        proof = module.POLICY[cid]['proof']
        fields = ('parallel_algorithm_exports', 'vector_bool_exports', 'bitset_exports')
        facts['residual'] = {'compiler_headers_present': False, 'cpp_templates': {key: [] for key in fields},
                             'libraries': {'libstdc++.so.6': {'sha256': proof['library_sha256']}}}
        self.assertFalse(module.classify(audit, facts)['unresolved_lower_severity'])
        for key in fields:
            bad = copy.deepcopy(facts); bad['residual']['cpp_templates'][key] = ['affected_export']
            self.assertTrue(module.classify(audit, bad)['unresolved_lower_severity'])
        for key in ('cpp_templates', 'libraries', 'compiler_headers_present'):
            bad = copy.deepcopy(facts); del bad['residual'][key]
            self.assertTrue(module.classify(audit, bad)['unresolved_lower_severity'])


class GettextBoundaryTests(unittest.TestCase):
    fixture = OSAuditTests.fixture
    def test_locale_boundary_requires_all_actual_profile_fields(self):
        audit,facts=self.fixture('CVE-2026-84243','glibc','2.44-7~sonovect13.1')
        audit['Results'][0]['Vulnerabilities'][0]['Severity']='MEDIUM'
        facts['residual']={'uid':10001,'effective_capabilities':'0000000000000000','no_new_privileges':'1',
            'commands':{k:[] for k in ('sh','bash','dash','perl')},
            'gettext_locale':{'lc_messages':'C','lc_all':'C.UTF-8','language':'C.UTF-8','ssh_server_present':False}}
        self.assertFalse(module.classify(audit,facts)['unresolved_lower_severity'])
        for key,value in [('lc_messages','en_US.UTF-8'),('lc_all','en_US.UTF-8'),('language','../catalog'),('ssh_server_present',True)]:
            bad=copy.deepcopy(facts);bad['residual']['gettext_locale'][key]=value
            self.assertTrue(module.classify(audit,bad)['unresolved_lower_severity'])


class Release040BoundaryTests(unittest.TestCase):
    fixture = OSAuditTests.fixture

    def test_openssl_requires_patched_source_tests_and_matching_library_bytes(self):
        cid = 'CVE-2026-95690'
        rule = module.POLICY[cid]
        audit, facts = self.fixture(cid, 'openssl', rule['source_version'])
        audit['Results'][0]['Vulnerabilities'][0]['Severity'] = 'MEDIUM'
        facts['residual'] = {'openssl_backport': dict(verified=True, upstream_tests_passed=True,
            peer_probe={'127.0.0.1': True, '::1': True},
            source_version=rule['source_version'], lock_sha256=rule['proof']['lock_sha256'],
            receipt_lock_sha256=rule['proof']['lock_sha256'], cves=rule['proof']['cves'])}
        result = module.classify(audit, facts)
        self.assertEqual(result['reviewed_lower_severity'][0]['status'], 'fixed-by-source-backport')
        for field, value in [('verified', False), ('upstream_tests_passed', False),
                ('peer_probe', {'127.0.0.1': True, '::1': False}),
                ('source_version', '3.5.7-1~deb13u3'), ('lock_sha256', 'wrong'),
                ('receipt_lock_sha256', 'wrong'), ('cves', [cid])]:
            bad = copy.deepcopy(facts)
            bad['residual']['openssl_backport'][field] = value
            self.assertTrue(module.classify(audit, bad)['unresolved_lower_severity'])
        facts['packages'][0]['source_version'] = '3.5.7-1~deb13u3'
        self.assertTrue(module.classify(audit, facts)['unresolved_lower_severity'])

    def test_glibc_source_fix_also_requires_expected_library_evidence(self):
        audit,facts=self.fixture('CVE-2026-100290','glibc','2.44-7~sonovect13.1')
        audit['Results'][0]['Vulnerabilities'][0]['Severity']=module.POLICY['CVE-2026-100290']['severity']
        proof=module.POLICY['CVE-2026-100290']['proof']
        facts['residual']={'uid':10001,'effective_capabilities':'0000000000000000','no_new_privileges':'1',
            'commands':{k:[] for k in ('sh','bash','dash','perl','grep','egrep','fgrep')},
            'libraries':{name:{'sha256':value} for name,value in proof['libraries'].items()}}
        self.assertFalse(module.classify(audit,facts)['unresolved_lower_severity'])
        del facts['residual']['libraries']
        self.assertTrue(module.classify(audit,facts)['unresolved_lower_severity'])

class Release050Tests(unittest.TestCase):
    fixture = OSAuditTests.fixture

    def test_fts5_must_be_absent_from_compiler_and_module_inventory(self):
        audit, facts = self.fixture('CVE-2026-154739', 'sqlite3', '3.55.0-1~sonovect13.1')
        facts['residual'] = {'sqlite_fts5': {'compiled': False, 'registered': False, 'usable': False}}
        self.assertFalse(module.classify(audit, facts)['unresolved_high_critical'])
        for key in facts['residual']['sqlite_fts5']:
            for value in (True, None):
                bad = copy.deepcopy(facts)
                bad['residual']['sqlite_fts5'][key] = value
                self.assertTrue(module.classify(audit, bad)['unresolved_high_critical'])
        facts['packages'][0]['source_version'] = '3.54.1-2~sonovect13.2'
        self.assertTrue(module.classify(audit, facts)['unresolved_high_critical'])

    def test_dpkg_requires_high_severity_and_no_source_unpacker(self):
        audit, facts = self.fixture('CVE-2026-91094', 'dpkg', '1.22.22')
        facts['residual'] = {'commands': {'dpkg-source': [], 'perl': []}, 'modules': {'dpkg_source': []}}
        self.assertFalse(module.classify(audit, facts)['unresolved_high_critical'])
        facts['residual']['modules']['dpkg_source'] = ['Source.pm']
        self.assertTrue(module.classify(audit, facts)['unresolved_high_critical'])

    def test_pam_requires_library_evidence_not_just_package_name(self):
        audit, facts = self.fixture('CVE-2026-137898', 'pam', '1.7.0-5')
        audit['Results'][0]['Vulnerabilities'][0]['Severity'] = 'LOW'
        facts['residual'] = {'modules': {'econf': []}, 'pam_econf_linked': False}
        self.assertFalse(module.classify(audit, facts)['unresolved_lower_severity'])
        del facts['residual']['pam_econf_linked']
        self.assertTrue(module.classify(audit, facts)['unresolved_lower_severity'])
