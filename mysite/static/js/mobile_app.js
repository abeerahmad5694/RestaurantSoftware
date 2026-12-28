/**
 * Mobile app download — the button at the bottom of the sidebar.
 *
 * Flow: click  →  GET /mobile/app/info/  →  confirmation modal  →  GET the
 * APK from /mobile/app/download/ (the URL comes back from the server, so it
 * always points at the machine this browser is talking to).
 */
(function () {
    'use strict';

    var INFO_URL = '/mobile/app/info/';
    var btn = null;
    var cachedInfo = null;

    function api(path) {
        return fetch(path, {
            headers: { 'X-Requested-With': 'XMLHttpRequest' },
            credentials: 'same-origin',
            cache: 'no-store'
        }).then(function (res) {
            if (!res.ok) throw new Error('HTTP ' + res.status);
            return res.json();
        });
    }

    function esc(value) {
        return String(value == null ? '' : value)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function toast(message, kind) {
        var el = document.createElement('div');
        var bg = kind === 'error' ? '#b91c1c' : '#0f172a';
        el.textContent = message;
        el.style.cssText = [
            'position:fixed', 'top:18px', 'right:18px', 'z-index:100000',
            'background:' + bg, 'color:#fff', 'padding:11px 16px',
            'border-radius:10px', 'font-size:13px', 'line-height:1.45',
            'max-width:min(380px,86vw)', 'box-shadow:0 10px 30px rgba(0,0,0,.28)',
            'opacity:0', 'transform:translateY(-8px)',
            'transition:opacity .18s ease,transform .18s ease'
        ].join(';');
        document.body.appendChild(el);
        requestAnimationFrame(function () {
            el.style.opacity = '1';
            el.style.transform = 'translateY(0)';
        });
        setTimeout(function () {
            el.style.opacity = '0';
            el.style.transform = 'translateY(-8px)';
            setTimeout(function () { el.remove(); }, 220);
        }, 3200);
    }

    function copyText(text) {
        if (navigator.clipboard && navigator.clipboard.writeText) {
            return navigator.clipboard.writeText(text).catch(function () { legacyCopy(text); });
        }
        legacyCopy(text);
        return Promise.resolve();
    }

    function legacyCopy(text) {
        var tmp = document.createElement('textarea');
        tmp.value = text;
        tmp.style.position = 'fixed';
        tmp.style.opacity = '0';
        document.body.appendChild(tmp);
        tmp.select();
        try { document.execCommand('copy'); } catch (e) { /* ignore */ }
        tmp.remove();
    }

    function row(label, value, mono) {
        return (
            '<div style="display:flex;gap:10px;align-items:baseline;padding:7px 0;border-bottom:1px solid var(--border-color,#e2e8f0)">' +
            '<span style="flex:0 0 118px;font-size:12px;color:var(--text-muted,#64748b)">' + esc(label) + '</span>' +
            '<span style="flex:1;font-size:13px;font-weight:600;color:var(--text-main,#0f172a);word-break:break-all;' +
            (mono ? 'font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-weight:500' : '') + '">' +
            esc(value) + '</span></div>'
        );
    }

    function buildModal(info) {
        var overlay = document.createElement('div');
        overlay.id = 'mobileAppOverlay';
        overlay.style.cssText = [
            'position:fixed', 'inset:0', 'z-index:99999',
            'background:rgba(15,23,42,.55)', 'backdrop-filter:blur(2px)',
            'display:flex', 'align-items:center', 'justify-content:center',
            'padding:16px'
        ].join(';');

        var published = info.published;
        var canDownload = published && info.enabled;

        var details = row('App', info.app_name + (info.version ? '  v' + info.version : ''));
        if (published) {
            details += row('Size', info.size_text || '—');
            if (info.updated_at) details += row('Published', info.updated_at.replace('T', ' '));
        }
        details += row(
            'Opens',
            info.server_url || info.detected_url || '—',
            true
        );

        var inApp = !!(window.AndroidPOS && window.AndroidPOS.isApp);

        var bodyNote = canDownload
            ? 'The app opens <strong>' + esc(info.server_url) + '</strong> and remembers it. ' +
              'If this machine’s address changes, update it in Settings → Mobile App, then tap the gear inside the app.'
            : (info.enabled
                ? 'No APK has been published yet. Upload it, or point at its path, in <strong>Settings → Mobile App</strong>.'
                : 'The mobile app is turned off. Enable it in <strong>Settings → Mobile App</strong>.');

        overlay.innerHTML =
            '<div role="dialog" aria-modal="true" aria-labelledby="mobileAppTitle" style="' +
                'width:min(460px,100%);background:var(--bg-surface,#fff);color:var(--text-main,#0f172a);' +
                'border-radius:16px;box-shadow:0 24px 70px rgba(0,0,0,.35);overflow:hidden;' +
                'border:1px solid var(--border-color,#e2e8f0)">' +
                '<div style="display:flex;gap:12px;align-items:center;padding:18px 20px 12px">' +
                    '<div style="width:42px;height:42px;border-radius:12px;display:flex;align-items:center;justify-content:center;' +
                        'background:rgba(var(--color-primary-rgb,37,99,235),.12);color:var(--color-primary,#2563eb);font-size:19px">' +
                        '<i class="fa-solid fa-mobile-screen-button"></i></div>' +
                    '<div style="flex:1;min-width:0">' +
                        '<div id="mobileAppTitle" style="font-size:15px;font-weight:700">Download the Android app</div>' +
                        '<div style="font-size:12px;color:var(--text-muted,#64748b);margin-top:2px">' +
                            'Install this once on the phone or tablet</div>' +
                    '</div>' +
                '</div>' +
                '<div style="padding:0 20px 4px">' + details + '</div>' +
                '<p style="margin:12px 20px 0;font-size:12px;line-height:1.6;color:var(--text-muted,#64748b)">' +
                    bodyNote + '</p>' +
                '<div style="display:flex;gap:10px;justify-content:flex-end;padding:16px 20px 18px;flex-wrap:wrap">' +
                    (inApp ? '<button type="button" data-act="server" style="' +
                        'border:1px solid var(--border-color,#cbd5e1);background:transparent;color:var(--text-main,#0f172a);' +
                        'padding:9px 14px;border-radius:9px;font-size:13px;font-weight:600;cursor:pointer">' +
                        '<i class="fa-solid fa-plug"></i> Change server on this device</button>' : '') +
                    (canDownload ? '<button type="button" data-act="copy" style="' +
                        'border:1px solid var(--border-color,#cbd5e1);background:transparent;color:var(--text-main,#0f172a);' +
                        'padding:9px 14px;border-radius:9px;font-size:13px;font-weight:600;cursor:pointer">' +
                        '<i class="fa-regular fa-copy"></i> Copy server link</button>' : '') +
                    '<button type="button" data-act="cancel" style="' +
                        'border:1px solid var(--border-color,#cbd5e1);background:transparent;color:var(--text-main,#0f172a);' +
                        'padding:9px 16px;border-radius:9px;font-size:13px;font-weight:600;cursor:pointer">Cancel</button>' +
                    (canDownload ? '<button type="button" data-act="download" style="' +
                        'border:0;background:var(--color-primary,#2563eb);color:#fff;padding:9px 18px;border-radius:9px;' +
                        'font-size:13px;font-weight:700;cursor:pointer">' +
                        '<i class="fa-solid fa-download"></i> Download APK</button>' : '') +
                '</div>' +
            '</div>';

        overlay.addEventListener('click', function (event) {
            if (event.target === overlay) close();
        });

        overlay.querySelectorAll('button[data-act]').forEach(function (button) {
            button.addEventListener('click', function () {
                var act = button.dataset.act;
                if (act === 'cancel') { close(); return; }
                if (act === 'server') {
                    close();
                    if (window.AndroidPOS && window.AndroidPOS.changeServer) {
                        window.AndroidPOS.changeServer();
                    }
                    return;
                }
                if (act === 'copy') {
                    copyText(info.server_url).then(function () {
                        toast('Server link copied — paste it in the app’s setup screen');
                    });
                    return;
                }
                if (act === 'download') startDownload(info, button);
            });
        });

        document.addEventListener('keydown', onKey);
        document.body.appendChild(overlay);
        return overlay;
    }

    function onKey(event) {
        if (event.key === 'Escape') close();
    }

    function close() {
        var overlay = document.getElementById('mobileAppOverlay');
        if (overlay) overlay.remove();
        document.removeEventListener('keydown', onKey);
    }

    function startDownload(info, button) {
        if (!info.download_url) {
            toast('The APK is not published yet', 'error');
            return;
        }
        button.disabled = true;
        button.innerHTML = '<i class="fa-solid fa-circle-notch fa-spin"></i> Starting…';

        var link = document.createElement('a');
        link.href = info.download_url;
        link.setAttribute('download', '');
        link.rel = 'noopener';
        document.body.appendChild(link);
        link.click();
        link.remove();

        close();
        toast('Downloading ' + (info.app_name || 'the app') +
              (info.size_text ? ' (' + info.size_text + ')' : '') +
              ' — allow installs from this source when the phone asks');
    }

    function open() {
        if (btn) btn.disabled = true;
        var request = cachedInfo ? Promise.resolve(cachedInfo) : api(INFO_URL);
        request.then(function (info) {
            cachedInfo = info;
            buildModal(info);
        }).catch(function () {
            toast('Could not reach the server for app details', 'error');
        }).then(function () {
            if (btn) btn.disabled = false;
        });
    }

    function syncButtonVisibility() {
        if (!btn) return;
        api(INFO_URL).then(function (info) {
            cachedInfo = info;
            var show = info.enabled && info.show_button;
            btn.style.display = show ? '' : 'none';
            if (show) {
                btn.title = info.published
                    ? 'Get the Android app (' + info.app_name + (info.version ? ' v' + info.version : '') + ')'
                    : 'Get the Android app';
            }
        }).catch(function () { /* leave the button as it is */ });
    }

    document.addEventListener('DOMContentLoaded', function () {
        btn = document.getElementById('mobileAppBtn');
        if (!btn) return;
        btn.addEventListener('click', open);
        syncButtonVisibility();
    });

    window.MobileApp = { open: open, refresh: function () { cachedInfo = null; syncButtonVisibility(); } };
})();
