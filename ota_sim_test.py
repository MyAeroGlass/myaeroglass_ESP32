"""
ota_sim_test.py - Simulates exactly what the ESP32 MicroPython OTA handler does.
Uses raw sockets + SSL + HTTP/1.0, no requests library.
Run from Mac: python3 ota_sim_test.py
"""

import socket
import ssl
import json

OTA_HOST   = 'myaeroglass.github.io'
OTA_PREFIX = '/myaeroglass_ESP32/firmware'
CHUNK_SIZE = 512

PASS = '\033[92mPASS\033[0m'
FAIL = '\033[91mFAIL\033[0m'
INFO = '\033[94mINFO\033[0m'


def open_socket(host, port, path):
    """Mirrors _open_socket() in ota_handler.py exactly."""
    ai = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    s  = socket.socket()
    s.settimeout(30)
    s.connect(ai[0][-1])
    ctx = ssl.create_default_context()
    s   = ctx.wrap_socket(s, server_hostname=host)
    req = 'GET %s HTTP/1.0\r\nHost: %s\r\nConnection: close\r\n\r\n' % (path, host)
    s.sendall(req.encode())
    return s


def skip_headers(s):
    """Mirrors _skip_headers() in ota_handler.py exactly."""
    buf = b''
    while not buf.endswith(b'\r\n\r\n'):
        c = s.read(1)
        if not c:
            break
        buf += c
    try:
        status = int(buf.split(b'\r\n')[0].split(b' ')[1])
    except Exception:
        status = 0
    print(f'  [{INFO}] Response headers ({len(buf)} bytes):')
    for line in buf.decode(errors='replace').split('\r\n')[:6]:
        if line:
            print(f'           {line}')
    return status, buf


def read_body(s):
    """Read full body in CHUNK_SIZE chunks, mirroring the OTA download loop."""
    buf = b''
    while True:
        chunk = s.read(CHUNK_SIZE)
        if not chunk:
            break
        buf += chunk
    return buf


def test_manifest():
    print('\n── Test 1: Fetch firmware/latest manifest ─────────────────────────')
    path = OTA_PREFIX + '/latest'
    print(f'  GET https://{OTA_HOST}{path}')
    try:
        s = open_socket(OTA_HOST, 443, path)
        code, raw_headers = skip_headers(s)
        print(f'  [{INFO}] HTTP status: {code}')

        if code != 200:
            print(f'  [{FAIL}] Expected 200, got {code}')
            if code in (301, 302):
                print(f'           Redirect detected — OTA handler does not follow redirects')
            s.close()
            return None

        body = read_body(s)
        s.close()
        print(f'  [{INFO}] Body size: {len(body)} bytes')

        manifest = json.loads(body)
        version  = manifest.get('version', '?')
        files    = manifest.get('files', [])
        print(f'  [{INFO}] Parsed version: {version}')
        print(f'  [{INFO}] Files in manifest: {len(files)}')
        for f in files:
            print(f'           {f["name"]:25s}  {f["size"]:6d} bytes  sha256: {f["sha256"][:16]}...')

        print(f'  [{PASS}] Manifest fetch and parse succeeded')
        return manifest

    except Exception as e:
        print(f'  [{FAIL}] {e}')
        return None


def test_file_download(manifest):
    print('\n── Test 2: Download a firmware file (ota_handler.py) ───────────────')
    if not manifest:
        print(f'  [SKIP] No manifest available')
        return

    version    = manifest.get('version', '')
    file_index = {f['name']: f for f in manifest.get('files', [])}
    fname      = 'ota_handler.py'

    if fname not in file_index:
        print(f'  [{FAIL}] {fname} not in manifest')
        return

    expected_sha = file_index[fname]['sha256']
    expected_size = file_index[fname]['size']
    path = '%s/%s/%s' % (OTA_PREFIX, version, fname)
    print(f'  GET https://{OTA_HOST}{path}')

    try:
        import hashlib
        s = open_socket(OTA_HOST, 443, path)
        code, raw_headers = skip_headers(s)
        print(f'  [{INFO}] HTTP status: {code}')

        if code != 200:
            print(f'  [{FAIL}] Expected 200, got {code}')
            s.close()
            return

        h    = hashlib.sha256()
        body = b''
        while True:
            chunk = s.read(CHUNK_SIZE)
            if not chunk:
                break
            body += chunk
            h.update(chunk)
        s.close()

        got_sha  = h.hexdigest()
        got_size = len(body)
        print(f'  [{INFO}] Downloaded: {got_size} bytes (expected {expected_size})')
        print(f'  [{INFO}] SHA-256 got:      {got_sha[:32]}...')
        print(f'  [{INFO}] SHA-256 expected: {expected_sha[:32]}...')

        if got_size != expected_size:
            print(f'  [{FAIL}] Size mismatch')
        elif got_sha != expected_sha:
            print(f'  [{FAIL}] SHA-256 mismatch — file corrupted or manifest out of date')
        else:
            print(f'  [{PASS}] File download and SHA-256 verification succeeded')

    except Exception as e:
        print(f'  [{FAIL}] {e}')


def test_nine_connections(manifest):
    print('\n── Test 3: Open 9 sequential SSL connections (simulates full OTA) ──')
    if not manifest:
        print(f'  [SKIP] No manifest available')
        return

    version = manifest.get('version', '')
    files   = manifest.get('files', [])
    passed  = 0

    for f in files:
        fname = f['name']
        path  = '%s/%s/%s' % (OTA_PREFIX, version, fname)
        try:
            s    = open_socket(OTA_HOST, 443, path)
            code, _ = skip_headers(s)
            body = read_body(s)
            s.close()
            if code == 200 and len(body) == f['size']:
                print(f'  [{PASS}] {fname} ({len(body)} bytes)')
                passed += 1
            else:
                print(f'  [{FAIL}] {fname} — HTTP {code}, got {len(body)} bytes, expected {f["size"]}')
        except Exception as e:
            print(f'  [{FAIL}] {fname} — {e}')

    print(f'\n  Result: {passed}/{len(files)} files downloaded successfully')
    if passed == len(files):
        print(f'  [{PASS}] All 9 sequential SSL connections succeeded')
    else:
        print(f'  [{FAIL}] Some connections failed')


if __name__ == '__main__':
    print('MyAeroGlass OTA simulation test')
    print(f'Host: {OTA_HOST}')
    print(f'Prefix: {OTA_PREFIX}')

    manifest = test_manifest()
    test_file_download(manifest)
    test_nine_connections(manifest)

    print('\n────────────────────────────────────────────────────────────────────')
    print('Done. If all tests passed, the OTA endpoint is reachable and correct.')
    print('The ESP32 uses ssl.wrap_socket() instead of ssl.create_default_context()')
    print('but the network behavior (headers, body, redirects) will be identical.')
