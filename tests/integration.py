#!/usr/bin/env python3
"""Real HTTP/PostgreSQL regressions using ONLY a disposable, local database and fake geocoder.
Requires an unprivileged Unix user, PostgreSQL tools, Python 3 and a built API. No Python packages.
"""
import base64
import concurrent.futures
import hashlib
import hmac
import http.server
import json
import os
from pathlib import Path
import re
import secrets
import struct
import zlib
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DLL = Path(os.environ.get('JALISCO_TEST_API_DLL', str(ROOT / 'bin/Debug/net10.0/JaliscoProblemsAPI.dll'))).resolve()


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def request(base, method, path, body=None, token=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers=headers, method=method)
    try:
        response = urllib.request.urlopen(req, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        text = response.read().decode()
        return response.status, json.loads(text) if text else {}, response.headers

def png(width=2, height=2):
    def chunk(name, data):
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress((b'\x00' + b'\x80\x40\x20' * width) * height)) + chunk(b'IEND', b'')


def multipart(base, path, token, files, fields=None, method="POST", file_field="photos"):
    boundary = 'test-' + secrets.token_hex(12)
    body = bytearray()
    for name, value in (fields or {}).items():
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    for data in files:
        # Deliberately untrusted filename and MIME: the server validates decoded content.
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="../../unsafe.png"\r\nContent-Type: image/png\r\n\r\n'.encode())
        body.extend(data); body.extend(b'\r\n')
    body.extend(f'--{boundary}--\r\n'.encode())
    headers = {'Content-Type': 'multipart/form-data; boundary=' + boundary}
    if token: headers['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(base + path, data=bytes(body), headers=headers, method=method)
    try: response = urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as error: response = error
    with response:
        return response.status, json.loads(response.read()), response.headers


class Geocoder(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        with self.server.lock:
            self.server.route_calls.append((path, data, self.headers.get('Authorization') == 'synthetic-ors-key'))
        a, b = data['coordinates']
        if path.endswith('/foot-walking/geojson'):
            status, payload = 503, {}
        elif b[0] == -103.33:
            status, payload = 404, {'error': {'code': 2009}}
        elif b[0] == -103.32:
            status, payload = 200, {'features': []}
        else:
            def route(points):
                return {'geometry': {'type': 'LineString', 'coordinates': points},
                        'properties': {'summary': {'distance': 2500, 'duration': 600}}}
            status, payload = 200, {'features': [route([a, b])]}
            if 'alternative_routes' in data:
                payload['features'].append(route([a, [a[0], 20.668], [b[0], 20.668], b]))
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        with self.server.lock:
            self.server.calls.append((time.monotonic(), query))
        lat = query.get('lat', [''])[0]
        status, payload = 200, {'display_name': 'Guadalajara, Jalisco'}
        if lat == '21.123':
            status, payload = 429, {}
        elif lat == '21.124':
            payload = {}
        elif lat == '21.125':
            payload = {'display_name': '😀' * 300}
        elif lat == '21.126':
            time.sleep(6)
        elif lat == '21.127':
            status, payload = 404, {'error': 'Unable to geocode'}
        elif lat == '21.128':
            payload = {'display_name': 'Zona rural, Jalisco', 'address': {'town': 'Pueblo'}}
        elif lat == '21.13':
            payload = {'display_name': 'Calle Morelos 10, Centro, Guadalajara', 'address': {
                'road': 'Calle Morelos', 'house_number': '10', 'suburb': 'Centro', 'city': 'Guadalajara'}}
        if urllib.parse.urlsplit(self.path).path == '/search':
            search = query.get('q', [''])[0].casefold()
            payload = [
                {'name': 'Escuela Morelos', 'display_name': 'Escuela Morelos, Calle Morelos 10, Centro, Guadalajara',
                 'lat': '20.67', 'lon': '-103.35', 'address': {'road': 'Calle Morelos', 'house_number': '10', 'suburb': 'Centro', 'city': 'Guadalajara'}},
                {'display_name': 'Duplicado', 'lat': '20.67', 'lon': '-103.35'},
                {'display_name': 'Colima, Colima', 'lat': '19.24', 'lon': '-103.72'},
                {'display_name': 'Plaza, Tlaquepaque', 'lat': 20.64, 'lon': -103.29, 'address': {'town': 'Tlaquepaque'}}
            ]
            if search == 'sin coincidencias':
                payload = []
            elif search == 'fuera de cobertura':
                payload = [{'display_name': 'Colima, Colima', 'lat': '19.24', 'lon': '-103.72'}]
            elif search == 'proveedor caido':
                status, payload = 503, {}
            elif search == 'proveedor limitado':
                status, payload = 429, {}
            elif search == 'respuesta invalida':
                payload = {}
            elif search == 'busqueda lenta':
                time.sleep(6)
            elif search == 'recuperacion':
                with self.server.lock:
                    attempts = sum(call[1].get('q', [''])[0].casefold() == search for call in self.server.calls)
                if attempts == 1:
                    status, payload = 503, {}
        data = json.dumps(payload, ensure_ascii=False).encode()
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


class ApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not DLL.exists():
            raise RuntimeError('Build the API before running integration.py.')
        if hasattr(os, 'geteuid') and os.geteuid() == 0:
            raise RuntimeError('Run as an unprivileged user; initdb refuses root.')
        pg_config = shutil.which('pg_config')
        if not pg_config:
            raise RuntimeError('Install PostgreSQL server/client tools to run these integration tests.')
        cls.pg_bin = Path(subprocess.check_output([pg_config, '--bindir'], text=True).strip())
        cls.temp = tempfile.TemporaryDirectory(prefix='jalisco-api-tests-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.runtime = Path(cls.temp.name)
        cls.data = cls.runtime / 'data'
        cls.db_port = free_port()
        subprocess.run([str(cls.pg_bin / 'initdb'), '-D', str(cls.data), '-A', 'trust', '-U', 'postgres', '--no-locale', '--encoding=UTF8'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([str(cls.pg_bin / 'pg_ctl'), '-D', str(cls.data), '-l', str(cls.runtime / 'postgres.log'), '-o', f"-F -p {cls.db_port} -k {cls.runtime} -c listen_addresses=''", '-w', 'start'], check=True, stdout=subprocess.DEVNULL)
        cls.addClassCleanup(lambda: subprocess.run([str(cls.pg_bin / 'pg_ctl'), '-D', str(cls.data), '-m', 'fast', '-w', 'stop'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        schema_path = ROOT / 'schema.sql'
        if not schema_path.exists():
            schema_path = ROOT / 'jalisco-problemas_schema.sql'
        schema = schema_path.read_text()
        schema = re.sub(r'ALTER DEFAULT PRIVILEGES.*?;', '', schema, flags=re.S)
        schema = '\n'.join(line for line in schema.splitlines() if not line.startswith(('\\restrict', '\\unrestrict')))
        base_schema = schema.split('-- Additive application schema extensions')[0]
        cls.sql(base_schema + "\nCOMMIT;")
        # A real pre-feature row exercises the non-destructive backfill, not only new installs.
        cls.sql("INSERT INTO users(username,email,passwordhash) VALUES('legacy_seed','legacy@example.invalid','not-used')")
        cls.sql("INSERT INTO reports(longitude,latitude,ubication,type,user_id) VALUES(-103,20,'Legacy pre-feature','otros',1)")
        cls.sql(schema)
        cls.sql(schema)  # Verify the supported upgrade script is safe to repeat.
        if cls.sql('SELECT title IS NULL FROM reports WHERE id=1') != 't':
            raise RuntimeError('Title migration must preserve the legacy NULL title.')
        cls.geocoder = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Geocoder)
        cls.geocoder.calls, cls.geocoder.lock = [], threading.Lock()
        cls.geocoder.route_calls = []
        cls.addClassCleanup(cls.geocoder.server_close)
        threading.Thread(target=cls.geocoder.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.geocoder.shutdown)
        cls.key = secrets.token_urlsafe(48)
        cls.base = cls.start_api()
        cls.password = secrets.token_urlsafe(15)
        status, _, _ = request(cls.base, 'POST', '/auth/register', {'username': 'smoke_user', 'email': 'smoke@example.invalid', 'password': cls.password})
        if status != 200:
            raise RuntimeError('Fixture registration failed.')
        status, body, _ = request(cls.base, 'POST', '/auth/login', {'email': 'smoke@example.invalid', 'password': cls.password})
        if status != 200:
            raise RuntimeError('Fixture login failed.')
        cls.token, cls.user_id = body['token'], body['user']['id']
        request(cls.base, 'POST', '/reports/create', {'title': 'Reporte de prueba', 'type': 'otro', 'latitude': 20.6597, 'longitude': -103.3496}, cls.token)
        cls.report_id = request(cls.base, 'GET', '/reports')[1]['reports'][0]['id']

    @classmethod
    def sql(cls, sql, database='postgres'):
        return subprocess.run([str(cls.pg_bin / 'psql'), '-h', str(cls.runtime), '-p', str(cls.db_port), '-U', 'postgres', '-d', database, '-v', 'ON_ERROR_STOP=1', '-tAc', sql], check=True, capture_output=True, text=True).stdout.strip()

    @classmethod
    def start_api(cls, extra=None):
        port = free_port()
        env = dict(os.environ)
        env.pop('ASPNETCORE_HTTPS_PORT', None)
        env.update({
            'ASPNETCORE_ENVIRONMENT': 'Development', 'ASPNETCORE_URLS': f'http://127.0.0.1:{port}',
            # Always overrides any real user-secrets/DB environment settings.
            'ConnectionStrings__DefaultConnection': f'Host={cls.runtime};Port={cls.db_port};Username=postgres;Database=postgres;Maximum Pool Size=2;Timeout=2;Command Timeout=5',
            'JWT_KEY': cls.key, 'Jwt__Key': cls.key, 'Jwt__Issuer': 'test-issuer', 'Jwt__Audience': 'test-mobile',
            'Geocoding__BaseUrl': f'http://127.0.0.1:{cls.geocoder.server_port}/',
            'Logging__LogLevel__Default': 'Warning', 'RateLimiting__AuthPermitLimit': '1000', 'RateLimiting__WritePermitLimit': '1000',
            'RateLimiting__GeocodingPermitLimit': '1000',
            'PhotoStorage__RootPath': str(cls.runtime / 'photos'),
            'Cors__AllowedOrigins__0': 'https://mobile.example.invalid',
        })
        env.update(extra or {})
        log = open(cls.runtime / f'api-{port}.log', 'w')
        cls.addClassCleanup(log.close)
        process = subprocess.Popen(['dotnet', str(DLL)], cwd=ROOT, env=env, stdout=log, stderr=log)
        def stop():
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        cls.addClassCleanup(stop)
        base = f'http://127.0.0.1:{port}'
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError('Isolated API failed to start. Inspect its local test log; secrets are not printed.')
            try:
                if request(base, 'GET', '/not-an-endpoint')[0] == 404:
                    return base
            except (OSError, urllib.error.URLError):
                time.sleep(.1)
        raise RuntimeError('Isolated API startup timed out.')

    def problem(self, response, status):
        actual, body, headers = response
        self.assertEqual(status, actual)
        self.assertEqual(status, body['status'])
        self.assertIsInstance(body['message'], str)
        self.assertNotIn('exception', body)
        return body, headers

    def jwt(self, overrides=None, key=None, algorithm='HS256'):
        now = int(time.time())
        payload = {'iss': 'test-issuer', 'aud': 'test-mobile', 'exp': now + 3600, 'user_id': str(self.user_id)}
        payload.update(overrides or {})
        encode = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b'=')
        signing = encode({'alg': algorithm, 'typ': 'JWT'}) + b'.' + encode(payload)
        signature = hmac.new((key or self.key).encode(), signing, hashlib.sha256).digest()
        return (signing + b'.' + base64.urlsafe_b64encode(signature).rstrip(b'=')).decode()

    def test_account_settings_revocation_and_photo_cleanup(self):
        email, username = 'account-settings@example.invalid', 'settings_user'
        password, replacement = 'current-pass!', 'replacement-pass!'
        self.assertEqual(200, request(self.base, 'POST', '/auth/register',
            {'email': email, 'username': username, 'password': password})[0])

        def login(value):
            return request(self.base, 'POST', '/auth/login', {'email': email, 'password': value})

        _, account, _ = login(password)
        token, user_id = account['token'], account['user']['id']
        self.problem(request(self.base, 'PATCH', '/users/me', {'username': username}), 401)
        self.problem(request(self.base, 'PATCH', '/users/me', {'username': 'smoke_user'}, token), 409)
        status, renamed, _ = request(self.base, 'PATCH', '/users/me', {'username': 'renamed_user'}, token)
        self.assertEqual(200, status)
        self.assertEqual('renamed_user', renamed['user']['username'])
        status, created, _ = multipart(self.base, '/reports/create-with-photos', token, [png()],
            {'title': 'Reporte propio para eliminar', 'type': 'baches', 'latitude': 20.6597, 'longitude': -103.3496})
        self.assertEqual(200, status)
        report = created['report']
        report_id = report['id']
        key = self.sql(f'SELECT storage_key FROM report_images WHERE report_id={report_id}')
        photo = self.runtime / 'photos' / key
        self.assertTrue(photo.is_file())
        self.sql(f"INSERT INTO comments (user_id,report_id,user_comment) VALUES ({user_id},{self.report_id},'Comentario propio'), ({self.user_id},{report_id},'Comentario de otra cuenta')")
        self.sql(f'INSERT INTO likes (user_id,report_id) VALUES ({user_id},{self.report_id}), ({self.user_id},{report_id})')
        self.sql(f'INSERT INTO saved_reports (user_id,report_id) VALUES ({user_id},{self.report_id}), ({self.user_id},{report_id})')

        self.problem(request(self.base, 'PUT', '/users/me/password',
            {'current_password': 'wrong-password', 'new_password': replacement}, token), 400)
        self.assertEqual(204, request(self.base, 'PUT', '/users/me/password',
            {'current_password': password, 'new_password': replacement}, token)[0])
        self.problem(request(self.base, 'GET', '/users/me', token=token), 401)
        self.problem(login(password), 401)
        fresh = login(replacement)[1]['token']
        self.problem(request(self.base, 'DELETE', '/users/me', {'current_password': password}, fresh), 400)
        self.assertEqual(204, request(self.base, 'DELETE', '/users/me', {'current_password': replacement}, fresh)[0])
        self.problem(request(self.base, 'GET', '/users/me', token=fresh), 401)
        self.problem(login(replacement), 401)
        self.problem(request(self.base, 'GET', f'/reports/{report_id}'), 404)
        self.problem(request(self.base, 'GET', report['photos'][0]['url']), 404)
        self.assertEqual(200, request(self.base, 'GET', f'/reports/{self.report_id}')[0])
        self.assertEqual('0', self.sql(f'SELECT count(*) FROM comments WHERE user_id={user_id} OR report_id={report_id}'))
        self.assertEqual('0', self.sql(f'SELECT count(*) FROM likes WHERE user_id={user_id} OR report_id={report_id}'))
        self.assertEqual('0', self.sql(f'SELECT count(*) FROM saved_reports WHERE user_id={user_id} OR report_id={report_id}'))
        deadline = time.monotonic() + 10
        while photo.exists() and time.monotonic() < deadline:
            time.sleep(.1)
        self.assertFalse(photo.exists())

    def test_public_statistics_municipality_resolution_and_privacy(self):
        route = '/reports/statistics'
        self.problem(request(self.base, 'GET', f'{route}?months=4'), 400)
        self.problem(request(self.base, 'GET', f'{route}?municipality=14999'), 400)

        def report(title, latitude, longitude, category, hidden=False, age=3):
            return int(self.sql(f"""INSERT INTO reports
                (title,latitude,longitude,ubication,type,user_id,created_at,moderation_hidden)
                VALUES ('{title}',{latitude},{longitude},'Prueba','{category}',{self.user_id},
                    CURRENT_TIMESTAMP - interval '{age} days',{str(hidden).lower()}) RETURNING id""").splitlines()[0])

        closed = report('Cierre de prueba', 20.721, -103.392, 'agua')
        reopened = report('Reapertura de prueba', 20.721, -103.392, 'accidente')
        hidden = report('Oculto de prueba', 20.721, -103.392, 'agua', hidden=True)
        report('Fuera del municipio', 20.677, -103.344, 'basura')
        late = report('Creado fuera de periodo', 20.721, -103.392, 'agua', age=150)
        for report_id in (closed, reopened, hidden, late):
            self.sql(f"UPDATE reports SET status='resolved',status_version=1,status_updated_at=NOW()-interval '1 day' WHERE id={report_id}")
        self.sql(f"UPDATE reports SET status='reported',status_version=2,status_updated_at=NOW() WHERE id={reopened}")

        status, body, _ = request(self.base, 'GET', f'{route}?municipality=14120&months=3')
        self.assertEqual(200, status)
        self.assertEqual(125, len(body['municipalities']))
        self.assertIn({'id': '14120', 'name': 'Zapopan'}, body['municipalities'])
        stats = body['statistics']
        self.assertEqual({'months', 'categories', 'resolution'}, stats.keys())
        self.assertEqual(3, len(stats['months']))
        self.assertTrue(all(set(month) == {'month', 'published', 'resolved'} for month in stats['months']))
        self.assertEqual(2, sum(month['published'] for month in stats['months']))
        self.assertEqual(2, sum(month['resolved'] for month in stats['months']))
        counts = {row['category']: row['count'] for row in stats['categories']}
        self.assertEqual(1, counts['agua'])
        self.assertEqual(1, counts['baches'])
        self.assertEqual(0, counts['basura'])
        self.assertEqual({'count': 2, 'average_days': 75.5, 'median_days': 75.5}, stats['resolution'])

    def test_report_description_owner_validation_and_concurrency(self):
        self.sql(f"UPDATE reports SET description=NULL WHERE id={self.report_id}")
        endpoint = f'/reports/{self.report_id}/description'
        update = {'description': '  Detalle actualizado  ', 'expected_description': ''}
        self.problem(request(self.base, 'PATCH', endpoint, update), 401)
        self.problem(request(self.base, 'PATCH', endpoint, update, self.other_user()), 403)
        self.problem(request(self.base, 'PATCH', endpoint, {'description': 'x' * 256, 'expected_description': ''}, self.token), 400)
        self.problem(request(self.base, 'PATCH', endpoint, {'description': ''}, self.token), 400)
        status, body, _ = request(self.base, 'PATCH', endpoint, update, self.token)
        self.assertEqual(200, status)
        self.assertEqual('Detalle actualizado', body['report']['description'])
        self.assertEqual(200, request(self.base, 'PATCH', endpoint, update, self.token)[0])
        self.problem(request(self.base, 'PATCH', endpoint, {'description': 'Borrador anterior', 'expected_description': ''}, self.token), 409)
        status, _, _ = request(self.base, 'PATCH', endpoint, {'description': '', 'expected_description': 'Detalle actualizado'}, self.token)
        self.assertEqual(200, status)
        self.assertEqual('', request(self.base, 'GET', f'/reports/{self.report_id}')[1]['report']['description'])

    def test_01_public_contracts_and_openapi(self):
        status, body, _ = request(self.base, 'GET', '/reports')
        self.assertEqual(200, status)
        self.assertIn('message', body)
        self.assertTrue({'id', 'latitude', 'longitude', 'ubication', 'description', 'type', 'created_at', 'user_id', 'username'} <= body['reports'][0].keys())
        for path in ['/swagger/v1/swagger.json', '/openapi/v1.json']:
            status, body, _ = request(self.base, 'GET', path)
            self.assertEqual(200, status)
            self.assertIn('/reports/create', body['paths'])
            if path.startswith('/swagger'):
                self.assertIn('Bearer', body['components']['securitySchemes'])
                self.assertTrue(body['paths']['/reports/create']['post']['security'])
                self.assertFalse(body['paths']['/auth/login']['post'].get('security'))
        self.problem(request(self.base, 'GET', '/not-an-endpoint'), 404)

    def test_02_authorization_and_identity_spoofing(self):
        data = {'title': 'Reporte de prueba', 'type': 'otro', 'latitude': 20.6597, 'longitude': -103.3496, 'user_id': 99999}
        self.problem(request(self.base, 'POST', '/reports/create', data), 401)
        for token in ['malformed', self.jwt({'exp': int(time.time()) - 600}), self.jwt({'iss': 'wrong'}), self.jwt({'aud': 'wrong'}), self.jwt({'user_id': '-1'}), self.jwt({'user_id': 'not-a-number'}), self.jwt(key='different-test-key-at-least-32-bytes')]:
            self.problem(request(self.base, 'POST', '/reports/create', data, token), 401)
        self.problem(request(self.base, 'POST', '/reports/create', data, self.jwt({'user_id': '99999'})), 401)
        self.assertEqual(200, request(self.base, 'POST', '/reports/create', data, self.token)[0])
        item = request(self.base, 'GET', '/reports')[1]['reports'][0]
        self.assertEqual(self.user_id, item['user_id'])

    def test_03_validation_is_readable_by_expo(self):
        invalid = {'title': 'Reporte de prueba', 'type': 'otro', 'latitude': 0, 'longitude': -103}
        body, _ = self.problem(request(self.base, 'POST', '/reports/create', invalid, self.token), 400)
        self.assertIn('errors', body)
        self.problem(request(self.base, 'POST', '/auth/register', {'username': 'x' * 21, 'email': 'other@example.invalid', 'password': self.password}), 400)
        self.problem(request(self.base, 'POST', '/auth/register', {'username': 'other_user', 'email': 'other@example.invalid', 'password': 'é' * 37}), 400)
        self.problem(request(self.base, 'POST', f'/reports/{self.report_id}/comments', {'user_comment': ' '}, self.token), 400)
        self.problem(request(self.base, 'POST', f'/reports/{self.report_id}/comments', {'user_comment': 'x' * 101}, self.token), 400)
        for path in ['/reports/0', '/reports?limit=0', '/reports?beforeId=-1', '/reports/search', '/reports/search?query=%20%20', '/reports?limit=201']:
            self.problem(request(self.base, 'GET', path), 400)

    def test_04_missing_reports_are_not_empty_successes(self):
        self.problem(request(self.base, 'GET', '/reports/99999'), 404)
        self.problem(request(self.base, 'GET', '/reports/99999/comments'), 404)
        self.problem(request(self.base, 'POST', '/reports/99999/comments', {'user_comment': 'test'}, self.token), 404)

    def test_05_comments_and_nullable_legacy_fields(self):
        self.assertEqual(200, request(self.base, 'POST', f'/reports/{self.report_id}/comments', {'user_comment': 'Useful detail', 'user_id': 99999}, self.token)[0])
        status, body, _ = request(self.base, 'GET', f'/reports/{self.report_id}/comments')
        self.assertEqual(200, status)
        self.assertEqual(self.user_id, body['comments'][-1]['user_id'])
        self.assertEqual('Useful detail', body['comments'][-1]['user_comment'])
        legacy = self.sql(f"INSERT INTO reports(title,longitude,latitude,ubication,description,type,created_at,user_id) VALUES('Reporte de prueba',-103,20,'Legacy',NULL,'otros',NULL,{self.user_id}) RETURNING id")
        legacy = int(legacy.splitlines()[0])
        status, body, _ = request(self.base, 'GET', f'/reports/{legacy}')
        self.assertEqual(200, status)
        self.assertEqual('', body['report']['description'])
        self.assertIsNone(body['report']['created_at'])

    def test_06_duplicate_registration_race_and_login(self):
        registration = {'username': 'racing_user', 'email': 'race@example.invalid', 'password': self.password}
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: request(self.base, 'POST', '/auth/register', registration), range(2)))
        self.assertEqual([200, 409], sorted(r[0] for r in responses))
        missing = self.problem(request(self.base, 'POST', '/auth/login', {'email': 'missing@example.invalid', 'password': self.password}), 401)[0]
        wrong = self.problem(request(self.base, 'POST', '/auth/login', {'email': 'smoke@example.invalid', 'password': 'wrong-password'}), 401)[0]
        self.assertEqual(missing['message'], wrong['message'])
        status, body, _ = request(self.base, 'POST', '/auth/login', {'email': 'smoke@example.invalid', 'password': self.password})
        self.assertEqual(200, status)
        self.assertEqual({'id', 'username', 'email'}, set(body['user']))

    def test_07_keyset_pagination_search_and_small_pool_concurrency(self):
        all_reports = request(self.base, 'GET', '/reports')[1]['reports']
        first = request(self.base, 'GET', '/reports?limit=1')[1]['reports']
        self.assertEqual(1, len(first))
        next_page = request(self.base, 'GET', f'/reports?limit=1&beforeId={first[0]["id"]}')[1]['reports']
        self.assertLess(next_page[0]['id'], first[0]['id'])
        self.assertGreater(len(all_reports), len(first))
        self.assertEqual(200, request(self.base, 'GET', '/reports/search?query=Guadalajara')[0])
        injection = urllib.parse.quote("' OR 1=1 --")
        self.assertEqual([], request(self.base, 'GET', '/reports/search?query=' + injection)[1]['reports'])
        paths = ['/reports', f'/reports/{self.report_id}', f'/reports/{self.report_id}/comments'] * 8
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            statuses = list(pool.map(lambda path: request(self.base, 'GET', path)[0], paths))
        self.assertTrue(all(status == 200 for status in statuses))

    def test_07_description_and_type_search(self):
        ids = []
        for description in ['SearchNeedleAlpha beside the crossing', 'another SEARCHNEEDLEALPHA detail', None]:
            value = 'NULL' if description is None else "'" + description + "'"
            result = self.sql(f"INSERT INTO reports(title,longitude,latitude,ubication,description,type,user_id) VALUES('Reporte de prueba',-103,20,'SearchLocationOnly',{value},'alumbrado',{self.user_id}) RETURNING id")
            ids.append(int(result.splitlines()[0]))
        try:
            def search(query, suffix=''):
                status, body, _ = request(self.base, 'GET', '/reports/search?query=' + urllib.parse.quote(query) + suffix)
                self.assertEqual(200, status)
                return [report['id'] for report in body['reports']]
            self.assertEqual(ids[1::-1], search('searchneedlealpha'))
            self.assertEqual(ids[1::-1], search('NeedleAl'))
            self.assertEqual(ids[::-1], search('SearchLocationOnly'))
            self.assertTrue(set(ids).issubset(search('ALUMBRADO')))
            first = search('searchneedlealpha', '&limit=1')
            self.assertEqual([ids[1]], first)
            self.assertEqual([ids[0]], search('searchneedlealpha', f'&limit=1&beforeId={first[0]}'))
            self.assertEqual([], search('NoSuchSearchNeedle'))
            self.assertEqual([], search("' OR 1=1 --"))
        finally:
            report_ids = ','.join(map(str, ids))
            self.sql(f'BEGIN; DELETE FROM report_status_history WHERE report_id IN ({report_ids}); DELETE FROM reports WHERE id IN ({report_ids}); COMMIT;')

    def test_08_geocoder_cache_failures_and_unicode(self):
        with self.geocoder.lock:
            before = len(self.geocoder.calls)
        for _ in range(2):
            self.assertEqual(200, request(self.base, 'POST', '/reports/create', {'title': 'Reporte de prueba', 'type': 'otro', 'latitude': 20.6597, 'longitude': -103.3496}, self.token)[0])
        with self.geocoder.lock:
            self.assertEqual(before, len(self.geocoder.calls))
        count = int(self.sql('SELECT count(*) FROM reports'))
        for latitude in [21.123, 21.124, 21.126]:
            self.problem(request(self.base, 'POST', '/reports/create', {'title': 'Reporte de prueba', 'type': 'otro', 'latitude': latitude, 'longitude': -103}, self.token), 503)
        self.assertEqual(count, int(self.sql('SELECT count(*) FROM reports')))
        self.assertEqual(200, request(self.base, 'POST', '/reports/create', {'title': 'Reporte de prueba', 'type': 'otro', 'latitude': 21.125, 'longitude': -103}, self.token)[0])
        location = request(self.base, 'GET', '/reports')[1]['reports'][0]['ubication']
        self.assertEqual(255, len(location))
        self.assertNotIn('\uFFFD', location)
        with self.geocoder.lock:
            times = [entry[0] for entry in self.geocoder.calls]
        self.assertTrue(all(b - a >= .98 for a, b in zip(times, times[1:])))

    def test_09_rate_limits_are_explicit_and_per_authenticated_user(self):
        limited = self.start_api({'RateLimiting__AuthPermitLimit': '2', 'RateLimiting__WritePermitLimit': '2'})
        credentials = {'email': 'missing@example.invalid', 'password': self.password}
        for _ in range(2):
            self.assertEqual(401, request(limited, 'POST', '/auth/login', credentials)[0])
        _, headers = self.problem(request(limited, 'POST', '/auth/login', credentials), 429)
        self.assertIn('Retry-After', headers)
        for _ in range(2):
            self.assertEqual(200, request(limited, 'POST', f'/reports/{self.report_id}/comments', {'user_comment': 'rate limit test'}, self.token)[0])
        self.problem(request(limited, 'POST', f'/reports/{self.report_id}/comments', {'user_comment': 'rate limit test'}, self.token), 429)
        status, body, _ = request(self.base, 'POST', '/auth/login', {'email': 'race@example.invalid', 'password': self.password})
        self.assertEqual(200, status)
        self.assertEqual(200, request(limited, 'POST', f'/reports/{self.report_id}/comments', {'user_comment': 'another user'}, body['token'])[0])

    def test_10_cors_and_sanitized_database_errors(self):
        req = urllib.request.Request(self.base + '/reports', method='OPTIONS', headers={'Origin': 'https://mobile.example.invalid', 'Access-Control-Request-Method': 'GET', 'Access-Control-Request-Headers': 'authorization'})
        with urllib.request.urlopen(req) as response:
            self.assertEqual('https://mobile.example.invalid', response.headers.get('Access-Control-Allow-Origin'))
        dead_port = free_port()
        unavailable = self.start_api({'ConnectionStrings__DefaultConnection': f'Host=127.0.0.1;Port={dead_port};Username=test;Database=test;Timeout=1'})
        body, _ = self.problem(request(unavailable, 'GET', '/reports'), 503)
        self.assertNotIn('Npgsql', json.dumps(body))
        self.assertNotIn('Host=', json.dumps(body))
        bad_database = self.start_api({'ConnectionStrings__DefaultConnection': f'Host={self.runtime};Port={self.db_port};Username=postgres;Database=missing_test_database;Timeout=1'})
        body, _ = self.problem(request(bad_database, 'GET', '/reports'), 500)
        self.assertNotIn('PostgresException', json.dumps(body))
        self.assertNotIn('stack', json.dumps(body).lower())


    def other_user(self):
        cls = type(self)
        if not hasattr(cls, 'other_token'):
            self.assertEqual(200, request(self.base, 'POST', '/auth/register', {'username': 'other_user', 'email': 'other@example.invalid', 'password': self.password})[0])
            status, body, _ = request(self.base, 'POST', '/auth/login', {'email': 'other@example.invalid', 'password': self.password})
            self.assertEqual(200, status)
            cls.other_token, cls.other_id = body['token'], body['user']['id']
        return cls.other_token

    def test_11_likes_are_idempotent_personalized_concurrent_and_persisted(self):
        endpoint = f'/reports/{self.report_id}/like'
        for method in ['PUT', 'DELETE']:
            self.problem(request(self.base, method, endpoint), 401)
            self.problem(request(self.base, method, '/reports/99999/like', token=self.token), 404)
        baseline = request(self.base, 'GET', f'/reports/{self.report_id}', token=self.token)[1]['report']['like_count']
        for _ in range(2):
            status, body, _ = request(self.base, 'PUT', endpoint, {'user_id': 99999}, self.token)
            self.assertEqual(200, status)
            self.assertEqual(baseline + 1, body['interactions']['like_count'])
            self.assertTrue(body['interactions']['liked_by_me'])
        self.assertEqual('1', self.sql(f'SELECT count(*) FROM likes WHERE user_id={self.user_id} AND report_id={self.report_id}'))
        anonymous = request(self.base, 'GET', f'/reports/{self.report_id}')[1]['report']
        self.assertFalse(anonymous['liked_by_me'])
        self.assertEqual(baseline + 1, anonymous['like_count'])
        self.assertTrue(request(self.base, 'GET', f'/reports/{self.report_id}', token=self.token)[1]['report']['liked_by_me'])
        self.assertTrue(next(item for item in request(self.base, 'GET', '/reports', token=self.token)[1]['reports'] if item['id'] == self.report_id)['liked_by_me'])
        self.assertEqual(200, request(self.base, 'PUT', endpoint, token=self.other_user())[0])
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(lambda _: request(self.base, 'PUT', endpoint, token=self.token), range(16)))
        self.assertTrue(all(item[0] == 200 for item in responses))
        current = request(self.base, 'GET', f'/reports/{self.report_id}', token=self.token)[1]['report']
        self.assertEqual(baseline + 2, current['like_count'])
        self.assertEqual('2', self.sql(f'SELECT count(*) FROM likes WHERE report_id={self.report_id}'))
        restarted = self.start_api()
        persisted = request(restarted, 'GET', f'/reports/{self.report_id}', token=self.other_user())[1]['report']
        self.assertTrue(persisted['liked_by_me'])
        self.assertEqual(current['like_count'], persisted['like_count'])
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(lambda _: request(self.base, 'DELETE', endpoint, token=self.token), range(16)))
        self.assertTrue(all(item[0] == 200 for item in responses))
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda method: request(self.base, method, endpoint, token=self.token), ['PUT', 'DELETE'] * 6))
        # Concurrent opposing intents may finish in either order; a subsequent explicit delete is deterministic.
        self.assertEqual(200, request(self.base, 'DELETE', endpoint, token=self.token)[0])
        self.assertFalse(request(self.base, 'GET', f'/reports/{self.report_id}', token=self.token)[1]['report']['liked_by_me'])
        self.assertEqual(200, request(self.base, 'DELETE', endpoint, token=self.other_user())[0])
        self.assertEqual(baseline, request(self.base, 'GET', f'/reports/{self.report_id}')[1]['report']['like_count'])

    def test_12_comment_creation_pagination_ownership_deletion_and_counts(self):
        endpoint = f'/reports/{self.report_id}/comments'
        created = []
        baseline = request(self.base, 'GET', f'/reports/{self.report_id}')[1]['report']['comment_count']
        for _ in range(3):
            status, body, _ = request(self.base, 'POST', endpoint, {'user_comment': '  Created through API  ', 'user_id': 99999}, self.token)
            self.assertEqual(200, status)
            comment = body['comment']
            self.assertEqual(self.user_id, comment['user_id'])
            self.assertEqual(self.report_id, comment['report_id'])
            self.assertEqual('Created through API', comment['user_comment'])
            self.assertEqual('smoke_user', comment['username'])
            self.assertTrue(comment['created_at'])
            self.assertTrue(comment['can_delete'])
            created.append(comment)
        self.assertEqual(baseline + 3, body['interactions']['comment_count'])
        self.assertEqual(baseline + 3, request(self.base, 'GET', f'/reports/{self.report_id}')[1]['report']['comment_count'])
        self.assertTrue(all(not comment['can_delete'] for comment in request(self.base, 'GET', endpoint)[1]['comments']))
        other_view = request(self.base, 'GET', endpoint, token=self.other_user())[1]['comments']
        self.assertTrue(all(not comment['can_delete'] for comment in other_view if comment['user_id'] == self.user_id))
        ids, cursor = [], None
        while True:
            path = endpoint + '?limit=2' + (f'&afterId={cursor}' if cursor else '')
            status, page, _ = request(self.base, 'GET', path, token=self.token)
            self.assertEqual(200, status)
            self.assertLessEqual(len(page['comments']), 2)
            for comment in page['comments']:
                self.assertEqual(comment['user_id'] == self.user_id, comment['can_delete'])
            ids.extend(comment['id'] for comment in page['comments'])
            if not page['has_more']:
                self.assertIsNone(page['next_after_id'])
                break
            cursor = page['next_after_id']
            self.assertEqual(page['comments'][-1]['id'], cursor)
        self.assertEqual(sorted(set(ids)), ids)
        self.assertEqual(baseline + 3, len(ids))
        for comment in created:
            deletion = endpoint + f'/{comment["id"]}'
            self.problem(request(self.base, 'DELETE', deletion), 401)
            self.problem(request(self.base, 'DELETE', deletion, token=self.other_user()), 403)
            self.assertEqual('1', self.sql(f'SELECT count(*) FROM comments WHERE id={comment["id"]}'))
            status, body, _ = request(self.base, 'DELETE', deletion, token=self.token)
            self.assertEqual(200, status)
            self.assertEqual(comment['id'], body['comment_id'])
            self.problem(request(self.base, 'DELETE', deletion, token=self.token), 404)
        self.assertEqual(baseline, request(self.base, 'GET', f'/reports/{self.report_id}')[1]['report']['comment_count'])
        self.problem(request(self.base, 'DELETE', '/reports/99999/comments/99999', token=self.token), 404)
        self.problem(request(self.base, 'DELETE', endpoint + '/99999', token=self.token), 404)

    def test_13_actual_mobile_api_services_use_the_real_backend_and_database(self):
        frontend = Path(os.environ.get('JALISCO_TEST_FRONTEND_DIR', str(ROOT.parent / 'jalisco-problems')))
        script = frontend / 'tests/api-integration.cjs'
        if not script.is_file() or not shutil.which('node'):
            self.skipTest('Mobile project/Node unavailable. Run this check with both repositories present.')
        env = dict(os.environ)
        env['EXPO_PUBLIC_API_URL'] = self.base
        env['JALISCO_TEST_REPORT_ID'] = str(self.report_id)
        result = subprocess.run(['node', str(script)], cwd=frontend, env=env, capture_output=True, text=True, timeout=45)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        print(result.stdout.strip())


    def test_14_status_permissions_history_concurrency_and_backfill(self):
        legacy = request(self.base, 'GET', '/reports/1')[1]['report']
        self.assertEqual('reported', legacy['status'])
        self.assertEqual([], legacy['photos'])
        history = request(self.base, 'GET', '/reports/1/status/history')[1]['history']
        self.assertEqual(1, len(history)); self.assertEqual('backfill', history[0]['source']); self.assertIsNone(history[0]['actor_id'])
        endpoint = f'/reports/{self.report_id}/status'
        original = request(self.base, 'GET', endpoint)[1]
        self.assertEqual('reported', original['status'])
        self.assertFalse(original['can_manage'])
        change = {'status': 'still_present', 'expected_version': original['status_version'], 'actor_id': 99999}
        self.problem(request(self.base, 'PUT', endpoint, change), 401)
        self.problem(request(self.base, 'PUT', endpoint, change, self.other_user()), 403)
        for invalid in [{'status': 'in_progress', 'expected_version': 0}, {'status': 'resolved'}, {'status': 'resolved', 'expected_version': -1}]:
            self.problem(request(self.base, 'PUT', endpoint, invalid, self.token), 400)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: request(self.base, 'PUT', endpoint, change, self.token), range(2)))
        self.assertEqual([200, 409], sorted(result[0] for result in results))
        current = request(self.base, 'GET', endpoint, token=self.token)[1]
        self.assertEqual('still_present', current['status']); self.assertTrue(current['can_manage'])
        self.assertEqual(1, current['status_version'])
        history = request(self.base, 'GET', endpoint + '/history?limit=1')[1]
        self.assertTrue(history['has_more']); self.assertEqual(self.user_id, history['history'][0]['actor_id'])
        self.assertEqual('reported', history['history'][0]['previous_status'])
        next_page = request(self.base, 'GET', endpoint + '/history?beforeVersion=' + str(history['next_before_version']))[1]
        self.assertEqual(0, next_page['history'][0]['version'])
        self.assertEqual(200, request(self.base, 'PUT', endpoint, {'status': 'resolved', 'expected_version': 1}, self.token)[0])
        self.problem(request(self.base, 'PUT', endpoint, {'status': 'reported', 'expected_version': 2}, self.token), 400)
        self.assertEqual(200, request(self.base, 'PUT', endpoint, {'status': 'resolved', 'expected_version': 2}, self.token)[0])
        self.assertEqual('3', self.sql(f'SELECT count(*) FROM report_status_history WHERE report_id={self.report_id}'))
        self.assertEqual(200, request(self.base, 'PUT', endpoint, {'status': 'still_present', 'expected_version': 2}, self.token)[0])
        restarted = self.start_api()
        self.assertEqual(3, request(restarted, 'GET', endpoint)[1]['status_version'])
        self.assertEqual('4', self.sql(f'SELECT count(*) FROM report_status_history WHERE report_id={self.report_id}'))
        self.problem(request(self.base, 'PUT', '/reports/99999/status', {'status': 'resolved', 'expected_version': 0}, self.token), 404)

    def test_15_photos_atomic_create_limits_validation_and_persistence(self):
        fields = {'title': 'Reporte de prueba', 'type': 'otro', 'description': 'With real photos', 'latitude': 20.6597, 'longitude': -103.3496}
        self.problem(multipart(self.base, '/reports/create-with-photos', None, [png()], fields), 401)
        before = int(self.sql('SELECT count(*) FROM reports'))
        self.problem(multipart(self.base, '/reports/create-with-photos', self.token, [png(), b'not an image'], fields), 400)
        self.assertEqual(before, int(self.sql('SELECT count(*) FROM reports')))
        status, created, _ = multipart(self.base, '/reports/create-with-photos', self.token, [png()], fields)
        self.assertEqual(200, status)
        report = created['report']; report_id = report['id']; endpoint = f'/reports/{report_id}/photos'
        self.assertEqual(1, len(report['photos'])); self.assertTrue(report['can_manage']); self.assertEqual('reported', report['status'])
        for token, expected in [(None, 401), (self.other_user(), 403)]:
            self.problem(multipart(self.base, endpoint, token, [png()]), expected)
        for invalid in [b'<svg></svg>', b'\xff\xd8\xffinvalid', png()[:24], b'x' * (5*1024*1024+1), png(6001, 1)]:
            self.problem(multipart(self.base, endpoint, self.token, [invalid]), 400)
        self.problem(multipart(self.base, endpoint, self.token, [png()] * 4), 400)
        self.problem(multipart(self.base, '/reports/99999/photos', self.token, [png()]), 404)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: multipart(self.base, endpoint, self.token, [png()]), range(4)))
        self.assertEqual([200, 200, 409, 409], sorted(result[0] for result in results))
        current = request(self.base, 'GET', f'/reports/{report_id}')[1]['report']
        self.assertEqual(3, len(current['photos'])); self.assertEqual([1,2,3], [photo['display_order'] for photo in current['photos']])
        self.assertEqual('3', self.sql(f'SELECT count(*) FROM report_images WHERE report_id={report_id}'))
        self.assertEqual('image/jpeg', self.sql(f'SELECT DISTINCT content_type FROM report_images WHERE report_id={report_id}'))
        first = current['photos'][0]
        with urllib.request.urlopen(self.base + first['url']) as response:
            content = response.read(); self.assertTrue(content.startswith(b'\xff\xd8\xff')); self.assertEqual('image/jpeg', response.headers['Content-Type']); self.assertEqual('nosniff', response.headers['X-Content-Type-Options'])
        restarted = self.start_api()
        self.assertEqual(3, len(request(restarted, 'GET', f'/reports/{report_id}')[1]['report']['photos']))
        with urllib.request.urlopen(restarted + first['url']) as response: self.assertEqual(content, response.read())
        deletion = endpoint + '/' + str(first['id'])
        self.problem(request(self.base, 'DELETE', deletion), 401)
        self.problem(request(self.base, 'DELETE', deletion, token=self.other_user()), 403)
        self.assertEqual(200, request(self.base, 'DELETE', deletion, token=self.token)[0])
        self.problem(request(self.base, 'DELETE', deletion, token=self.token), 404)
        self.problem(request(self.base, 'GET', first['url']), 404)
        self.assertEqual(200, multipart(self.base, endpoint, self.token, [png()])[0])
        current = request(self.base, 'GET', f'/reports/{report_id}')[1]['report']
        # Missing disk data is an explicit 404, never an unrelated path or an unhandled exception.
        missing = current['photos'][-1]
        key = self.sql(f"SELECT storage_key FROM report_images WHERE id={missing['id']}")
        (self.runtime / 'photos' / key).unlink()
        self.problem(request(self.base, 'GET', missing['url']), 404)
        # New functionality must preserve real interactions on a photographed report.
        self.assertEqual(200, request(self.base, 'PUT', f'/reports/{report_id}/like', token=self.token)[0])
        self.assertEqual(200, request(self.base, 'POST', f'/reports/{report_id}/comments', {'user_comment': 'Photo verified'}, self.token)[0])
        final = request(self.base, 'GET', f'/reports/{report_id}', token=self.token)[1]['report']
        self.assertEqual(1, final['like_count']); self.assertEqual(1, final['comment_count'])
        self.assertEqual(200, request(self.base, 'PUT', f'/reports/{report_id}/status', {'status':'resolved','expected_version':0}, self.token)[0])



    def test_16_actual_mobile_photo_status_services(self):
        frontend = Path(os.environ.get('JALISCO_TEST_FRONTEND_DIR', str(ROOT.parent / 'jalisco-problems')))
        script = frontend / 'tests/media-api-integration.cjs'
        if not script.is_file() or not shutil.which('node'):
            self.skipTest('Mobile project/Node unavailable.')
        # Obtain real normalized JPEG bytes from the API, then use them as a native-selected file.
        _, body, _ = multipart(self.base, '/reports/create-with-photos', self.token, [png()], {'title': 'Reporte de prueba', 'type':'otro','latitude':20.6597,'longitude':-103.3496})
        photo = self.runtime / 'mobile-selected.jpg'
        with urllib.request.urlopen(self.base + body['report']['photos'][0]['url']) as response:
            photo.write_bytes(response.read())
        env = dict(os.environ, EXPO_PUBLIC_API_URL=self.base, JALISCO_TEST_PHOTO_PATH=str(photo))
        result = subprocess.run(['node',str(script)],cwd=frontend,env=env,capture_output=True,text=True,timeout=60)
        self.assertEqual(0,result.returncode,result.stdout+result.stderr)
        print(result.stdout.strip())



    def test_17_pasteable_schema_preserves_existing_data_when_repeated(self):
        schema = (ROOT / 'schema.sql').read_text()
        self.assertEqual(schema, (ROOT / 'jalisco-problemas_schema.sql').read_text())
        tables = ['users', 'reports', 'likes', 'comments', 'report_images', 'report_status_history']
        before = {table: self.sql(f'SELECT count(*) FROM public.{table}') for table in tables}
        statuses = self.sql('SELECT id,status,status_version,status_updated_at FROM public.reports ORDER BY id')
        self.sql(schema)
        self.sql(schema)
        self.assertEqual(before, {table: self.sql(f'SELECT count(*) FROM public.{table}') for table in tables})
        self.assertEqual(statuses, self.sql('SELECT id,status,status_version,status_updated_at FROM public.reports ORDER BY id'))


    def test_18_recommendations_validation_ranking_identity_and_pagination(self):
        endpoint = '/reports/recommended'
        for query in ['?latitude=20', '?longitude=-103', '?latitude=91&longitude=0',
                      '?latitude=0&longitude=-181', '?latitude=NaN&longitude=0',
                      '?latitude=no&longitude=0', '?limit=0', '?limit=51', '?offset=-1']:
            self.problem(request(self.base, 'GET', endpoint + query), 400)

        fixtures = [
            ('baches', 20.67, -103.35, 'reported', self.user_id),
            ('alumbrado', 20.67, -103.35, 'reported', 1),
            ('baches', 22.0, -103.35, 'reported', 1),
            ('alumbrado', 20.67, -103.35, 'resolved', 1),
        ]
        ids = []
        for index, (category, lat, lon, status, owner) in enumerate(fixtures):
            location = f'recommendation-fixture-{index}'
            self.sql(f"INSERT INTO reports(title,longitude,latitude,ubication,type,user_id,status,created_at) VALUES('Reporte de prueba',{lon},{lat},'{location}','{category}',{owner},'{status}','2099-01-01')")
            ids.append(int(self.sql(f"SELECT id FROM reports WHERE ubication='{location}'")))

        status, guest, headers = request(self.base, 'GET', endpoint + '?limit=50')
        self.assertEqual(200, status)
        self.assertIn('no-store', headers.get('Cache-Control', ''))
        self.assertTrue(all(not report['can_manage'] and not report['liked_by_me'] for report in guest['reports']))
        self.assertTrue(all(item['reason'] == 'recent' and item['distance_km'] is None for item in guest['recommendations']))
        guest_ids = [r['id'] for r in guest['reports'] if r['id'] in ids]
        self.assertEqual([ids[2], ids[1], ids[0], ids[3]], guest_ids)

        query = '?latitude=20.67&longitude=-103.35&limit=50'
        status, personalized, _ = request(self.base, 'GET', endpoint + query, token=self.token)
        self.assertEqual(200, status)
        ordered = [r['id'] for r in personalized['reports'] if r['id'] in ids]
        self.assertEqual([ids[0], ids[1], ids[2], ids[3]], ordered)
        reasons = {item['report_id']: item for item in personalized['recommendations']}
        self.assertEqual('nearby_and_related', reasons[ids[0]]['reason'])
        self.assertEqual(0, reasons[ids[0]]['distance_km'])
        self.assertEqual('nearby', reasons[ids[1]]['reason'])
        self.assertEqual('related_category', reasons[ids[2]]['reason'])
        self.assertGreater(reasons[ids[2]]['distance_km'], 5)
        self.assertTrue(next(r for r in personalized['reports'] if r['id'] == ids[0])['can_manage'])

        # Confirmations also create category relevance, using the token identity only.
        self.sql(f"INSERT INTO likes(user_id,report_id) VALUES({self.user_id},{ids[1]})")
        confirmed = request(self.base, 'GET', endpoint, token=self.token)[1]
        self.assertEqual('related_category', next(item for item in confirmed['recommendations'] if item['report_id'] == ids[1])['reason'])
        # A submitted identity must not personalize an anonymous read.
        spoofed = request(self.base, 'GET', endpoint + f'?user_id={self.user_id}')[1]
        self.assertTrue(all(item['reason'] == 'recent' for item in spoofed['recommendations']))

        seen, offset = [], 0
        while True:
            page = request(self.base, 'GET', endpoint + f'?limit=2&offset={offset}', token=self.token)[1]
            self.assertLessEqual(len(page['reports']), 2)
            self.assertEqual([r['id'] for r in page['reports']], [r['report_id'] for r in page['recommendations']])
            seen.extend(r['id'] for r in page['reports'])
            if not page['has_more']:
                self.assertIsNone(page['next_offset'])
                break
            self.assertEqual(offset + 2, page['next_offset'])
            offset = page['next_offset']
        self.assertEqual(len(seen), len(set(seen)))
        full = request(self.base, 'GET', endpoint + '?limit=50', token=self.token)[1]
        self.assertEqual([r['id'] for r in full['reports']], seen)
        empty = request(self.base, 'GET', endpoint + '?offset=10000')[1]
        self.assertEqual([], empty['reports'])
        self.assertEqual([], empty['recommendations'])
        self.assertFalse(empty['has_more'])
        self.assertIsNone(empty['next_offset'])


    def test_19_location_preview_auth_validation_cache_failures_and_rate_limits(self):
        endpoint = '/locations/reverse'
        valid = '?latitude=21.130&longitude=-103'
        self.problem(request(self.base, 'GET', endpoint + valid), 401)
        calls = len(self.geocoder.calls)
        for query in ['', '?latitude=20', '?longitude=-103', '?latitude=18.919&longitude=-103',
                      '?latitude=20&longitude=-101.499', '?latitude=NaN&longitude=-103',
                      '?latitude=20&longitude=Infinity', '?latitude=no&longitude=-103']:
            self.problem(request(self.base, 'GET', endpoint + query, token=self.token), 400)
        self.assertEqual(calls, len(self.geocoder.calls))
        count = self.sql('SELECT count(*) FROM reports')
        status, body, headers = request(self.base, 'GET', endpoint + valid, token=self.token)
        self.assertEqual(200, status)
        self.assertIn('no-store', headers.get('Cache-Control', ''))
        location = body['location']
        self.assertEqual(21.130, location['latitude'])
        self.assertEqual(-103, location['longitude'])
        self.assertTrue(location['available'])
        self.assertEqual('Calle Morelos 10', location['address'])
        self.assertEqual('Centro', location['colonia'])
        self.assertEqual('Guadalajara', location['municipality'])
        self.assertEqual(count, self.sql('SELECT count(*) FROM reports'))
        self.assertEqual(body, request(self.base, 'GET', endpoint + valid, token=self.token)[1])
        self.assertEqual(calls + 1, len(self.geocoder.calls))
        created = request(self.base, 'POST', '/reports/create', {'title': 'Reporte de prueba', 'type': 'agua', 'latitude': 21.130, 'longitude': -103}, self.token)
        self.assertEqual(200, created[0])
        report = request(self.base, 'GET', f'/reports/{created[1]["report_id"]}')[1]['report']
        self.assertEqual(location['formatted_address'], report['ubication'])
        self.assertEqual(calls + 1, len(self.geocoder.calls))
        partial = request(self.base, 'GET', endpoint + '?latitude=21.128&longitude=-103', token=self.token)[1]['location']
        self.assertTrue(partial['available'])
        self.assertIsNone(partial['street'])
        self.assertIsNone(partial['colonia'])
        self.assertEqual('Pueblo', partial['municipality'])
        missing = request(self.base, 'GET', endpoint + '?latitude=21.127&longitude=-103', token=self.token)
        self.assertEqual(200, missing[0])
        self.assertFalse(missing[1]['location']['available'])
        self.assertIsNone(missing[1]['location']['formatted_address'])
        for lat in ['21.123', '21.124', '21.126']:
            self.problem(request(self.base, 'GET', endpoint + f'?latitude={lat}&longitude=-103', token=self.token), 503)
        limited = self.start_api({'RateLimiting__GeocodingPermitLimit': '1'})
        self.assertEqual(200, request(limited, 'GET', endpoint + valid, token=self.token)[0])
        rejected = request(limited, 'GET', endpoint + valid, token=self.token)
        self.problem(rejected, 429)
        self.assertIn('Retry-After', rejected[2])
        self.assertEqual(200, request(limited, 'GET', endpoint + valid, token=self.other_user())[0])


    def test_20_required_stored_titles_and_legacy_migration(self):
        self.assertIsNone(request(self.base, 'GET', '/reports/1')[1]['report']['title'])
        # Legacy rows remain editable for unrelated operations.
        self.sql('UPDATE reports SET status=status WHERE id=1')
        values = {'type': 'baches', 'latitude': 20.6597, 'longitude': -103.3496, 'description': 'Full description stays separate.'}
        count = self.sql('SELECT count(*) FROM reports')
        calls = len(self.geocoder.calls)
        for invalid in [None, '', '   ', '\t', 'x' * 81, 'line one\nline two', 'Title\n', '😀' * 41]:
            self.problem(request(self.base, 'POST', '/reports/create', dict(values, title=invalid), self.token), 400)
            # Multipart has no null representation; omitting the title tests missing input instead.
            fields = values if invalid is None else dict(values, title=invalid)
            self.problem(multipart(self.base, '/reports/create-with-photos', self.token, [png()], fields), 400)
        self.problem(request(self.base, 'POST', '/reports/create', values, self.token), 400)
        self.assertEqual(count, self.sql('SELECT count(*) FROM reports'))
        self.assertEqual(calls, len(self.geocoder.calls))
        status, created, _ = request(self.base, 'POST', '/reports/create', dict(values, title='  TitleNeedle escuela  '), self.token)
        self.assertEqual(200, status)
        report_id = created['report_id']
        for path in ['/reports', '/reports/search?query=titleneedle', '/reports/recommended?limit=50', f'/reports/{report_id}']:
            status, body, _ = request(self.base, 'GET', path, token=self.token)
            self.assertEqual(200, status)
            report = body['report'] if 'report' in body else next(item for item in body['reports'] if item['id'] == report_id)
            self.assertEqual('TitleNeedle escuela', report['title'])
            self.assertEqual(values['description'], report['description'])
        fields = dict(values, title='PhotoTitleNeedle' + 'x' * (80 - len('PhotoTitleNeedle')))
        self.assertEqual(80, len(fields['title']))
        status, photo, _ = multipart(self.base, '/reports/create-with-photos', self.token, [png()], fields)
        self.assertEqual(200, status)
        self.assertEqual(fields['title'], photo['report']['title'])
        self.assertEqual(1, len(photo['report']['photos']))
        result = request(self.base, 'GET', '/reports/search?query=phototitleneedle&limit=1')[1]['reports']
        self.assertEqual([photo['report_id']], [item['id'] for item in result])
        self.assertEqual([], request(self.base, 'GET', f"/reports/search?query=phototitleneedle&beforeId={photo['report_id']}")[1]['reports'])
        # DB enforcement is independent of API validation, including explicit title clearing.
        for invalid_sql in [
            f"INSERT INTO reports(longitude,latitude,ubication,type,user_id) VALUES(-103,20,'Test','otro',{self.user_id})",
            f"INSERT INTO reports(title,longitude,latitude,ubication,type,user_id) VALUES('   ',-103,20,'Test','otro',{self.user_id})",
            f"UPDATE reports SET title=NULL WHERE id={report_id}",
            f"UPDATE reports SET title=E'one\\ntwo' WHERE id={report_id}",
        ]:
            with self.assertRaises(subprocess.CalledProcessError):
                self.sql(invalid_sql)
        migration = (ROOT / 'database/migrations/002_report_titles.sql').read_text()
        self.sql(migration)
        self.sql(migration)
        self.sql((ROOT / 'schema.sql').read_text())
        self.sql((ROOT / 'jalisco-problemas_schema.sql').read_text())
        restarted = self.start_api()
        persisted = request(restarted, 'GET', f'/reports/{report_id}')[1]['report']
        self.assertEqual('TitleNeedle escuela', persisted['title'])
        self.assertEqual(values['description'], persisted['description'])
        self.assertIsNone(request(restarted, 'GET', '/reports/1')[1]['report']['title'])
        self.assertEqual(fields['title'], request(restarted, 'GET', f"/reports/{photo['report_id']}")[1]['report']['title'])


    def test_21_semaforos_category_creation_and_reads(self):
        status, catalog, _ = request(self.base, 'GET', '/reports/categories')
        self.assertEqual(200, status)
        self.assertEqual(8, len(catalog['categories']))
        self.assertEqual('Semáforos', next(item for item in catalog['categories'] if item['id'] == 'semaforos')['name'])
        values = {'title': 'Semáforo sin luz en el cruce', 'description': 'No enciende desde ayer.', 'type': 'semaforos', 'latitude': 20.6597, 'longitude': -103.3496}
        self.problem(request(self.base, 'POST', '/reports/create', values), 401)
        status, created, _ = request(self.base, 'POST', '/reports/create', values, self.token)
        self.assertEqual(200, status)
        report_id = created['report_id']
        for path in [f'/reports/{report_id}', '/reports', '/reports/search?query=semaforos', '/reports/recommended?limit=50']:
            status, body, _ = request(self.base, 'GET', path)
            self.assertEqual(200, status)
            report = body['report'] if 'report' in body else next(item for item in body['reports'] if item['id'] == report_id)
            self.assertEqual('semaforos', report['type'])
            self.assertEqual(values['title'], report['title'])
        status, photo, _ = multipart(self.base, '/reports/create-with-photos', self.token, [png()], values)
        self.assertEqual(200, status)
        self.assertEqual('semaforos', photo['report']['type'])
        self.assertEqual(1, len(photo['report']['photos']))
        restarted = self.start_api()
        self.assertEqual('semaforos', request(restarted, 'GET', f'/reports/{report_id}')[1]['report']['type'])


    def test_22_location_search_auth_validation_mapping_cache_and_recovery(self):
        endpoint = '/locations/search'
        valid = '?query=' + urllib.parse.quote('  Calle   Morelos  ')
        self.problem(request(self.base, 'GET', endpoint + valid), 401)
        self.problem(request(self.base, 'GET', endpoint + valid, token=self.jwt({'user_id': '999999'})), 401)
        calls = len(self.geocoder.calls)
        count = self.sql('SELECT count(*) FROM reports')
        for query in ['', '?query=', '?query=%20%20%20', '?query=ab', '?query=%20a%20', '?query=' + 'x' * 201]:
            body, _ = self.problem(request(self.base, 'GET', endpoint + query, token=self.token), 400)
            self.assertIn('message', body)
        self.assertEqual(calls, len(self.geocoder.calls))
        status, body, headers = request(self.base, 'GET', endpoint + valid, token=self.token)
        self.assertEqual(200, status)
        self.assertIn('no-store', headers.get('Cache-Control', ''))
        self.assertEqual(2, len(body['locations']))
        first, second = body['locations']
        self.assertEqual('Escuela Morelos', first['name'])
        self.assertEqual(20.67, first['latitude'])
        self.assertEqual(-103.35, first['longitude'])
        self.assertEqual('Calle Morelos 10', first['address'])
        self.assertEqual('Centro', first['colonia'])
        self.assertEqual('Guadalajara', first['municipality'])
        self.assertIsNone(second['street'])
        self.assertIsNone(second['street_number'])
        self.assertIsNone(second['colonia'])
        self.assertEqual('Tlaquepaque', second['municipality'])
        outbound = self.geocoder.calls[-1][1]
        self.assertEqual(['Calle Morelos'], outbound['q'])
        self.assertEqual(['mx'], outbound['countrycodes'])
        self.assertEqual(['1'], outbound['bounded'])
        self.assertEqual(['5'], outbound['limit'])
        self.assertEqual(['-105.69540346,22.75024594,-101.51054175,18.92587188'], outbound['viewbox'])
        self.assertEqual(body, request(self.base, 'GET', endpoint + '?query=calle%20morelos', token=self.token)[1])
        self.assertEqual(calls + 1, len(self.geocoder.calls))
        for query in ['sin coincidencias', 'fuera de cobertura']:
            path = endpoint + '?query=' + urllib.parse.quote(query)
            status, empty, _ = request(self.base, 'GET', path, token=self.token)
            self.assertEqual(200, status)
            self.assertEqual([], empty['locations'])
            calls = len(self.geocoder.calls)
            self.assertEqual(empty, request(self.base, 'GET', path, token=self.token)[1])
            self.assertEqual(calls, len(self.geocoder.calls))
        for query in ['proveedor caido', 'proveedor limitado', 'respuesta invalida', 'busqueda lenta']:
            self.problem(request(self.base, 'GET', endpoint + '?query=' + urllib.parse.quote(query), token=self.token), 503)
        path = endpoint + '?query=recuperacion'
        self.problem(request(self.base, 'GET', path, token=self.token), 503)
        status, recovered, _ = request(self.base, 'GET', path, token=self.token)
        self.assertEqual(200, status)
        self.assertEqual(2, len(recovered['locations']))
        self.assertEqual(count, self.sql('SELECT count(*) FROM reports'))
        # Search and reverse share one authenticated geocoding rate policy.
        limited = self.start_api({'RateLimiting__GeocodingPermitLimit': '1'})
        self.assertEqual(200, request(limited, 'GET', endpoint + valid, token=self.token)[0])
        rejected = request(limited, 'GET', '/locations/reverse?latitude=20.67&longitude=-103.35', token=self.token)
        self.problem(rejected, 429)
        self.assertIn('Retry-After', rejected[2])
        self.assertEqual(200, request(limited, 'GET', endpoint + valid, token=self.other_user())[0])


    def test_23_delete_own_report(self):
        values = {'title': 'Reporte para eliminar', 'type': 'otro', 'latitude': 20.6597, 'longitude': -103.3496}
        status, created, _ = multipart(self.base, '/reports/create-with-photos', self.token, [png()], values)
        self.assertEqual(200, status)
        report_id = created['report_id']
        endpoint = f'/reports/{report_id}'
        other = self.other_user()
        photo_id = created['report']['photos'][0]['id']
        keys = set((self.runtime / 'photos').glob('*.jpg'))
        self.assertEqual(200, request(self.base, 'PUT', endpoint + '/like', token=other)[0])
        self.assertEqual(200, request(self.base, 'POST', endpoint + '/comments', {'user_comment': 'Comentario ajeno'}, other)[0])
        self.problem(request(self.base, 'DELETE', endpoint), 401)
        self.problem(request(self.base, 'DELETE', endpoint, token=self.jwt({'user_id': '999999'})), 401)
        self.problem(request(self.base, 'DELETE', endpoint, token=other), 403)
        self.assertEqual(200, request(self.base, 'GET', endpoint)[0])
        self.assertEqual(keys, set((self.runtime / 'photos').glob('*.jpg')))
        for invalid in ['0', '-1', 'abc', '2147483648']:
            self.problem(request(self.base, 'DELETE', '/reports/' + invalid, token=self.token), 400)
        status, body, headers = request(self.base, 'DELETE', endpoint, token=self.token)
        self.assertEqual(200, status)
        self.assertEqual({'message': 'Reporte eliminado.', 'report_id': report_id}, body)
        self.assertIn('no-store', headers.get('Cache-Control', ''))
        for table in ['reports', 'likes', 'comments', 'report_status_history', 'report_images']:
            column = 'id' if table == 'reports' else 'report_id'
            self.assertEqual('0', self.sql(f'SELECT count(*) FROM {table} WHERE {column}={report_id}'))
        self.assertEqual(1, len(keys - set((self.runtime / 'photos').glob('*.jpg'))))
        for path in [endpoint, endpoint + '/comments', endpoint + '/status/history', endpoint + f'/photos/{photo_id}/content']:
            self.problem(request(self.base, 'GET', path), 404)
        self.problem(request(self.base, 'DELETE', endpoint, token=self.token), 404)
        self.assertFalse(any(item['id'] == report_id for item in request(self.base, 'GET', '/reports')[1]['reports']))
        self.problem(request(self.start_api(), 'GET', endpoint), 404)
        # Text-only reports and concurrent duplicate deletes follow the same ownership contract.
        status, created, _ = request(self.base, 'POST', '/reports/create', values, self.token)
        self.assertEqual(200, status)
        endpoint = f"/reports/{created['report_id']}"
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(lambda _: request(self.base, 'DELETE', endpoint, token=self.token)[0], range(2)))
        self.assertEqual([200, 404], sorted(statuses))



    def test_24_saved_reports_private_idempotent_persisted_and_paginated(self):
        other = self.other_user()
        ids = []
        for _ in range(3):
            status, created, _ = request(self.base, 'POST', '/reports/create',
                {'title': 'Para guardar', 'type': 'otro', 'latitude': 20.6597, 'longitude': -103.3496}, self.token)
            self.assertEqual(200, status)
            ids.append(created['report_id'])
        for method, path in [('GET', '/reports/saved'), ('PUT', f'/reports/{ids[0]}/saved'), ('DELETE', f'/reports/{ids[0]}/saved')]:
            self.problem(request(self.base, method, path), 401)
            self.problem(request(self.base, method, path, token=self.jwt({'user_id': '999999'})), 401)
        self.assertEqual([], request(self.base, 'GET', '/reports/saved', token=other)[1]['reports'])
        for report_id in ids:
            for _ in range(2):
                status, body, _ = request(self.base, 'PUT', f'/reports/{report_id}/saved', {'user_id': 999999}, other)
                self.assertEqual(200, status)
                self.assertTrue(body['saved_by_me'])
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(lambda _: request(self.base, 'PUT', f'/reports/{ids[0]}/saved', token=other)[0], range(8)))
        self.assertEqual([200] * 8, statuses)
        self.assertEqual('3', self.sql('SELECT count(*) FROM saved_reports'))
        for query in ['?limit=0', '?limit=201', '?beforeId=0', '?beforeId=abc']:
            self.problem(request(self.base, 'GET', '/reports/saved' + query, token=other), 400)
        for method in ['PUT', 'DELETE']:
            self.problem(request(self.base, method, '/reports/0/saved', token=other), 400)
            self.problem(request(self.base, method, '/reports/999999/saved', token=other), 404)
        status, page, headers = request(self.base, 'GET', '/reports/saved?limit=2', token=other)
        self.assertEqual(200, status)
        self.assertIn('no-store', headers.get('Cache-Control', ''))
        self.assertEqual(ids[::-1][:2], [item['id'] for item in page['reports']])
        self.assertTrue(page['has_more'])
        self.assertTrue(all(item['saved_by_me'] for item in page['reports']))
        last = request(self.base, 'GET', f"/reports/saved?limit=2&beforeId={page['next_before_id']}", token=other)[1]
        self.assertEqual([ids[0]], [item['id'] for item in last['reports']])
        self.assertFalse(last['has_more'])
        self.assertIsNone(last['next_before_id'])
        self.assertEqual([], request(self.base, 'GET', '/reports/saved', token=self.token)[1]['reports'])
        for token, expected in [(None, False), (self.token, False), (other, True)]:
            for path in [f'/reports/{ids[0]}', '/reports', '/reports/search?query=Para', '/reports/recommended?limit=50']:
                body = request(self.base, 'GET', path, token=token)[1]
                report = body['report'] if 'report' in body else next(item for item in body['reports'] if item['id'] == ids[0])
                self.assertEqual(expected, report['saved_by_me'])
        self.sql((ROOT / 'database/migrations/003_saved_reports.sql').read_text())
        restarted = self.start_api()
        self.assertEqual(3, len(request(restarted, 'GET', '/reports/saved', token=other)[1]['reports']))
        for _ in range(2):
            status, body, _ = request(self.base, 'DELETE', f'/reports/{ids[0]}/saved', token=other)
            self.assertEqual(200, status)
            self.assertFalse(body['saved_by_me'])
        self.assertEqual(200, request(self.base, 'PUT', f'/reports/{ids[1]}/saved', token=self.token)[0])
        self.assertEqual(200, request(self.base, 'DELETE', f'/reports/{ids[1]}', token=self.token)[0])
        self.assertEqual('0', self.sql(f'SELECT count(*) FROM saved_reports WHERE report_id={ids[1]}'))
        self.assertEqual([ids[2]], [item['id'] for item in request(self.base, 'GET', '/reports/saved', token=other)[1]['reports']])
        limited = self.start_api({'RateLimiting__WritePermitLimit': '1'})
        self.assertEqual(200, request(limited, 'PUT', f'/reports/{ids[2]}/saved', token=other)[0])
        self.problem(request(limited, 'DELETE', f'/reports/{ids[2]}/saved', token=other), 429)



    def test_25_profile_avatar_create_replace_remove_and_permissions(self):
        private = '/users/me/avatar'
        content = f'/users/{self.user_id}/avatar'
        token = self.token

        def upload(data, jwt=token, field='avatar'):
            return multipart(self.base, private, jwt, data, method='PUT', file_field=field)

        def image(base):
            with urllib.request.urlopen(base + content, timeout=15) as response:
                self.assertEqual('image/jpeg', response.headers.get_content_type())
                self.assertEqual('nosniff', response.headers['X-Content-Type-Options'])
                self.assertIn('no-store', response.headers['Cache-Control'])
                return response.read()

        self.problem(request(self.base, 'GET', '/users/me'), 401)
        self.problem(request(self.base, 'GET', '/users/2147483647/avatar'), 404)
        catalog = request(self.base, 'GET', '/users/avatar-presets')[1]['presets']
        self.assertEqual(list(range(1, 9)), [entry['id'] for entry in catalog])
        with urllib.request.urlopen(self.base + '/users/1/avatar') as legacy:
            self.assertEqual('image/jpeg', legacy.headers.get_content_type())
        result = request(self.base, 'GET', '/users/me', token=token)
        self.assertEqual(200, result[0])
        self.assertIn('no-store', result[2]['Cache-Control'])
        self.assertEqual(content, result[1]['user']['avatar_url'])
        initial = result[1]['user']['avatar_preset']
        self.assertIn(initial, range(1, 9))
        self.assertEqual(str(initial), self.sql(f'SELECT avatar_preset FROM users WHERE id={self.user_id}'))
        self.assertFalse(result[1]['user']['has_custom_avatar'])
        def preset_image(id):
            with urllib.request.urlopen(self.base + f'/users/avatar-presets/{id}') as preset:
                self.assertEqual('image/jpeg', preset.headers.get_content_type())
                return preset.read()
        self.assertEqual(preset_image(initial), image(self.base))
        selected = initial % 8 + 1
        path = f'{private}/preset/{selected}'
        self.problem(request(self.base, 'PUT', path), 401)
        self.problem(request(self.base, 'PUT', f'{private}/preset/9', token=token), 400)
        selection = request(self.base, 'PUT', path, token=token)
        self.assertEqual(200, selection[0])
        self.assertEqual(selected, selection[1]['user']['avatar_preset'])
        self.assertEqual(preset_image(selected), image(self.base))
        self.problem(upload([png()], None), 401)
        self.problem(request(self.base, 'DELETE', private), 401)
        self.problem(upload([png()], field='photos'), 400)
        self.problem(upload([png(), png()]), 400)
        self.problem(upload([b'invalid']), 400)
        created = upload([png(700, 350) + b'private-upload-metadata'])
        self.assertEqual(200, created[0], created[1])
        self.assertEqual(content, created[1]['user']['avatar_url'])
        self.assertTrue(created[1]['user']['has_custom_avatar'])
        comments = f'/reports/{self.report_id}/comments'
        posted = request(self.base, 'POST', comments, {'user_comment': 'Comentario con foto.'}, token)
        self.assertEqual(200, posted[0])
        self.assertEqual(content, posted[1]['comment']['avatar_url'])
        comment_id = posted[1]['comment']['id']
        public = next(item for item in request(self.base, 'GET', comments)[1]['comments'] if item['id'] == comment_id)
        self.assertEqual(content, public['avatar_url'])
        original = image(self.base)
        self.assertTrue(original.startswith(b'\xff\xd8'))
        self.assertNotIn(b'private-upload-metadata', original)
        self.assertEqual((512, 256), self.jpeg_dimensions(original))
        schema = (ROOT / 'schema.sql').read_text()
        self.assertEqual(schema, (ROOT / 'jalisco-problemas_schema.sql').read_text())
        self.sql('CREATE DATABASE avatar_schema_fresh')
        for _ in range(2):
            self.sql(schema, database='avatar_schema_fresh')
            self.sql(schema)
        self.assertEqual('t', self.sql(
            "SELECT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema='public' "
            "AND table_name='users' AND column_name='avatar_jpeg')", database='avatar_schema_fresh'))
        self.assertEqual(original, image(self.base))
        self.problem(upload([b'invalid']), 400)
        self.assertEqual(original, image(self.base))

        self.assertEqual(405, request(self.base, 'DELETE', content, token=token)[0])
        current_profile = request(self.base, 'GET', '/users/me', token=token)[1]['user']
        self.assertEqual(self.user_id, current_profile['id'])
        self.assertEqual(content, current_profile['avatar_url'])
        self.assertEqual(200, upload([png(48, 36)])[0])
        updated = image(self.base)
        self.assertEqual((48, 36), self.jpeg_dimensions(updated))
        self.assertEqual(updated, image(self.start_api()))
        for _ in range(2):
            deleted = request(self.base, 'DELETE', private, token=token)
            self.assertEqual(200, deleted[0])
            self.assertFalse(deleted[1]['user']['has_custom_avatar'])
            self.assertEqual(selected, deleted[1]['user']['avatar_preset'])
        self.assertEqual(preset_image(selected), image(self.base))
        public = next(item for item in request(self.base, 'GET', comments)[1]['comments'] if item['id'] == comment_id)
        self.assertEqual(content, public['avatar_url'])

    @staticmethod
    def jpeg_dimensions(data):
        offset = 2
        while offset + 9 < len(data):
            marker = data[offset + 1]
            size = int.from_bytes(data[offset + 2:offset + 4], 'big')
            if marker == 0xc0:
                height, width = struct.unpack_from('>HH', data, offset + 5)
                return width, height
            offset += 2 + size
        raise AssertionError('JPEG dimensions missing')


    def test_26_report_moderation_private_idempotent_and_reversible(self):
        created = multipart(self.base, '/reports/create-with-photos', self.token, [png()],
                            {'title': 'Reporte para moderar', 'type': 'otro', 'latitude': 20.6597, 'longitude': -103.3496})
        self.assertEqual(200, created[0])
        report = created[1]['report']
        rid = report['id']
        photo = report['photos'][0]['id']
        public = f'/reports/{rid}'
        staff = f'/moderation/reports/{rid}'
        flag = {'reason': 'personal_data', 'note': 'Nota privada'}
        self.problem(request(self.base, 'GET', '/moderation/reports'), 401)
        self.problem(request(self.base, 'GET', staff, token=self.token), 403)
        self.problem(request(self.base, 'POST', public + '/flags', flag), 401)
        self.problem(request(self.base, 'POST', public + '/flags', {'reason': 'invalid'}, self.token), 400)
        for _ in range(2):
            self.assertEqual(200, request(self.base, 'POST', public + '/flags', flag, self.token)[0])
        self.assertEqual(200, request(self.base, 'GET', public)[0])
        self.assertNotIn('Nota privada', str(request(self.base, 'GET', public)[1]))
        self.assertEqual(200, request(self.base, 'PUT', public + '/saved', token=self.token)[0])
        self.sql(f'INSERT INTO report_moderators(user_id) VALUES ({self.user_id})')
        try:
            queue = request(self.base, 'GET', '/moderation/reports', token=self.token)[1]['reports']
            self.assertEqual([(rid, 1)], [(item['report_id'], item['pending_flags']) for item in queue])
            detail = request(self.base, 'GET', staff, token=self.token)[1]
            self.assertEqual('Nota privada', detail['flags'][0]['note'])
            self.assertNotIn('user_id', detail['flags'][0])
            decision = {'decision': 'hide', 'reason': 'Contiene datos personales', 'expected_version': detail['version']}
            self.assertEqual(200, request(self.base, 'PUT', staff + '/decision', decision, self.token)[0])
            self.problem(request(self.base, 'PUT', staff + '/decision', decision, self.token), 409)
            for suffix in ('', '/comments', '/status', '/status/history', f'/photos/{photo}/content'):
                self.problem(request(self.base, 'GET', public + suffix), 404)
            for listing in ('/reports', '/reports/saved', '/reports/search?query=moderar', '/reports/recommended?limit=50'):
                self.assertNotIn(rid, [item['id'] for item in request(self.base, 'GET', listing, token=self.token)[1]['reports']])
            self.problem(request(self.base, 'GET', staff + f'/photos/{photo}'), 401)
            private_request = urllib.request.Request(self.base + staff + f'/photos/{photo}', headers={'Authorization': 'Bearer ' + self.token})
            with urllib.request.urlopen(private_request) as image:
                self.assertEqual('image/jpeg', image.headers.get_content_type())
            detail = request(self.base, 'GET', staff, token=self.token)[1]
            self.assertTrue(detail['hidden'])
            self.assertTrue(detail['flags'][0]['reviewed'])
            self.assertEqual('hide', detail['decisions'][0]['decision'])
            restore = {'decision': 'restore', 'reason': 'Revisión concluida', 'expected_version': detail['version']}
            self.assertEqual(200, request(self.base, 'PUT', staff + '/decision', restore, self.token)[0])
            restored = request(self.base, 'GET', public)[1]['report']
            self.assertEqual(report['status_version'], restored['status_version'])
            self.assertEqual('reported', restored['status'])
            self.assertIn(rid, [item['id'] for item in request(self.base, 'GET', '/reports/saved', token=self.token)[1]['reports']])
        finally:
            self.sql(f'DELETE FROM report_moderators WHERE user_id={self.user_id}')


    def test_27_public_hotspots_group_pending_reports_with_category_and_age(self):
        start = '/reports/hotspots'
        area = start + '?bbox=-103.45,20.70,-103.37,20.74'
        for query in ('', '?bbox=-103,20,NaN,23', '?bbox=-110,20,-103,23', '?bbox=-103,23,-104,20'):
            self.problem(request(self.base, 'GET', start + query), 400)
        self.problem(request(self.base, 'GET', area + '&category=invalid'), 400)
        rows = (
            (-103.4200, 'baches', 'reported', False, 45),
            (-103.4180, 'accidente', 'still_present', False, 15),
            (-103.4160, 'baches', 'reported', False, 0),
            (-103.4300, 'agua', 'reported', False, 0),
            (-103.4305, 'agua', 'reported', False, 0),
            (-103.4310, 'agua', 'resolved', False, 0),
            (-103.4315, 'agua', 'reported', True, 0),
        )
        ids = []
        try:
            for longitude, category, status, hidden, age in rows:
                result = self.sql(f'''
                    INSERT INTO reports(title,longitude,latitude,ubication,type,user_id,status,moderation_hidden,created_at)
                    VALUES('Zona crítica de prueba',{longitude},20.72,'Prueba hotspots','{category}',{self.user_id},
                        '{status}',{str(hidden).lower()},CURRENT_TIMESTAMP - INTERVAL '{age} days')
                    RETURNING id
                ''')
                ids.append(int(result.splitlines()[0]))
            status, result, _ = request(self.base, 'GET', area)
            self.assertEqual(200, status, result)
            self.assertEqual(1, len(result['hotspots']))
            zone = result['hotspots'][0]
            self.assertEqual(ids[:3], [point['id'] for point in zone['points']])
            self.assertEqual(3, zone['unresolved_count'])
            self.assertEqual('baches', zone['dominant_category'])
            self.assertAlmostEqual(4.5, zone['score'], places=2)
            self.assertTrue(zone['oldest_reported_at'].endswith('Z'))
            self.assertGreater(zone['radius_m'], 200)
            self.assertEqual([zone], request(self.base, 'GET', area + '&category=baches')[1]['hotspots'])
            self.assertEqual([], request(self.base, 'GET', area + '&category=agua')[1]['hotspots'])
            edge = start + '?bbox=-103.417,20.71,-103.41,20.73'
            self.assertEqual(3, request(self.base, 'GET', edge)[1]['hotspots'][0]['unresolved_count'])
            self.sql(f"UPDATE reports SET status='resolved' WHERE id={ids[1]}")
            self.assertEqual([], request(self.base, 'GET', area)[1]['hotspots'])
        finally:
            if ids:
                report_ids = ','.join(map(str, ids))
                self.sql(f'BEGIN; DELETE FROM report_status_history WHERE report_id IN ({report_ids}); '
                         f'DELETE FROM reports WHERE id IN ({report_ids}); COMMIT;')


    def test_28_report_timeline_range_and_reopening(self):
        route = '/reports/timeline'
        area = route + '?from=2024-02-01&to=2024-03-01'
        for query in ('', '?from=2024-02-30&to=2024-03-01', '?from=2024-03-02&to=2024-03-01',
                      '?from=2024-01-01&to=2024-05-01', '?from=2099-01-01&to=2099-01-01'):
            self.problem(request(self.base, 'GET', route + query), 400)
        self.problem(request(self.base, 'GET', area + '&category=invalid'), 400)
        ids = []
        try:
            for day, category, hidden in (('2024-01-15', 'accidente', False), ('2024-02-10', 'baches', False),
                                          ('2024-02-10', 'baches', True), ('2024-02-18', 'agua', False)):
                rows = self.sql(f'''
                    INSERT INTO reports(title,longitude,latitude,ubication,type,user_id,moderation_hidden,created_at,status_updated_at)
                    VALUES('Demo historial',-103.42,20.72,'Historial','{category}',{self.user_id},
                        '{str(hidden).lower()}','{day} 12:00:00','{day} 18:00:00+00') RETURNING id
                ''')
                ids.append(int(rows.splitlines()[0]))
            for version, (day, status) in enumerate((('2024-01-20','resolved'),('2024-02-12','still_present'),
                                                      ('2024-02-24','resolved'),('2024-03-02','still_present')), 1):
                self.sql(f"UPDATE reports SET status='{status}', status_version={version}, "
                         f"status_updated_at='{day} 18:00:00+00' WHERE id={ids[0]}")
            status, data, _ = request(self.base, 'GET', area + '&category=baches')
            self.assertEqual(200, status, data)
            self.assertEqual('2024-02-01T06:00:00Z', data['start_at'])
            self.assertEqual('2024-03-02T06:00:00Z', data['end_exclusive'])
            self.assertEqual(ids[:2], [entry['id'] for entry in data['reports']])
            reopened, ongoing = data['reports']
            self.assertTrue(reopened['initially_resolved'])
            self.assertEqual([False, True], [event['resolved'] for event in reopened['changes']])
            self.assertEqual([2, 3], [event['version'] for event in reopened['changes']])
            self.assertFalse(ongoing['initially_resolved'])
            self.assertEqual([], ongoing['changes'])
            same_day = route + '?from=2024-02-10&to=2024-02-10&category=baches'
            self.assertEqual([ids[1]], [entry['id'] for entry in request(self.base, 'GET', same_day)[1]['reports']])
        finally:
            if ids:
                report_ids = ','.join(map(str, ids))
                self.sql(f'BEGIN; DELETE FROM report_status_history WHERE report_id IN ({report_ids}); '
                         f'DELETE FROM reports WHERE id IN ({report_ids}); COMMIT;')


    def test_29_coverage_rejects_colima_before_geocoding_or_writes(self):
        calls = len(self.geocoder.calls)
        count = self.sql('SELECT count(*) FROM reports')
        outside = {'title': 'Reporte límite', 'type': 'baches', 'latitude': 19.24, 'longitude': -103.72}
        self.problem(request(self.base, 'POST', '/reports/create', outside, self.token), 400)
        self.problem(multipart(self.base, '/reports/create-with-photos', self.token, [png()], outside), 400)
        self.problem(request(self.base, 'GET', '/locations/reverse?latitude=19.24&longitude=-103.72', token=self.token), 400)
        self.assertEqual(calls, len(self.geocoder.calls))
        self.assertEqual(count, self.sql('SELECT count(*) FROM reports'))


    def test_30_report_corridor_validates_and_compares_routes(self):
        path = '/routes/reports'
        config = {'Routing__BaseUrl': f'http://127.0.0.1:{self.geocoder.server_port}/',
                  'Routing__ApiKey': 'synthetic-ors-key'}
        base = self.start_api(config)
        origin = {'latitude': 20.665, 'longitude': -103.36}
        destination = {'latitude': 20.665, 'longitude': -103.34}
        trip = {'origin': origin, 'destination': destination, 'mode': 'bike'}
        calls = len(self.geocoder.route_calls)
        self.problem(request(base, 'POST', path, trip), 401)
        self.problem(request(base, 'POST', path, {**trip, 'mode': 'plane'}, self.token), 400)
        self.problem(request(base, 'POST', path, {**trip, 'destination': {'latitude': 19.24, 'longitude': -103.72}},
                             self.token), 400)
        self.problem(request(base, 'POST', path, {**trip, 'origin': {'latitude': 20.665}}, self.token), 400)
        self.assertEqual(calls, len(self.geocoder.route_calls))

        ids = []
        try:
            rows = ((20.6651, -103.347, 'baches', 'reported', False),
                    (20.6651, -103.354, 'agua', 'still_present', False),
                    (20.6681, -103.350, 'basura', 'reported', False),
                    (20.6651, -103.349, 'otro', 'resolved', False),
                    (20.6651, -103.351, 'otro', 'reported', True),
                    (20.6655, -103.351, 'otro', 'reported', False))
            for lat, lon, category, status, hidden in rows:
                result = self.sql(f'''
                    INSERT INTO reports(title,longitude,latitude,ubication,type,user_id,status,moderation_hidden)
                    VALUES('Prueba de corredor',{lon},{lat},'ZMG','{category}',{self.user_id},'{status}',{str(hidden).lower()})
                    RETURNING id
                ''')
                ids.append(int(result.splitlines()[0]))
            status, payload, headers = request(base, 'POST', path, trip, self.token)
            self.assertEqual(200, status, payload)
            self.assertIn('no-store', headers['Cache-Control'])
            self.assertEqual(calls + 1, len(self.geocoder.route_calls))
            endpoint, sent, authenticated = self.geocoder.route_calls[-1]
            self.assertEqual('/directions/cycling-regular/geojson', endpoint)
            self.assertEqual([[-103.36, 20.665], [-103.34, 20.665]], sent['coordinates'])
            self.assertEqual(2, sent['alternative_routes']['target_count'])
            self.assertTrue(authenticated)
            self.assertFalse(payload['alternatives_limited'])
            primary, alternative = payload['routes']
            self.assertEqual([ids[1], ids[0]], [report['id'] for report in primary['reports']])
            self.assertEqual({'agua': 1, 'baches': 1}, primary['summary_by_category'])
            self.assertEqual(6, primary['score'])
            self.assertEqual([ids[2]], [report['id'] for report in alternative['reports']])
            self.assertGreater(primary['reports'][0]['distance_from_start_m'], 0)

            self.problem(request(base, 'POST', path, {**trip, 'destination': {**destination, 'longitude': -103.33}},
                                 self.token), 422)
            self.problem(request(base, 'POST', path, {**trip, 'mode': 'walk'}, self.token), 503)
            throttled = request(base, 'POST', path, trip, self.token)
            self.problem(throttled, 429)
            self.assertIn('Retry-After', throttled[2])

            limited = self.start_api({**config, 'Routing__PerMinute': '1'})
            malformed = {**trip, 'destination': {**destination, 'longitude': -103.32}}
            self.problem(request(limited, 'POST', path, malformed, self.token), 503)
            budget = request(limited, 'POST', path, trip, self.other_user())
            self.problem(budget, 429)
            self.assertIn('Retry-After', budget[2])
        finally:
            if ids:
                report_ids = ','.join(map(str, ids))
                self.sql(f'BEGIN; DELETE FROM report_status_history WHERE report_id IN ({report_ids}); '
                         f'DELETE FROM reports WHERE id IN ({report_ids}); COMMIT;')


if __name__ == '__main__':
    unittest.main(verbosity=2)
