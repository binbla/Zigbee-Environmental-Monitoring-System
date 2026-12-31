"""Parse and assemble camera addresses without exposing credentials."""
import ipaddress
import re
from urllib.parse import quote, unquote, urlsplit


class PasswordTargetChanged(ValueError):
    """An existing password cannot be silently sent to a different target."""


def parse(url):
    if not url:
        return None
    try:
        p = urlsplit(url)
        if p.scheme.lower() not in ('rtsp', 'rtsps') or not p.hostname or p.fragment:
            return None
        port = p.port or (322 if p.scheme.lower() == "rtsps" else 554)
        return dict(scheme=p.scheme.lower(), host=p.hostname, port=port,
                    username=unquote(p.username or ''), resource=p.path + (('?' + p.query) if p.query else ''),
                    has_password=bool(p.password))
    except ValueError:
        return None


def assemble(value, old):
    if value is None:
        return None
    previous = parse(old)
    host = value['host']
    if not host or any(c.isspace() or ord(c) < 33 or ord(c) == 127 for c in host) or any(c in host for c in '/?#@[]\\%'):
        raise ValueError()
    if ':' in host:
        ipaddress.IPv6Address(host)
        authority = '[' + host + ']'
    else:
        if not re.fullmatch(r'[A-Za-z0-9._-]+', host):
            raise ValueError()
        authority = host
    resource = normalize_resource(value.get('resource', ''))
    password = value.get('password')
    if not password and previous and previous['has_password']:
        old_host = previous['host']
        try:
            same_host = ipaddress.ip_address(host) == ipaddress.ip_address(old_host)
        except ValueError:
            same_host = host.lower() == old_host.lower()
        if not same_host or any(value[k] != previous[k] for k in ('scheme', 'port', 'username')):
            raise PasswordTargetChanged()
        password = unquote(urlsplit(old).password or '')
    user = value['username']
    auth = quote(user, safe='')
    if password:
        auth += ':' + quote(password, safe='')
    if auth:
        auth += '@'
    return f"{value['scheme']}://{auth}{authority}:{value['port']}{resource}"


def management(value):
    if not value:
        return None
    try:
        p = urlsplit(value)
        if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value) or p.scheme not in ('http', 'https') or not p.hostname or p.username is not None or p.password is not None or p.port == 0:
            raise ValueError()
    except ValueError:
        raise ValueError('invalid management URL') from None
    return value


def default_management(access):
    if not access:
        return None
    host = access['host']
    return 'http://' + (f'[{host}]' if ':' in host else host) + ':80'


def normalize_resource(resource):
    if ('#' in resource or '://' in resource or resource.startswith('//')
            or any(ord(c) < 32 or ord(c) == 127 or c.isspace() for c in resource)):
        raise ValueError('invalid resource')
    return '/' + resource if resource and not resource.startswith(('/', '?')) else resource


def live_source(row, channel_id, stream_id):
    source = row.get('rtsp_url')
    if not parse(source):
        return None
    for channel in row.get('channels', []):
        if channel['id'] == channel_id:
            for stream in channel['streams']:
                if stream['id'] == stream_id:
                    try:
                        resource = normalize_resource(stream['resource_path'])
                        p = urlsplit(source)
                        return p.scheme + '://' + p.netloc + resource
                    except (ValueError, KeyError, TypeError):
                        return None
    return None
