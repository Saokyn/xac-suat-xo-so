# -*- coding: utf-8 -*-
"""Cập nhật PHẦN MỀM trong ứng dụng (tách khỏi xsxs.updater — cập nhật dữ liệu xổ số).

Manifest JSON trên Google Drive:
    {"version": "1.0", "url": "gdrive:<ID>" hoặc https://…/XacSuatXoSo-Setup-x.y.exe
     (hoặc .zip chứa bộ cài), "sha256": "<64 hex>", "notes": "Nội dung thay đổi…"}

Từ 1.1, manifest có thể thêm runtime_version và patch:{url, sha256, min_runtime}.
Nếu runtime đã cài khớp min_runtime thì tải gói vá nhỏ (app/xsxs.zip), kiểm SHA-256,
đổi file nguyên tử (giữ bản sao .bak, hoàn tác nếu lỗi) rồi mở lại app. Nếu không khớp,
tải bộ cài đầy đủ như cũ. Tệp lớn nên dùng URL GitHub Release (Drive có thể trả HTML quét virus).

Quy trình: tải manifest → so sánh phiên bản → chọn vá nhỏ hoặc bộ cài → tải vào thư mục tạm
→ kiểm SHA-256 → .bat phụ chờ app thoát → (vá: đổi app/xsxs.zip; đầy đủ: Inno /VERYSILENT
/RELAUNCH vào %LOCALAPPDATA%\\Programs\\XSXS, giữ dữ liệu người dùng) → mở lại, .bat tự xoá.

Chỉ cài được khi chạy từ bản đã đóng gói (.exe). Khi chạy từ mã nguồn, chỉ kiểm tra và báo, không thay tệp.
"""
import os, re, sys, json, html, hashlib, shutil, tempfile, zipfile, subprocess, time, urllib.request, urllib.parse, urllib.error, http.cookiejar
import ssl, logging
from xsxs import VERSION

class UpdateError(Exception): pass

# ---- thay cho module net của Chuyển Ebook (gọn) ----
class _Net:
    _log = None
    @staticmethod
    def app_dir():
        if sys.platform == 'win32':
            base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
        else:
            base = os.environ.get('XDG_DATA_HOME') or os.path.join(os.path.expanduser('~'), '.local', 'share')
        d = os.path.join(base, 'XSXS'); os.makedirs(d, exist_ok=True); return d
    @classmethod
    def logger(c):
        if c._log is None:
            c._log = logging.getLogger('XSXS'); c._log.setLevel(logging.INFO)
            try:
                h = logging.FileHandler(os.path.join(c.app_dir(), 'log.txt'), encoding='utf-8')
                h.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s')); c._log.addHandler(h)
            except Exception: pass
        return c._log
    @staticmethod
    def ssl_context(): return ssl.create_default_context()   # Windows: dùng kho chứng chỉ hệ thống
    @staticmethod
    def describe(e, url):
        if isinstance(e, urllib.error.HTTPError): return UpdateError('Máy chủ báo lỗi HTTP %s khi tải %s' % (e.code, url))
        if isinstance(e, urllib.error.URLError): return UpdateError('Không kết nối được (%s). Kiểm tra mạng.\n%s' % (e.reason, url))
        return UpdateError('%s: %s' % (type(e).__name__, e))
net = _Net

# ---------------- Google Drive ----------------
DEFAULT_MANIFEST_URL = 'gdrive:1lOXhJRwbPDvoummz8du1jR7krce-HET7'
FALLBACK_MANIFEST_URL = 'https://github.com/Saokyn/xac-suat-xo-so/releases/latest/download/latest.json'
DRIVE_HOSTS = ('drive.google.com', 'docs.google.com', 'drive.usercontent.google.com')
GDRIVE_DIRECT = 'https://drive.google.com/uc?export=download&id={id}'
_b = os.environ.get('XSXS_GDRIVE_BASE', '')   # chỉ để kiểm thử với máy chủ giả trên máy (127.0.0.1/localhost)
if re.match(r'^http://(127\.0\.0\.1|localhost)(:\d+)?/?', _b): GDRIVE_DIRECT = _b.rstrip('/') + '/uc?export=download&id={id}'
_ID = r'[A-Za-z0-9_-]{10,}'

def gdrive_id(url):
    """Lấy ID tệp từ 'gdrive:ID' hoặc link Drive (/file/d/ID/view, open?id=, uc?id=, usercontent download?id=)."""
    u = (url or '').strip()
    m = re.fullmatch(r'gdrive:(%s)' % _ID, u)
    if m: return m.group(1)
    p = urllib.parse.urlsplit(u)
    if (p.hostname or '').lower() not in DRIVE_HOSTS: return None
    m = re.search(r'/file/(?:u/\d+/)?d/(%s)' % _ID, p.path)
    if m: return m.group(1)
    ids = urllib.parse.parse_qs(p.query).get('id')
    if ids and re.fullmatch(_ID, ids[0]): return ids[0]
    return None

def direct_url(url):
    """Đổi link Google Drive bất kỳ thành link tải trực tiếp; địa chỉ khác giữ nguyên."""
    i = gdrive_id(url)
    return GDRIVE_DIRECT.format(id=i) if i else (url or '').strip()

def _new_opener():
    # mỗi lần tải dùng một kho cookie riêng (Drive có thể đặt cookie xác nhận tải)
    return urllib.request.build_opener(urllib.request.ProxyHandler(urllib.request.getproxies()),
                                       urllib.request.HTTPSHandler(context=net.ssl_context()),
                                       urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def _drive_confirm_url(page, base):
    """Trang 'Google Drive can't scan this file for viruses': lấy form (id, export, confirm, uuid…) hoặc link confirm= kiểu cũ."""
    for fm in re.finditer(r'<form\b([^>]*)>(.*?)</form>', page, re.S | re.I):
        attrs, inner = fm.group(1), fm.group(2)
        act = re.search(r'action\s*=\s*["\']([^"\']+)', attrs, re.I)
        if not act or not ('download-form' in attrs or '/download' in act.group(1) or '/uc' in act.group(1)): continue
        params = []
        for inp in re.finditer(r'<input\b[^>]*>', inner, re.I):
            t = inp.group(0)
            n = re.search(r'name\s*=\s*["\']([^"\']*)', t, re.I); v = re.search(r'value\s*=\s*["\']([^"\']*)', t, re.I)
            if n and re.search(r'type\s*=\s*["\']?hidden', t, re.I): params.append((html.unescape(n.group(1)), html.unescape(v.group(1) if v else '')))
        if params:
            u = urllib.parse.urljoin(base, html.unescape(act.group(1)))
            return u + ('&' if '?' in u else '?') + urllib.parse.urlencode(params)
    m = re.search(r'href\s*=\s*["\']([^"\']*confirm=[^"\']+)', page, re.I)
    if m: return urllib.parse.urljoin(base, html.unescape(m.group(1)))
    return None

MSG_PRIVATE = ('File chưa được chia sẻ công khai trên Google Drive (Google yêu cầu đăng nhập).\n'
               'Người phát hành cần đặt quyền chia sẻ tệp là “Bất kỳ ai có đường liên kết” (Anyone with the link).')
def _html_error(page, final, url):
    low = (page or '')[:300000].lower(); fin = (final or '').lower()
    if 'accounts.google.com' in fin or 'servicelogin' in low or 'accounts.google.com/v3/signin' in low or 'need access' in low or 'request access' in low:
        return UpdateError(MSG_PRIVATE)
    if 'too many users have viewed or downloaded' in low or 'quota' in low:
        return UpdateError('Google Drive tạm khoá việc tải tệp này vì có quá nhiều lượt tải (vượt hạn mức). Hãy thử lại sau (thường trong 24 giờ) hoặc dùng “Cập nhật từ file”.')
    if 'not found' in low or 'does not exist' in low or 'không tồn tại' in low or 'error 404' in low:
        return UpdateError('Không tìm thấy tệp trên Google Drive (sai ID hoặc tệp đã bị xoá).')
    return UpdateError('Máy chủ trả về một trang web thay vì tệp cần tải – có thể File chưa được chia sẻ công khai hoặc địa chỉ sai.\nĐịa chỉ: %s' % url)

def _open(url, accept='*/*', timeout=60, opener=None):
    """Mở URL (tự theo chuyển hướng sang drive.usercontent.google.com, vượt trang cảnh báo virus của Drive).
    Trả về response chưa đọc mà KHÔNG phải trang HTML; nếu chỉ nhận được HTML thì ném UpdateError tiếng Việt."""
    opener = opener or _new_opener(); seen = set()
    for hop in range(5):
        seen.add(url)
        req = urllib.request.Request(url, headers={'User-Agent': 'XSXS/' + VERSION, 'Accept': accept, 'Cache-Control': 'no-cache'})
        try:
            r = opener.open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            try: body = e.read(300000).decode('utf-8', 'replace')
            except Exception: body = ''
            drive = gdrive_id(url) or (urllib.parse.urlsplit(e.geturl() or url).hostname or '') in DRIVE_HOSTS or url.startswith(GDRIVE_DIRECT.split('{')[0])
            net.logger().error('Cập nhật: HTTP %s %s', e.code, e.geturl() or url)
            if e.code == 404 and drive: raise UpdateError('Không tìm thấy tệp trên Google Drive (sai ID hoặc tệp đã bị xoá).')
            if e.code in (401, 403) and drive:
                err = _html_error(body, e.geturl(), url)
                raise err if 'hạn mức' in str(err) else UpdateError(MSG_PRIVATE)
            if '<html' in body.lower() and drive: raise _html_error(body, e.geturl(), url)
            raise net.describe(e, url)
        except UpdateError: raise
        except Exception as e:
            raise net.describe(e, url)
        ctype = (r.headers.get('Content-Type') or '').lower()
        if 'text/html' not in ctype:
            net.logger().debug('Cập nhật: %s -> %s (%s)', url, r.geturl(), ctype)
            return r
        final = r.geturl()
        try: page = r.read(3_000_000).decode('utf-8', 'replace')
        finally: r.close()
        nxt = _drive_confirm_url(page, final)
        net.logger().info('Cập nhật: %s trả về HTML (%s); xác nhận tải: %s', url, final, nxt)
        if nxt and nxt not in seen: url = nxt; continue
        raise _html_error(page, final, url)
    raise UpdateError('Google Drive chuyển hướng quá nhiều lần – không tải được tệp.')


def parse_version(v):
    nums = re.findall(r'\d+', str(v or ''))
    if not nums: raise UpdateError('Số phiên bản không hợp lệ: %r' % v)
    t = [int(x) for x in nums[:4]]
    while len(t) > 1 and t[-1] == 0: t.pop()
    return tuple(t)

def is_newer(remote, local=VERSION):
    return parse_version(remote) > parse_version(local)


def _parse_patch(p, base=None):
    """Trường tuỳ chọn patch:{url, sha256, min_runtime, size}. Thiếu hoặc rỗng → None."""
    if not p:
        return None
    if not isinstance(p, dict):
        raise UpdateError('Trường patch phải là một đối tượng JSON.')
    url = str(p.get('url') or '').strip()
    sha = str(p.get('sha256') or '').strip().lower()
    if not url and not sha:
        return None
    if not url or not sha:
        raise UpdateError('Trường patch cần đủ "url" và "sha256".')
    if not re.fullmatch(r'[0-9a-f]{64}', sha):
        raise UpdateError('patch.sha256 phải gồm đúng 64 ký tự hex.')
    if gdrive_id(url):
        url = direct_url(url)
    elif base:
        url = urllib.parse.urljoin(base, url)
    if not url.lower().startswith(('http://', 'https://')):
        raise UpdateError('patch.url phải là địa chỉ http(s).')
    min_rt = str(p.get('min_runtime') or '').strip() or None
    size = p.get('size') if p.get('size') is not None else p.get('bytes')
    try:
        size = int(size) if size is not None else None
    except (TypeError, ValueError):
        size = None
    return dict(url=url, sha256=sha, min_runtime=min_rt, size=size)

def validate_manifest(d, base=None):
    if not isinstance(d, dict): raise UpdateError('Manifest phải là một đối tượng JSON.')
    for k in ('version', 'url', 'sha256'):
        if not str(d.get(k) or '').strip(): raise UpdateError('Manifest thiếu trường "%s".' % k)
    parse_version(d['version'])
    sha = str(d['sha256']).strip().lower()
    if not re.fullmatch(r'[0-9a-f]{64}', sha): raise UpdateError('Trường sha256 phải gồm đúng 64 ký tự hex.')
    url = str(d['url']).strip()
    if gdrive_id(url): url = direct_url(url)   # gdrive:ID hoặc link Google Drive bất kỳ
    elif base: url = urllib.parse.urljoin(base, url)   # cho phép đường dẫn tương đối so với manifest
    if not url.lower().startswith(('http://', 'https://')): raise UpdateError('Trường url phải là địa chỉ http(s).')
    notes = d.get('notes') or ''
    if isinstance(notes, list): notes = '\n'.join('• %s' % x for x in notes)
    patch = _parse_patch(d.get('patch'), base=base)
    rt = str(d.get('runtime_version') or '').strip() or None
    return dict(version=str(d['version']).strip(), url=url, sha256=sha, notes=str(notes).strip(),
                runtime_version=rt, patch=patch)

def _fetch_one_manifest(url, timeout):
    url = direct_url(url)
    r = _open(url, 'application/json, */*', timeout)
    try: body = r.read(2_000_000); final = r.geturl()
    finally: r.close()
    if body.lstrip()[:1] == b'<': raise _html_error(body.decode('utf-8', 'replace'), final, url)
    try: d = json.loads(body.decode('utf-8-sig'))
    except Exception as ex: raise UpdateError('Manifest không phải JSON hợp lệ: %s' % ex)
    return validate_manifest(d, base=url)

def fetch_manifest(url, timeout=20, fallback=None):
    url = (url or '').strip()
    if not url:
        raise UpdateError('Chưa cấu hình địa chỉ manifest cập nhật (Cài đặt → Kiểm tra cập nhật).')
    last = None
    tried = []
    for candidate in (url, fallback):
        if not candidate or candidate in tried:
            continue
        tried.append(candidate)
        try:
            return _fetch_one_manifest(candidate, timeout)
        except Exception as ex:
            last = ex
            net.logger().warning('Không đọc được manifest từ %s: %s', candidate, ex)
    if last:
        raise last
    raise UpdateError('Chưa cấu hình địa chỉ manifest cập nhật.')

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()

def work_dir():
    d = os.path.join(tempfile.gettempdir(), 'XSXS_update'); os.makedirs(d, exist_ok=True); return d

class Cancelled(Exception): pass

def download(url, dest, progress=None, cancel=None, timeout=60):
    """Tải theo khối, gọi progress(done, total). Trả về đường dẫn tệp."""
    url = direct_url(url); tmp = dest + '.part'
    try:
        with _open(url, 'application/octet-stream, */*', timeout) as r, open(tmp, 'wb') as f:
            total = int(r.headers.get('Content-Length') or 0); done = 0
            while True:
                if cancel is not None and cancel.is_set(): raise Cancelled()
                b = r.read(256 * 1024)
                if not b: break
                f.write(b); done += len(b)
                if progress: progress(done, total)
        if total and done != total: raise UpdateError('Tải chưa đủ (%d/%d byte).' % (done, total))
        with open(tmp, 'rb') as f: head = f.read(4096)
        if head.lstrip()[:1] == b'<':   # máy chủ không báo text/html nhưng vẫn là trang web
            with open(tmp, 'rb') as f: raise _html_error(f.read(300000).decode('utf-8', 'replace'), url, url)
    except (Cancelled, UpdateError):
        _rm(tmp); raise
    except Exception as e:
        _rm(tmp); ne = net.describe(e, url); net.logger().error('Tải cập nhật lỗi %s: %s', url, ne); raise ne
    os.replace(tmp, dest); return dest

def _rm(p):
    try: os.remove(p)
    except OSError: pass

def _is_exe(path):
    try:
        with open(path, 'rb') as f: return f.read(2) == b'MZ'
    except OSError: return False

def extract_setup(path, outdir=None):
    """path: XacSuatXoSo-Setup-*.exe hoặc .zip chứa nó. Trả về đường dẫn bộ cài trong thư mục tạm."""
    outdir = outdir or work_dir(); dst = os.path.join(outdir, 'XacSuatXoSo-Setup.new.exe')
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith('.exe') and not n.endswith('/')]
            if not names: raise UpdateError('Tệp zip không chứa bộ cài .exe nào.')
            pick = sorted(names, key=lambda n: ('setup' not in os.path.basename(n).lower(), len(n)))[0]
            with z.open(pick) as s, open(dst, 'wb') as out: shutil.copyfileobj(s, out)
    elif _is_exe(path):
        if os.path.abspath(path) != os.path.abspath(dst): shutil.copyfile(path, dst)
    else: raise UpdateError('Tệp không phải .exe hoặc .zip hợp lệ.')
    if not _is_exe(dst): raise UpdateError('Tệp giải nén ra không phải chương trình Windows (.exe).')
    if os.path.getsize(dst) < 1_000_000: raise UpdateError('Bộ cài quá nhỏ (%d byte) – có vẻ không phải Xác Suất Xổ Số.' % os.path.getsize(dst))
    return dst

APP_ID = '{C1E5E179-F794-475E-A82D-F56C4F32BA2D}'   # AppId bộ cài Inno Setup (installer/XSXS.iss)
UNINST_KEY = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\%s_is1' % APP_ID
def current_exe():
    return os.path.abspath(sys.executable) if getattr(sys, 'frozen', False) else None

def is_frozen():
    return bool(getattr(sys, 'frozen', False))

APP_ROOT = os.path.dirname(current_exe()) if current_exe() else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def install_info():
    """Bản cài bằng bộ cài (per-user)? → dict(location, version) hoặc None (bản portable)."""
    if sys.platform != 'win32': return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINST_KEY) as k:
            loc = winreg.QueryValueEx(k, 'InstallLocation')[0]
            try: ver = winreg.QueryValueEx(k, 'DisplayVersion')[0]
            except OSError: ver = ''
        if os.path.normcase(os.path.abspath(loc)).rstrip('\\/') == os.path.normcase(APP_ROOT).rstrip('\\/'):
            return {'location': loc, 'version': ver}
    except OSError: pass
    return None

_mutex = None
def hold_mutex():
    """Mutex để bộ cài (AppMutex=XSXSAppMutex) biết ứng dụng đang chạy."""
    global _mutex
    if sys.platform == 'win32' and _mutex is None:
        try:
            import ctypes; _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, 'XSXSAppMutex')
        except Exception: pass

BAT = r'''@echo off
setlocal EnableExtensions
rem XSXS - tro giup cap nhat: cho ung dung thoat roi chay bo cai im lang.
set /a N=0
:wait
set /a N+=1
ping -n 2 127.0.0.1 >nul
set BUSY=0
for %%P in (%XSXS_PIDS%) do (
  tasklist /FI "PID eq %%P" 2>nul | find " %%P " >nul && set BUSY=1
)
if "%BUSY%"=="1" if %N% LSS 60 goto wait
"%XSXS_SETUP%" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /CLOSEAPPLICATIONS %XSXS_DIR% %XSXS_RELAUNCH% /LOG="%XSXS_SETUPLOG%"
if errorlevel 1 ( echo FAIL %errorlevel%>"%XSXS_STATUS%" ) else ( echo OK>"%XSXS_STATUS%" & del /f /q "%XSXS_SETUP%" >nul 2>&1 )
(goto) 2>nul & del /f /q "%~f0"
'''

def status_file(): return os.path.join(work_dir(), 'last_update.txt')
def pending_file(): return os.path.join(work_dir(), 'pending.json')

def launch_setup(setup, restart=True, expect_version=''):
    """Ghi và chạy .bat phụ; gọi xong ứng dụng phải thoát ngay."""
    if not is_frozen(): raise UpdateError('Chỉ cập nhật được khi chạy từ tệp XSXS.exe (bản đã cài). Đang chạy từ mã nguồn.')
    if sys.platform != 'win32': raise UpdateError('Trình cập nhật chỉ chạy trên Windows.')
    d = work_dir(); bat = os.path.join(d, 'xsxs_update_%d.bat' % os.getpid())
    with open(bat, 'w', encoding='ascii', newline='\r\n') as f: f.write(BAT)
    _rm(status_file())
    with open(pending_file(), 'w', encoding='utf-8') as f: json.dump({'version': expect_version, 'from': VERSION, 'time': time.time()}, f)
    info = install_info()
    pids = [os.getpid()]
    try:
        pp = os.getppid()
        if pp and pp != os.getpid():
            pids.append(pp)
    except Exception:
        pass
    env = dict(os.environ, XSXS_SETUP=setup, XSXS_PIDS=' '.join(map(str, pids)), XSXS_STATUS=status_file(),
               XSXS_SETUPLOG=os.path.join(d, 'setup_log.txt'),
               XSXS_DIR=('/DIR="%s"' % info['location']) if info else '', XSXS_RELAUNCH='/RELAUNCH' if restart else '')
    for k in [k for k in env if k.upper().startswith(('_MEI', '_PYI')) or k.upper() in ('TCL_LIBRARY', 'TK_LIBRARY', 'SSL_CERT_FILE')]:
        env.pop(k, None)
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    subprocess.Popen(['cmd.exe', '/c', bat], env=env, creationflags=0x08000000 | 0x00000200, close_fds=True, cwd=d)
    net.logger().info('Cập nhật: chạy %s (setup=%s, cài đè=%s)', bat, setup, info)
    return bat

def take_result():
    st = exp = ''
    try:
        with open(status_file(), encoding='ascii', errors='replace') as f: st = f.read().strip()
    except OSError: pass
    try:
        with open(pending_file(), encoding='utf-8') as f: exp = json.load(f).get('version', '')
    except Exception: pass
    if st or exp: _rm(status_file()); _rm(pending_file())
    return st, exp


def format_bytes(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "?"
    if n < 1024:
        return "%d byte" % n
    if n < 1024 * 1024:
        return ("%0.1f KB" % (n / 1024.0)).replace(".", ",")
    return ("%0.1f MB" % (n / (1024.0 * 1024.0))).replace(".", ",")


def can_use_patch(m, installed_runtime=None):
    """True khi runtime đã cài khớp (hoặc mới hơn) min_runtime của gói vá."""
    patch = m.get("patch") if isinstance(m, dict) else None
    if not patch or not patch.get("url") or not patch.get("sha256"):
        return False
    if installed_runtime is None:
        try:
            from xsxs.paths import read_runtime_version
            installed_runtime = read_runtime_version()
        except Exception:
            return False
    min_rt = patch.get("min_runtime") or m.get("runtime_version")
    if not installed_runtime or not min_rt:
        return False
    try:
        return parse_version(installed_runtime) >= parse_version(min_rt)
    except UpdateError:
        return False


def choose_update_plan(m, installed_runtime=None):
    """Chọn vá nhỏ hoặc bộ cài đầy đủ. 1.0 client không gọi hàm này — chúng chỉ dùng url/sha256."""
    if can_use_patch(m, installed_runtime):
        ptc = m["patch"]
        return dict(
            mode="patch",
            url=ptc["url"],
            sha256=ptc["sha256"],
            size=ptc.get("size"),
            version=m["version"],
            notes=m.get("notes") or "",
            manifest=m,
        )
    return dict(
        mode="installer",
        url=m["url"],
        sha256=m["sha256"],
        size=None,
        version=m["version"],
        notes=m.get("notes") or "",
        manifest=m,
    )


def _safe_members(zf):
    names = []
    for info in zf.infolist():
        name = info.filename.replace("\\", "/")
        if name.endswith("/"):
            continue
        if name.startswith("/") or ".." in name.split("/"):
            raise UpdateError("Gói vá chứa đường dẫn không hợp lệ: %s" % info.filename)
        names.append(info)
    return names


def extract_app_zip(path, outdir=None):
    """Lấy app/xsxs.zip (hoặc xsxs.zip) từ gói vá. Trả về đường dẫn file tạm."""
    outdir = outdir or work_dir()
    os.makedirs(outdir, exist_ok=True)
    dst = os.path.join(outdir, "xsxs.zip.new")
    if not zipfile.is_zipfile(path):
        # có thể chính path đã là xsxs.zip (không bọc)
        with open(path, "rb") as f:
            head = f.read(4)
        if head[:2] == b"PK":
            shutil.copyfile(path, dst)
            return dst
        raise UpdateError("Gói vá không phải tệp zip hợp lệ.")
    with zipfile.ZipFile(path) as z:
        names = [i.filename.replace("\\", "/") for i in _safe_members(z)]
        cand = [n for n in names if n.lower().endswith("app/xsxs.zip") or n.lower() == "xsxs.zip" or n.lower().endswith("/xsxs.zip")]
        # cũng chấp nhận zip chính là gói xsxs (có xsxs/__init__.py)
        if not cand:
            if any(n.startswith("xsxs/") and n.endswith(".py") for n in names):
                shutil.copyfile(path, dst)
                return dst
            raise UpdateError("Gói vá không chứa app/xsxs.zip.")
        pick = sorted(cand, key=lambda n: (0 if n.lower().endswith("app/xsxs.zip") else 1, len(n)))[0]
        with z.open(pick) as s, open(dst, "wb") as out:
            shutil.copyfileobj(s, out)
    if not zipfile.is_zipfile(dst):
        _rm(dst)
        raise UpdateError("app/xsxs.zip trong gói vá không phải zip hợp lệ.")
    # không đóng gói ảnh chụp / nghiên cứu
    with zipfile.ZipFile(dst) as z:
        for n in z.namelist():
            low = n.lower()
            if "screenshot" in low or "/research" in low or low.startswith("research"):
                raise UpdateError("Gói vá chứa tệp không thuộc ứng dụng (%s)." % n)
    return dst


def is_patch_package(path):
    if not zipfile.is_zipfile(path):
        return False
    with zipfile.ZipFile(path) as z:
        names = [n.replace("\\", "/").lower() for n in z.namelist()]
    if any(n.endswith("app/xsxs.zip") or n == "xsxs.zip" or n.endswith("/xsxs.zip") for n in names):
        return True
    if any(n.startswith("xsxs/") and n.endswith(".py") for n in names) and not any(n.endswith(".exe") for n in names):
        return True
    return False


def apply_patch(new_app_zip, dest_root=None):
    """Đổi app/xsxs.zip nguyên tử. Giữ bản .bak; hoàn tác nếu lỗi. Chạy được cả trên Linux (mô phỏng)."""
    dest_root = dest_root or APP_ROOT
    appdir = os.path.join(dest_root, "app")
    os.makedirs(appdir, exist_ok=True)
    dest = os.path.join(appdir, "xsxs.zip")
    bak = os.path.join(appdir, "xsxs.zip.bak")
    tmp = dest + ".new"
    if not zipfile.is_zipfile(new_app_zip):
        raise UpdateError("Tệp vá không phải zip hợp lệ.")
    shutil.copyfile(new_app_zip, tmp)
    had = os.path.exists(dest)
    try:
        if had:
            shutil.copyfile(dest, bak)
        os.replace(tmp, dest)
    except Exception:
        try:
            if os.path.exists(bak) and had:
                shutil.copyfile(bak, dest)
        except OSError:
            pass
        _rm(tmp)
        raise
    return dest


def rollback_patch(dest_root=None):
    dest_root = dest_root or APP_ROOT
    dest = os.path.join(dest_root, "app", "xsxs.zip")
    bak = os.path.join(dest_root, "app", "xsxs.zip.bak")
    if not os.path.exists(bak):
        raise UpdateError("Không có bản sao lưu để hoàn tác.")
    shutil.copyfile(bak, dest)
    return dest


def download_plan(plan, progress=None, cancel=None):
    """Tải theo kế hoạch (vá hoặc bộ cài), kiểm SHA-256. Trả về dict(mode, path)."""
    d = work_dir()
    name = os.path.basename(urllib.parse.urlsplit(plan["url"]).path) or "update.bin"
    if not name.lower().endswith((".exe", ".zip")):
        name += ".bin"
    pth = download(plan["url"], os.path.join(d, "dl_" + name), progress, cancel)
    got = sha256_file(pth)
    if got != plan["sha256"]:
        _rm(pth)
        raise UpdateError("Mã SHA-256 không khớp – đã huỷ cập nhật (tệp có thể bị hỏng hoặc bị thay đổi).\nMong đợi: %s\nNhận được: %s" % (plan["sha256"], got))
    if plan["mode"] == "patch":
        appzip = extract_app_zip(pth, d)
        if appzip != pth:
            _rm(pth)
        return dict(mode="patch", path=appzip)
    exe = extract_setup(pth, d)
    if pth != exe:
        _rm(pth)
    return dict(mode="installer", path=exe)


# Giữ download_update(m) cho tương thích: luôn theo kế hoạch đã chọn.
def download_update(m, progress=None, cancel=None, installed_runtime=None):
    plan = choose_update_plan(m, installed_runtime=installed_runtime) if "mode" not in m else m
    # nếu gọi với manifest thô
    if "mode" not in m:
        result = download_plan(plan, progress, cancel)
        if result["mode"] == "installer":
            return result["path"]
        return result["path"]
    result = download_plan(m, progress, cancel)
    return result["path"]


BAT_PATCH = r"""@echo off
setlocal EnableExtensions
rem XSXS - ap dung goi va nho: cho ung dung thoat, doi xsxs.zip, mo lai.
set /a N=0
:wait
set /a N+=1
ping -n 2 127.0.0.1 >nul
set BUSY=0
for %%P in (%XSXS_PIDS%) do (
  tasklist /FI "PID eq %%P" 2>nul | find " %%P " >nul && set BUSY=1
)
if "%BUSY%"=="1" if %N% LSS 60 goto wait
if not exist "%XSXS_APPDIR%" mkdir "%XSXS_APPDIR%"
if exist "%XSXS_DEST%" copy /y "%XSXS_DEST%" "%XSXS_BAK%" >nul
copy /y "%XSXS_NEW%" "%XSXS_DEST%" >nul
if errorlevel 1 (
  if exist "%XSXS_BAK%" copy /y "%XSXS_BAK%" "%XSXS_DEST%" >nul
  echo FAIL %errorlevel%>"%XSXS_STATUS%"
) else (
  echo OK>"%XSXS_STATUS%"
)
if "%XSXS_RELAUNCH%"=="1" start "" "%XSXS_EXE%"
(goto) 2>nul & del /f /q "%~f0"
"""


def launch_patch(new_app_zip, restart=True, expect_version=""):
    """Ghi .bat phụ đổi xsxs.zip sau khi app thoát, rồi mở lại. Gọi xong phải thoát app."""
    if not is_frozen():
        raise UpdateError("Chỉ cập nhật được khi chạy từ tệp XSXS.exe (bản đã cài). Đang chạy từ mã nguồn.")
    if sys.platform != "win32":
        # Linux / mô phỏng: áp dụng ngay
        apply_patch(new_app_zip, APP_ROOT)
        return "applied-now"
    d = work_dir()
    # copy nguồn vào thư mục tạm bền (không xoá cùng process)
    stored = os.path.join(d, "pending_xsxs.zip")
    shutil.copyfile(new_app_zip, stored)
    bat = os.path.join(d, "xsxs_patch_%d.bat" % os.getpid())
    with open(bat, "w", encoding="ascii", newline="\r\n") as f:
        f.write(BAT_PATCH)
    _rm(status_file())
    with open(pending_file(), "w", encoding="utf-8") as f:
        json.dump({"version": expect_version, "from": VERSION, "time": time.time(), "mode": "patch"}, f)
    appdir = os.path.join(APP_ROOT, "app")
    dest = os.path.join(appdir, "xsxs.zip")
    bak = os.path.join(appdir, "xsxs.zip.bak")
    pids = [os.getpid()]
    try:
        pp = os.getppid()
        if pp and pp != os.getpid():
            pids.append(pp)
    except Exception:
        pass
    env = dict(os.environ,
               XSXS_NEW=stored,
               XSXS_DEST=dest,
               XSXS_BAK=bak,
               XSXS_APPDIR=appdir,
               XSXS_EXE=current_exe() or os.path.join(APP_ROOT, "XSXS.exe"),
               XSXS_PIDS=" ".join(map(str, pids)),
               XSXS_STATUS=status_file(),
               XSXS_RELAUNCH="1" if restart else "0")
    for k in [k for k in env if k.upper().startswith(("_MEI", "_PYI")) or k.upper() in ("TCL_LIBRARY", "TK_LIBRARY", "SSL_CERT_FILE")]:
        env.pop(k, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen(["cmd.exe", "/c", bat], env=env, creationflags=0x08000000 | 0x00000200, close_fds=True, cwd=d)
    net.logger().info("Cập nhật vá: chạy %s (new=%s, dest=%s)", bat, stored, dest)
    return bat
