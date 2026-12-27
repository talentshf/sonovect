"""Bounded applicability evidence for distro source-package advisories."""
import ctypes
import locale
import hashlib
from pathlib import Path
import platform
import shutil
import os
import sqlite3
import struct
import subprocess
import ssl
import _ssl


def dynamic_symbols(path, *, undefined):
    """Read ELF64 dynamic symbol names; do not execute inspected programs."""
    data = Path(path).read_bytes()
    if data[:6] != b'\x7fELF\x02\x01':
        raise ValueError('Expected little-endian ELF64')
    offset = struct.unpack_from('<Q', data, 40)[0]
    size, count = struct.unpack_from('<HH', data, 58)
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, offset + i * size) for i in range(count)]
    names = set()
    for section in sections:
        if section[1] != 11:
            continue
        strings = sections[section[6]]
        table = data[strings[4]:strings[4] + strings[5]]
        for pos in range(section[4], section[4] + section[5], section[9]):
            index, _, _, section_index, _, _ = struct.unpack_from('<IBBHQQ', data, pos)
            if (section_index == 0) == undefined and index:
                names.add(table[index:table.index(b'\0', index)].decode())
    return sorted(names)


def undefined_symbols(path):
    return dynamic_symbols(path, undefined=True)


def openssl_tls_probe():
    """Observe the stdlib TLS binding; not a claim about every native caller."""
    path = Path(_ssl.__file__)
    imports = undefined_symbols(path)
    forbidden = ('CMS_', 'OSSL_QUIC_', 'EVP_CipherInit', 'EVP_EncryptInit',
                 'EVP_DecryptInit', 'EVP_CIPHER_fetch')
    return {'version': ssl.OPENSSL_VERSION,
            'stdlib_ssl_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'non_tls_crypto_imports': [name for name in imports if name.startswith(forbidden)],
            'tls_ciphers': sorted({row['name'] for row in ssl.create_default_context().get_ciphers()})}


def openssl_backport_probe():
    import json
    root = Path('/usr/local/share/sonovect-os-security/source')
    receipt = root / 'openssl-verification.json'
    if not receipt.is_file():
        return {'verified': False}
    record = json.loads(receipt.read_text())
    lock = root / 'recipe/openssl-source-lock.json'
    expected = record.get('libraries', {})
    return {'verified': bool(expected) and all(Path(name).is_file()
                and hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest
                for name, digest in expected.items()),
            'source_version': record['source_version'],
            'lock_sha256': hashlib.sha256(lock.read_bytes()).hexdigest(),
            'receipt_lock_sha256': record['lock_sha256'],
            'upstream_tests_passed': record['upstream_tests_passed'],
            'peer_probe': record['peer_probe'],
            'cves': sorted({row['cve'] for row in record['patches']})}


def sqlite_store_probe():
    """Observe the shipped caller and its defensive connection, never a live DB."""
    try:
        from sonovect import store
    except ImportError:
        return {'profile': 'no-application-store'}
    root = Path(store.__file__).parent
    paths = ('api.py', 'config.py', 'filetrans.py', 'media.py', 'remote_input.py', 'store.py', 'worker.py')
    if not all((root / name).is_file() for name in paths):
        return {'profile': 'unsupported-application-store'}
    with sqlite3.connect(':memory:') as connection:
        store.harden_connection(connection)
        flags = {'defensive': connection.getconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE),
                 'trusted_schema': connection.getconfig(sqlite3.SQLITE_DBCONFIG_TRUSTED_SCHEMA),
                 'load_extension': connection.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION),
                 'attached_limit': connection.getlimit(sqlite3.SQLITE_LIMIT_ATTACHED),
                 'cell_size_check': connection.execute('PRAGMA cell_size_check').fetchone()[0]}
    return {'profile': 'fixed-server-store', 'connection': flags,
            'caller_files': {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in paths}}


def aligned_new_probe():
    library = ctypes.CDLL('libstdc++.so.6')
    function = getattr(library, '_ZnwmSt11align_val_tRKSt9nothrow_t')
    function.argtypes = [ctypes.c_size_t, ctypes.c_size_t, ctypes.c_void_p]
    function.restype = ctypes.c_void_p
    nothrow = ctypes.addressof(ctypes.c_byte.in_dll(library, '_ZSt7nothrow'))
    maximum = ctypes.c_size_t(-1).value
    probes = [(maximum - 8, 32), (maximum, 8), (maximum, 32), (maximum, 1024),
              (maximum, 65536), (maximum - 1, 16), (maximum - 1025, 1024),
              (maximum - 1024, 1024), (maximum - 65536, 65536)]
    results = [function(size, alignment, nothrow) is None for size, alignment in probes]
    libc = ctypes.CDLL(None)
    libc.free.argtypes = [ctypes.c_void_p]
    ordinary = function(64, 64, nothrow)
    valid = ordinary is not None and ordinary % 64 == 0
    if ordinary:
        libc.free(ordinary)
    return {'oversized_cases': len(probes), 'all_rejected': all(results), 'ordinary_allocation_valid': valid}


def sqlite_fts5_probe():
    with sqlite3.connect(':memory:') as conn:
        compiled = bool(conn.execute("SELECT sqlite_compileoption_used('ENABLE_FTS5')").fetchone()[0])
        registered = any(row[0] == 'fts5' for row in conn.execute('PRAGMA module_list'))
        try:
            conn.execute('CREATE VIRTUAL TABLE probe USING fts5(value)')
        except sqlite3.OperationalError as error:
            if str(error) != 'no such module: fts5':
                raise
            usable = False
        else:
            usable = True
        return dict(compiled=compiled, registered=registered, usable=usable)


def pam_econf_linked():
    paths = [p for p in Path('/usr/lib').rglob('*.so*') if p.is_file() and
             (p.name.startswith('libpam.so') or p.name.startswith('pam_'))]
    if not paths:
        raise RuntimeError('PAM inventory missing')
    return any(b'libeconf.so' in p.read_bytes() for p in paths)


def collect():
    commands = ('bash', 'sh', 'dash', 'perl', 'ldd', 'grep', 'egrep', 'fgrep', 'diff', 'diff3', 'cmp', 'sdiff',
                'tar', 'rmt', 'chown', 'chgrp', 'sort', 'uniq', 'unexpand',
                'login', 'su', 'chfn', 'chsh', 'sulogin', 'init', 'apt-key', 'getfacl', 'setfacl', 'chacl', 'getfattr', 'setfattr',
                'bzip2recover', 'nscd', 'systemd-oomd', 'systemd-journald',
                'newuidmap', 'newgidmap', 'pod2text', 'gcc', 'g++', 'apt', 'apt-get', 'apt-cache', 'openssl', 'dpkg-source')
    modules = {'file_path': [], 'meta_yaml': [], 'module_load': [], 'net_ftp': [], 'econf': [], 'file_temp': [], 'pod_text': [], 'nscd': [], 'systemd_programs': [], 'pam_userdb': [], 'sqlite_zipfile': [], 'apt_methods': [], 'apt_libraries': [], 'dpkg_source': []}
    for directory in ('/usr', '/sbin', '/bin'):
        for path in Path(directory).rglob('*'):
            if not path.is_file():
                continue
            if path.name.startswith('libeconf.so'):
                modules['econf'].append(str(path))
            if path.suffix == '.pm':
                for key, suffix in (('file_path', 'File/Path.pm'), ('meta_yaml', 'CPAN/Meta/YAML.pm'),
                                    ('module_load', 'Module/Load.pm'), ('net_ftp', 'Net/FTP.pm')):
                    if str(path).endswith('/' + suffix):
                        modules[key].append(str(path))
            if path.name == 'Temp.pm' and path.parent.name == 'File':
                modules['file_temp'].append(str(path))
            if path.name == 'Text.pm' and path.parent.name == 'Pod':
                modules['pod_text'].append(str(path))
            if '/Dpkg/Source/' in str(path):
                modules['dpkg_source'].append(str(path))
            if path.name == 'nscd':
                modules['nscd'].append(str(path))
            if path.name == 'pam_userdb.so':
                modules['pam_userdb'].append(str(path))
            if path.name == 'zipfile.so':
                modules['sqlite_zipfile'].append(str(path))
            if path.name.startswith('libapt-') and '.so' in path.name:
                modules['apt_libraries'].append(str(path))
            if '/apt/methods/' in str(path):
                modules['apt_methods'].append(str(path))
            if path.name in ('systemd', 'systemd-oomd', 'systemd-journald'):
                modules['systemd_programs'].append(str(path))
    dash = shutil.which('dash')
    dash_unicode = subprocess.check_output([dash, '-c', "printf '\\u0041'"]) if dash else None
    libraries = {}
    for name in ('libstdc++.so.6', 'libc.so.6', 'libsqlite3.so.0', 'libz.so.1', 'libssl.so.3', 'libcrypto.so.3'):
        path = next(Path('/usr/lib').rglob(name), None)
        if path:
            path = path.resolve()
            libraries[name] = {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    status = Path('/proc/self/status').read_text()
    command_paths = {}
    for name in commands:
        paths = [Path(directory) / name for directory in ('/usr/bin', '/usr/sbin', '/usr/libexec', '/bin', '/sbin')]
        command_paths[name] = sorted({str(path.resolve()) for path in paths if path.is_file() or path.is_symlink()})
    sqlite_library = ctypes.CDLL('libsqlite3.so.0')
    cpp = libraries.get('libstdc++.so.6')
    defined = dynamic_symbols(cpp['path'], undefined=False) if cpp else []
    return {'architecture': platform.machine(), 'libc_runtime': platform.libc_ver(),
            'uid': os.getuid(), 'gid': os.getgid(),
            'effective_capabilities': next(line.split()[1] for line in status.splitlines() if line.startswith('CapEff:')),
            'no_new_privileges': next(line.split()[1] for line in status.splitlines() if line.startswith('NoNewPrivs:')),
            'sqlite_runtime': sqlite3.sqlite_version,
            'openssl_tls': openssl_tls_probe(),
            'openssl_backport': openssl_backport_probe(),
            'sqlite_store': sqlite_store_probe(),
            'sqlite_fts5': sqlite_fts5_probe(), 'pam_econf_linked': pam_econf_linked(),
            'cpp_templates': {
                'parallel_algorithm_exports': [name for name in defined if '__gnu_parallel' in name and '_Settings' not in name],
                'vector_bool_exports': [name for name in defined if '_ZNSt6vectorIb' in name],
                'bitset_exports': [name for name in defined if '_ZNSt6bitsetI' in name]},
            'commands': command_paths,
            'sqlite_zipfile_export': hasattr(sqlite_library, 'sqlite3_zipfile_init'),
            'modules': {k: sorted(set(v)) for k, v in modules.items()},
            'dash_imports_fnmatch': bool(dash and 'fnmatch' in undefined_symbols(dash)),
            'dash_unicode_escape_supported': dash_unicode == b'A',
            'aligned_new': aligned_new_probe(), 'libraries': libraries,
            'compiler_headers_present': Path('/usr/include/c++').exists(),
            'gettext_locale': {'lc_messages': locale.setlocale(locale.LC_MESSAGES),
                'lc_all': os.getenv('LC_ALL'), 'language': os.getenv('LANGUAGE'),
                'ssh_server_present': shutil.which('sshd') is not None}}
