#!/usr/bin/env python3
"""Capture an authenticated local development page using the WebDriver protocol."""
import argparse
import base64
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

import httpx


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port', choices=['5173', '8765'], default='5173')
    p.add_argument('--path', default='/', help='same-origin absolute path')
    p.add_argument('--wait-for', default='.console', help='CSS selector')
    p.add_argument('--device', choices=['desktop', 'mobile'], default='desktop')
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--username', default='admin')
    p.add_argument('--password-file', type=Path, default=Path.home() / '.config/zems-dev/web-admin-password')
    p.add_argument('--timeout', type=float, default=20)
    args = p.parse_args()
    u = urlsplit(args.path)
    if not args.path.startswith('/') or args.path.startswith('//') or '\\' in args.path or u.scheme or u.netloc or any(ord(c) < 32 for c in args.path):
        p.error('--path must be a local absolute path')
    if args.timeout <= 0:
        p.error('--timeout must be positive')
    origin = f'http://127.0.0.1:{args.port}'
    driver = None
    session = None
    logged_in = False
    with (
        httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client,
        httpx.Client(timeout=args.timeout, trust_env=False, follow_redirects=False) as webdriver,
    ):
        try:
            metadata = args.password_file.stat()
            if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                raise RuntimeError('密码文件必须由当前用户拥有，且只允许当前用户访问')
            password = args.password_file.read_text(encoding='utf-8').rstrip('\r\n')
            response = client.post(origin + '/api/v1/auth/login', headers={'Origin': origin}, json={'username': args.username, 'password': password})
            del password
            if response.status_code != 200:
                raise RuntimeError(f'登录失败（HTTP {response.status_code}）')
            logged_in = True
            cookie = client.cookies.get('zems_session')
            if not cookie:
                raise RuntimeError('登录响应缺少会话 cookie')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            driver_url = f'http://127.0.0.1:{port}'
            driver = subprocess.Popen(['chromedriver', f'--port={port}', '--allowed-ips=127.0.0.1'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.monotonic() + args.timeout
            while True:
                try:
                    webdriver.get(driver_url + '/status')
                    break
                except httpx.TransportError:
                    if driver.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError('ChromeDriver 启动失败')
                    time.sleep(.1)
            def wd(method, path, body=None):
                r = webdriver.request(method, driver_url + path, json=body)
                if r.status_code >= 400:
                    raise RuntimeError(f'WebDriver 请求失败（HTTP {r.status_code}）')
                return r.json()['value']
            caps = {'capabilities': {'alwaysMatch': {'browserName': 'chrome', 'goog:chromeOptions': {'args': ['--headless=new', '--disable-gpu']}}}}
            session = wd('POST', '/session', caps)['sessionId']
            prefix = '/session/' + session
            width, height = (1440, 900) if args.device == 'desktop' else (390, 844)
            wd('POST', prefix + '/window/rect', {'width': width, 'height': height})
            wd('POST', prefix + '/url', {'url': origin + '/'})
            wd('POST', prefix + '/cookie', {'cookie': {'name': 'zems_session', 'value': cookie, 'path': '/', 'httpOnly': True, 'sameSite': 'Strict'}})
            wd('POST', prefix + '/url', {'url': origin + args.path})
            deadline = time.monotonic() + args.timeout
            while True:
                result = webdriver.post(driver_url + prefix + '/element', json={'using': 'css selector', 'value': args.wait_for})
                if result.status_code == 200:
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError('等待 CSS 选择器超时')
                time.sleep(.2)
            data = wd('GET', prefix + '/screenshot')
            screenshot = base64.b64decode(data, validate=True)
            descriptor = os.open(args.output, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descriptor, 'wb') as output:
                os.fchmod(output.fileno(), 0o600)
                output.write(screenshot)
                output.truncate()
            print(args.output.resolve())
        except (OSError, ValueError, KeyError, httpx.HTTPError, RuntimeError) as exc:
            # Never include server responses, URLs, credentials or WebDriver payloads.
            print('截图失败：' + (str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__), file=sys.stderr)
            return 1
        finally:
            if session:
                try:
                    webdriver.delete(driver_url + '/session/' + session)
                except httpx.HTTPError:
                    pass
            if driver:
                driver.terminate()
                try:
                    driver.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    driver.kill()
                    driver.wait()
            if logged_in:
                try:
                    r = client.post(origin + '/api/v1/auth/logout', headers={'Origin': origin})
                    if r.status_code != 200:
                        print('警告：服务端登出失败', file=sys.stderr)
                except httpx.HTTPError:
                    print('警告：服务端登出失败', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
