#!/usr/bin/env python3
"""Capture an authenticated local ZEMS page through ChromeDriver."""

import argparse
import base64
from contextlib import contextmanager, suppress
from math import isfinite
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

import httpx

PORTS = ('5173', '8765')
VIEWPORTS = {'desktop': (1440, 900), 'mobile': (390, 844)}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', choices=PORTS, default='5173')
    parser.add_argument('--path', default='/', help='same-origin absolute path')
    parser.add_argument('--wait-for', default='.console', help='CSS selector')
    parser.add_argument('--device', choices=VIEWPORTS, default='desktop')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--username', default='admin')
    parser.add_argument('--password-file', type=Path, default=Path.home() / '.config/zems-dev/web-admin-password')
    parser.add_argument('--timeout', type=float, default=20)
    args = parser.parse_args()
    try:
        path = urlsplit(args.path)
    except ValueError:
        parser.error('--path must be a local absolute path')
    if (not args.path.startswith('/') or args.path.startswith('//') or '\\' in args.path
            or path.scheme or path.netloc or any(ord(char) < 32 for char in args.path)):
        parser.error('--path must be a local absolute path')
    if not isfinite(args.timeout) or args.timeout <= 0:
        parser.error('--timeout must be positive and finite')
    return args


@contextmanager
def authenticated_cookie(origin, args):
    with args.password_file.open(encoding='utf-8') as file:
        metadata = os.fstat(file.fileno())
        if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
            raise RuntimeError('密码文件必须由当前用户拥有，且只允许当前用户访问')
        password = file.read().rstrip('\r\n')
    with httpx.Client(base_url=origin, headers={'Origin': origin}, timeout=5, trust_env=False) as client:
        response = client.post('/api/v1/auth/login', json={'username': args.username, 'password': password})
        del password
        if response.status_code != 200:
            raise RuntimeError(f'登录失败（HTTP {response.status_code}）')
        try:
            cookie = client.cookies.get('zems_session')
            if not cookie:
                raise RuntimeError('登录响应缺少会话 cookie')
            yield cookie
        finally:
            try:
                logged_out = client.post('/api/v1/auth/logout').status_code == 200
            except httpx.HTTPError:
                logged_out = False
            if not logged_out:
                print('警告：服务端登出失败', file=sys.stderr)


@contextmanager
def chromedriver(timeout):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    with subprocess.Popen(
        ['chromedriver', f'--port={port}', '--allowed-ips=127.0.0.1'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ) as process:
        try:
            with httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=timeout, trust_env=False) as client:
                deadline = time.monotonic() + timeout
                while True:
                    try:
                        if client.get('/status', timeout=1).is_success:
                            break
                    except httpx.TransportError:
                        pass
                    if process.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError('ChromeDriver 启动失败')
                    time.sleep(.1)
                yield client
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()


def request(driver, method, path, body=None):
    response = driver.request(method, path, json=body)
    if response.status_code >= 400:
        raise RuntimeError(f'WebDriver 请求失败（HTTP {response.status_code}）')
    return response.json()['value']


def capture(driver, origin, cookie, args):
    options = {'args': ['--headless=new', '--disable-gpu']}
    caps = {'capabilities': {'alwaysMatch': {'browserName': 'chrome', 'goog:chromeOptions': options}}}
    session = request(driver, 'POST', '/session', caps)['sessionId']
    prefix = '/session/' + session
    try:
        width, height = VIEWPORTS[args.device]
        request(driver, 'POST', prefix + '/window/rect', {'width': width, 'height': height})
        request(driver, 'POST', prefix + '/url', {'url': origin + '/'})
        request(driver, 'POST', prefix + '/cookie', {
            'cookie': {'name': 'zems_session', 'value': cookie, 'path': '/', 'httpOnly': True, 'sameSite': 'Strict'},
        })
        request(driver, 'POST', prefix + '/url', {'url': origin + args.path})
        deadline = time.monotonic() + args.timeout
        locator = {'using': 'css selector', 'value': args.wait_for}
        while not driver.post(prefix + '/element', json=locator).is_success:
            if time.monotonic() >= deadline:
                raise RuntimeError('等待 CSS 选择器超时')
            time.sleep(.2)
        return base64.b64decode(request(driver, 'GET', prefix + '/screenshot'), validate=True)
    finally:
        with suppress(httpx.HTTPError):
            driver.delete(prefix)


def save_screenshot(path, data):
    descriptor = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'wb') as output:
        os.fchmod(output.fileno(), 0o600)
        output.write(data)
        output.truncate()


def main():
    args = parse_args()
    origin = f'http://127.0.0.1:{args.port}'
    try:
        with authenticated_cookie(origin, args) as cookie, chromedriver(args.timeout) as driver:
            save_screenshot(args.output, capture(driver, origin, cookie, args))
    except (OSError, ValueError, KeyError, httpx.HTTPError, RuntimeError) as error:
        # Keep server responses, WebDriver payloads and credentials out of logs.
        detail = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        print('截图失败：' + detail, file=sys.stderr)
        return 1
    print(args.output.resolve())
    return 0


if __name__ == '__main__':
    sys.exit(main())
