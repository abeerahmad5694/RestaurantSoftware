"""
Mobile (Android) app publishing.

The sidebar bottom button asks these endpoints for the *current* address of
this server, shows a confirmation dialog and then downloads the APK that the
administrator uploaded under Settings -> Mobile App.

Why an API instead of a hardcoded link: the software runs on the shop's own
machine, so its address (`http://192.168.1.5:5000/`) is different in every
installation and can change. Every URL here is built from the incoming
request, so the button always points at the machine the browser is talking to.
"""

import os
import socket
import time

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.configuration.models import Branch, Company, CompanyConfiguration

APK_CONTENT_TYPE = 'application/vnd.android.package-archive'


# ─────────────────────────────────────────────────────────────────────────────
# helpers
# ─────────────────────────────────────────────────────────────────────────────

def company_and_branch(request):
    """Tenant of the logged-in user, falling back to the first company."""
    profile = getattr(getattr(request, 'user', None), 'userprofile', None)
    company = getattr(profile, 'company', None)
    branch = getattr(profile, 'branch', None)
    if company is None:
        company = Company.objects.order_by('id').first()
    if branch is None and company is not None:
        branch = Branch.objects.filter(company=company).order_by('id').first()
    return company, branch


def mobile_config(company=None, branch=None):
    """Return the saved `mobile` section (defaults merged) for a tenant."""
    from apps.configuration.selectors import get_company_config

    data, _ = get_company_config(
        company.id if company else None,
        branch.id if branch else None,
    )
    return data.get('mobile', {}) or {}


#: The APK that ships with the software (mobile/dist -> media/mobile). When
#: nothing is configured this is what the sidebar button serves, so a fresh
#: install works without uploading anything.
DEFAULT_APK_RELATIVE = 'mobile/alphapos.apk'


def _uploaded_path(config):
    name = (config or {}).get('apk_file') or ''
    if not name:
        return ''
    try:
        path = default_storage.path(name)
    except (NotImplementedError, ValueError):
        path = os.path.join(settings.MEDIA_ROOT, name)
    return path if os.path.isfile(path) else ''


def resolve_apk(config):
    """
    Find the APK to serve.

    Three sources, in priority order:
      1. `apk_path`  — a path on this machine typed in Settings, for the common
         case "I copied the APK to the client PC, here is where it sits".
         Absolute paths are used as-is, relative ones resolve inside MEDIA_ROOT.
      2. `apk_file`  — a file uploaded through Settings (stored in MEDIA_ROOT).
      3. the bundled default `MEDIA_ROOT/mobile/alphapos.apk`.

    Returns (absolute_path, source, path_state) where source is
    'path' | 'upload' | 'default' | 'none' and path_state is
    'missing' when an `apk_path` was typed but no file is there.
    """
    config = config or {}
    typed = (config.get('apk_path') or '').strip()
    path_state = ''
    if typed:
        candidate = os.path.expanduser(typed)
        if not os.path.isabs(candidate):
            candidate = os.path.join(settings.MEDIA_ROOT, candidate)
        candidate = os.path.normpath(candidate)
        if os.path.isfile(candidate):
            return candidate, 'path', 'found'
        path_state = 'missing'

    uploaded = _uploaded_path(config)
    if uploaded:
        return uploaded, 'upload', path_state

    bundled = os.path.join(settings.MEDIA_ROOT, DEFAULT_APK_RELATIVE)
    if os.path.isfile(bundled):
        return bundled, 'default', path_state

    return '', 'none', path_state


def apk_absolute_path(config):
    """Filesystem path of the published APK, or '' when nothing is published."""
    return resolve_apk(config)[0]


def apk_size(config):
    path = apk_absolute_path(config)
    if not path:
        return 0
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def human_size(size):
    size = int(size or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return f'{size:.0f} {unit}' if unit == 'B' else f'{size:.1f} {unit}'
        size /= 1024.0
    return f'{size:.1f} GB'


def detected_base_url(request):
    """Address the browser used to reach us — the safest guess for the app."""
    if request is None:
        return ''
    return request.build_absolute_uri('/')


def effective_server_url(request, config=None):
    """
    The address the Android app should open.

    An explicit value from Settings wins; otherwise we hand back the address
    the browser is using, which is exactly the machine hosting the software.
    """
    config = config if config is not None else mobile_config()
    configured = (config.get('server_url') or '').strip()
    if configured:
        if '://' not in configured:
            configured = 'http://' + configured
        if not configured.endswith('/'):
            configured += '/'
        return configured
    return detected_base_url(request)


def lan_addresses():
    """Best-effort list of this machine's LAN IPv4 addresses."""
    found = set()
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(('8.8.8.8', 80))
            found.add(sock.getsockname()[0])
        finally:
            sock.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in found if ip and not ip.startswith('127.'))


def suggested_server_urls(request, limit=4):
    """Candidate addresses to show in Settings (detected first)."""
    urls = []
    detected = detected_base_url(request)
    if detected:
        urls.append(detected)
    try:
        port = request.get_port()
    except Exception:  # pragma: no cover - very old request objects
        port = '80'
    scheme = 'https' if request.is_secure() else 'http'
    for ip in lan_addresses():
        url = f'{scheme}://{ip}:{port}/' if port not in ('80', '443') else f'{scheme}://{ip}/'
        if url not in urls:
            urls.append(url)
    return urls[:limit]


# ─────────────────────────────────────────────────────────────────────────────
# endpoints
# ─────────────────────────────────────────────────────────────────────────────

@never_cache
@require_GET
def app_info(request):
    """
    Everything the confirmation dialog and the Android setup screen need.

    Public on purpose: the phone must be able to test a typed address before
    anybody is logged in. Only presentational data is exposed here.
    """
    company, branch = company_and_branch(request)
    config = mobile_config(company, branch)
    path, source, path_state = resolve_apk(config)
    published = bool(path) and bool(config.get('enabled'))
    size = apk_size(config) if published else 0
    server_url = effective_server_url(request, config)

    return JsonResponse({
        'success': True,
        'enabled': bool(config.get('enabled')),
        'show_button': bool(config.get('show_button', True)),
        'published': published,
        'app_name': config.get('app_name') or 'Alpha POS',
        'version': config.get('version') or '',
        'size': size,
        'size_text': human_size(size) if size else '',
        'updated_at': config.get('apk_updated_at') or '',
        'server_url': server_url,
        'detected_url': detected_base_url(request),
        'download_url': request.build_absolute_uri(reverse('mobile_app_download')) if published else '',
        'company': company.name if company else '',
        'branch': branch.name if branch else '',
        'apk_source': source,
        'apk_path': config.get('apk_path') or '',
        'apk_path_state': path_state,
        'app_version_code': config.get('version_code') or 0,
    })


@never_cache
@require_GET
def app_download(request):
    """Stream the published APK with a friendly, versioned file name."""
    company, branch = company_and_branch(request)
    config = mobile_config(company, branch)
    if not config.get('enabled'):
        raise Http404('Mobile app is disabled')
    path, source, path_state = resolve_apk(config)
    if not path:
        if path_state == 'missing':
            raise Http404(
                'The APK path configured in Settings points at no file: '
                f"{config.get('apk_path')!r}"
            )
        raise Http404('No APK has been published yet')

    app_name = (config.get('app_name') or 'AlphaPOS').replace(' ', '-')
    version = (config.get('version') or '').strip()
    filename = f'{app_name}-{version}.apk' if version else f'{app_name}.apk'

    response = FileResponse(open(path, 'rb'), content_type=APK_CONTENT_TYPE)
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['Content-Length'] = str(os.path.getsize(path))
    response['Cache-Control'] = 'no-store'
    return response


@never_cache
@require_GET
def app_ping(request):
    """
    Lightweight handshake used by the Android app's "Test connection" button.

    Returns enough for the app to confirm it reached *this* software and not
    a random web page on the network.
    """
    company, branch = company_and_branch(request)
    config = mobile_config(company, branch)
    return JsonResponse({
        'success': True,
        'app': 'restaurant-pos',
        'app_name': config.get('app_name') or 'Alpha POS',
        'server_url': effective_server_url(request, config),
        'company': company.name if company else '',
        'branch': branch.name if branch else '',
        'touch_pos_url': request.build_absolute_uri('/sale/touch/'),
        'server_time': timezone.now().isoformat(timespec='seconds'),
        'timestamp': int(time.time()),
    })
