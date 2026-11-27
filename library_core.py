"""Supabase Auth, PostgREST and Storage access. No service-role credentials."""
import base64
import csv
import io
import json
import re
import time
import uuid
import zipfile
from collections import Counter
from datetime import date, datetime, timezone
from urllib.parse import quote, urlparse

import requests

TABLES = ('sermons', 'churches', 'preaching_history', 'sermon_documents')
BUCKET = 'sermon-documents'
MAX_FILE = 20 * 1024 * 1024
MAX_BACKUP = 100 * 1024 * 1024

class LibraryError(Exception):
    pass

class SessionExpired(LibraryError):
    pass


def check_config(url, key):
    url = str(url).strip().rstrip('/')
    key = str(key).strip()
    u = urlparse(url)
    if u.scheme != 'https' or not u.hostname or u.path or u.query or u.fragment or u.username or u.password:
        raise LibraryError('Use your Supabase HTTPS project URL, without /rest/v1 or another path.')
    if key.startswith('sb_publishable_'):
        return url, key
    try:
        payload = key.split('.')[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
        if claims.get('role') == 'anon':
            return url, key
    except (ValueError, IndexError, TypeError):
        pass
    raise LibraryError('Use a Supabase publishable key or legacy anon key. Never use a secret or service_role key.')


def safe_link(value):
    try:
        u = urlparse(value or '')
        return u.scheme in ('https', 'http') and bool(u.hostname) and not u.username and not u.password
    except ValueError:
        return False


def safe_filename(name):
    name = str(name).replace('\\', '/').split('/')[-1]
    return re.sub(r'[^\w.() -]', '_', name, flags=re.UNICODE).strip(' .')[:140] or 'document'


class API:
    def __init__(self, url, key, session=None):
        self.url, self.key = check_config(url, key)
        self.session = session if session is not None else {}

    def request(self, method, path, *, authorized=True, headers=None, **kwargs):
        if authorized:
            self.ensure_session()
        h = {'apikey': self.key, 'Accept': 'application/json'}
        if authorized:
            h['Authorization'] = 'Bearer ' + self.session['access_token']
        if headers:
            h.update(headers)
        try:
            response = requests.request(method, self.url + path, headers=h,
                                        timeout=(10, 90), allow_redirects=False, **kwargs)
        except requests.RequestException as e:
            raise LibraryError('Could not reach Supabase. Check the connection or whether the project is paused. If saving, check the records before retrying.') from e
        if 200 <= response.status_code < 300:
            return response
        if authorized and response.status_code == 401:
            raise SessionExpired('Your session has expired. Please sign in again.')
        try:
            data = response.json()
            msg = str(data.get('message') or data.get('msg') or data.get('error_description') or data.get('error') or '')[:500]
        except (ValueError, AttributeError):
            msg = ''
        raise LibraryError(f'Supabase returned HTTP {response.status_code}: {msg or "Request could not be completed."}')

    def authenticate(self, grant, payload):
        response = self.request('POST', '/auth/v1/token', authorized=False,
                                params={'grant_type': grant}, json=payload).json()
        if not response.get('access_token') or not response.get('refresh_token'):
            raise LibraryError('Supabase did not return a valid session.')
        response['expires_at'] = time.time() + int(response.get('expires_in', 3600))
        if not response.get('user'):
            response['user'] = self.session.get('user', {})
        self.session.clear()
        self.session.update(response)

    def login(self, email, password):
        self.authenticate('password', {'email': email, 'password': password})

    def ensure_session(self):
        if not self.session.get('access_token'):
            raise SessionExpired('Please sign in.')
        if time.time() >= self.session.get('expires_at', 0) - 60:
            try:
                self.authenticate('refresh_token', {'refresh_token': self.session['refresh_token']})
            except LibraryError as e:
                raise SessionExpired('Your session could not be refreshed. Please sign in again.') from e

    @property
    def user_id(self):
        return str(uuid.UUID(self.session['user']['id']))

    def logout(self):
        try:
            self.request('POST', '/auth/v1/logout', params={'scope': 'local'})
        finally:
            self.session.clear()

    def rows(self, table):
        assert table in TABLES
        result = []
        # Fetch every page, including projects with a reduced API row limit.
        while True:
            batch = self.request('GET', '/rest/v1/' + table, params={
                'select': '*', 'order': 'id.asc', 'limit': 500, 'offset': len(result)
            }).json()
            if not batch:
                return result
            result.extend(batch)

    def save(self, table, fields, record_id=None):
        assert table in TABLES
        if record_id:
            r = self.request('PATCH', '/rest/v1/' + table,
                             params={'id': 'eq.' + str(uuid.UUID(record_id))},
                             json=fields, headers={'Prefer': 'return=representation'})
        else:
            r = self.request('POST', '/rest/v1/' + table, json=fields,
                             headers={'Prefer': 'return=representation'})
        rows = r.json()
        if len(rows) != 1:
            raise LibraryError('No unique record was saved. Refresh and check the library.')
        return rows[0]

    def remove(self, table, record_id):
        assert table in TABLES
        rows = self.request('DELETE', '/rest/v1/' + table,
            params={'id': 'eq.' + str(uuid.UUID(record_id))},
            headers={'Prefer': 'return=representation'}).json()
        if len(rows) != 1:
            raise LibraryError('No record was removed. Refresh and check the library.')

    def storage_path(self, path):
        if not path.startswith(self.user_id + '/'):
            raise LibraryError('This attachment path does not belong to your account.')
        return quote(path, safe='/')

    def upload(self, sermon_id, filename, content, doc_type, notes):
        if not content or len(content) > MAX_FILE:
            raise LibraryError('Choose a nonempty document smaller than 20 MB.')
        name = safe_filename(filename)
        path = self.user_id + '/' + str(uuid.uuid4()) + '/' + name
        # Keep documents as opaque bytes; never interpret uploaded active content.
        self.request('POST', f'/storage/v1/object/{BUCKET}/{self.storage_path(path)}',
                     data=content, headers={'Content-Type': 'application/octet-stream', 'x-upsert': 'false'})
        # On a failed/ambiguous metadata request, retain the blob for manual recovery.
        try:
            return self.save('sermon_documents', {'sermon_id': sermon_id,
                'document_name': name, 'document_type': doc_type, 'storage_path': path, 'notes': notes})
        except LibraryError as e:
            raise LibraryError('File uploaded but the attachment record could not be confirmed. Check the document list before retrying. An administrator can recover the original file in Storage.') from e

    def download(self, path):
        return self.request('GET', f'/storage/v1/object/authenticated/{BUCKET}/{self.storage_path(path)}').content

    def remove_document(self, doc):
        # Remove the link only after deleting its stored object. Failure leaves the
        # original metadata visible, so the user can investigate/retry.
        if doc.get('storage_path'):
            self.storage_path(doc['storage_path'])
            self.request('DELETE', f'/storage/v1/object/{BUCKET}', json={'prefixes': [doc['storage_path']]})
        self.remove('sermon_documents', doc['id'])


def joined_history(history, sermons, churches):
    s = {r['id']: r for r in sermons}
    c = {r['id']: r for r in churches}
    return sorted([{**h, 'sermon_title': s.get(h['sermon_id'], {}).get('title', '(Unknown sermon)'),
                    'church_name': c.get(h['church_id'], {}).get('name', '(Unknown church)'),
                    'scripture': s.get(h['sermon_id'], {}).get('scripture', '') or '',
                    'location': ', '.join(filter(None, [c.get(h['church_id'], {}).get('city'), c.get(h['church_id'], {}).get('state')]))}
                   for h in history], key=lambda h: (h['engagement_date'], h['id']), reverse=True)


def prior_preachings(history, sermon_id, church_id, exclude_id=None):
    return [h for h in history if h['sermon_id'] == sermon_id and h['church_id'] == church_id
            and h['status'] == 'preached' and h['id'] != exclude_id]


def counts(history, sermons, churches, today=None):
    today = today or date.today()
    preached = [h for h in history if h['status'] == 'preached']
    planned = [h for h in history if h['status'] == 'planned' and h['engagement_date'] >= today.isoformat()]
    return {'sermons': len(sermons), 'churches': len(churches), 'visited': len({h['church_id'] for h in preached}),
            'preached': len(preached), 'this_year': sum(h['engagement_date'][:4] == str(today.year) for h in preached),
            'upcoming': len(planned), 'frequency': Counter(h['sermon_id'] for h in preached)}


def find_matches(records, query, fields):
    # All words match anywhere across the selected fields.
    words = query.casefold().split()
    return [r for r in records if all(w in ' '.join(str(r.get(f) or '') for f in fields).casefold() for w in words)]


def csv_export(records, fields):
    out = io.StringIO(newline='')
    w = csv.DictWriter(out, fieldnames=fields, extrasaction='ignore')
    w.writeheader()
    for r in records:
        # Prevent spreadsheet formula execution from arbitrary user content.
        row = {}
        for f in fields:
            v = r.get(f, '')
            if isinstance(v, str) and (v.lstrip().startswith(('=', '+', '-', '@')) or v.startswith(('\t', '\r', '\n'))):
                v = "'" + v
            row[f] = v
        w.writerow(row)
    return out.getvalue().encode('utf-8-sig')


HISTORY_CSV = ['engagement_date', 'sermon_title', 'scripture', 'church_name', 'location', 'service', 'occasion', 'status', 'notes']


def make_backup(api, records):
    buf = io.BytesIO()
    failures = []
    total = 0
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('records.json', json.dumps(records, ensure_ascii=False, indent=2))
        h = joined_history(records['preaching_history'], records['sermons'], records['churches'])
        z.writestr('preaching-history.csv', csv_export(h, HISTORY_CSV))
        for d in records['sermon_documents']:
            path = d.get('storage_path')
            if not path:
                continue
            if total >= MAX_BACKUP:
                failures.append({'id': d['id'], 'reason': '100 MB document export limit; download individually'})
                continue
            try:
                data = api.download(path)
                if total + len(data) > MAX_BACKUP:
                    failures.append({'id': d['id'], 'reason': '100 MB document export limit; download individually'})
                    continue
                z.writestr('documents/' + str(uuid.UUID(d['id'])) + '/' + safe_filename(d['document_name']), data)
                total += len(data)
            except SessionExpired:
                raise
            except LibraryError:
                failures.append({'id': d['id'], 'reason': 'Attachment unavailable; retry export or download individually'})
        z.writestr('manifest.json', json.dumps({'format': 'my-sermon-library-cloud-v1',
            'exported_at': datetime.now(timezone.utc).isoformat(), 'missing_attachments': failures,
            'note': 'External document URLs are exported as links, not remote files.'}, indent=2))
    return buf.getvalue(), failures
