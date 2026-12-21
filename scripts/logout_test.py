#!/usr/bin/env python3
"""Verify that logout revokes the selected demo session only."""
import json
import os
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get('URL', 'http://localhost:8080').rstrip('/')


def call(method, path, body=None, token=None):
    headers = {'Content-Type': 'application/json'}
    if token: headers['Authorization'] = 'Bearer ' + token
    request = urllib.request.Request(BASE+'/api'+path,
        None if body is None else json.dumps(body).encode(), headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            content = response.read().decode('utf-8')
            return response.status, json.loads(content) if content else None
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode('utf-8', errors='replace')


def expect(condition, message):
    if not condition: raise RuntimeError(message)


def main():
    credentials = {'email':f'logout-{uuid.uuid4()}@example.com', 'password':'test-password-123'}
    code, result = call('POST','/register',credentials); expect(code==200, f'Register failed: {result}')
    code, one = call('POST','/login',credentials); expect(code==200, f'First login failed: {one}')
    code, two = call('POST','/login',credentials); expect(code==200, f'Second login failed: {two}')
    first, second = one['token'], two['token']
    expect(first != second, 'Expected distinct session tokens')
    code, _ = call('GET','/account',token=first); expect(code==200, f'First session not active: {code}')
    code, _ = call('GET','/account',token=second); expect(code==200, f'Second session not active: {code}')
    code, _ = call('POST','/logout',token=first); expect(code==204, f'Expected logout 204, got {code}')
    code, _ = call('GET','/account',token=first); expect(code==401, f'Logged-out token remained valid: {code}')
    code, _ = call('GET','/account',token=second); expect(code==200, f'Other session was affected: {code}')
    code, _ = call('POST','/logout',token=first); expect(code==401, f'Expected revoked token rejected: {code}')
    code, _ = call('POST','/logout'); expect(code==401, f'Expected missing token rejected: {code}')
    code, _ = call('POST','/logout',token=second); expect(code==204, f'Second logout failed: {code}')
    code, _ = call('GET','/account',token=second); expect(code==401, f'Second token remained valid: {code}')
    print('PASS: logout revokes only the selected session.')
    print('PASS: revoked and missing tokens are rejected.')
    print('The test account remains in the demo database.')


if __name__ == '__main__':
    main()
