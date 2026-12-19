# crb/devices.py - find running Android emulators/devices over adb (any emulator, any OS).
#
# Lists what `adb devices` already knows, then tries `adb connect` on the usual local ports of the
# common emulators (first and second instance), so emulators that do not register themselves with
# adb are found too.
import subprocess

# port -> (preset key, label)
KNOWN_PORTS = {
    5555: ('ldplayer', 'LDPlayer / BlueStacks / generic'), 5557: ('ldplayer', 'LDPlayer #2'),
    5556: ('bluestacks', 'BlueStacks'), 5565: ('bluestacks', 'BlueStacks #2'), 5575: ('bluestacks', 'BlueStacks #3'),
    21503: ('memu', 'MEmu'), 21513: ('memu', 'MEmu #2'), 21523: ('memu', 'MEmu #3'),
    62001: ('nox', 'Nox'), 62025: ('nox', 'Nox #2'),
    16384: ('mumu', 'MuMu Player 12'), 16416: ('mumu', 'MuMu Player 12 #2'), 7555: ('mumu', 'MuMu Player 6'),
}
_FLAGS = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0


def _run(args, timeout=8):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=_FLAGS)
        return r.stdout or ''
    except Exception:
        return ''


def _devices(adb_path):
    out = {}
    for line in _run([adb_path, 'devices']).splitlines()[1:]:
        parts = line.split('\t')
        if len(parts) == 2 and parts[0].strip():
            out[parts[0].strip()] = parts[1].strip()
    return out


def preset_for(serial):
    """(preset key or None, host or None, port string or None) for an adb serial."""
    serial = serial.strip()
    if serial.startswith('emulator-'):
        try:
            port = int(serial.split('-')[1]) + 1          # console port + 1 = adb port
        except ValueError:
            return None, None, None
        key = KNOWN_PORTS.get(port, ('other', ''))[0]
        return key, '127.0.0.1', str(port)
    if ':' in serial:
        host, port = serial.rsplit(':', 1)
        if port.isdigit():
            key = KNOWN_PORTS.get(int(port), ('other', ''))[0]
            return key, host, port
    return 'other', None, None                         # USB device: serial only


def scan(adb_path):
    """[(serial, description)] of every device that answers (state 'device')."""
    for port in KNOWN_PORTS:
        _run([adb_path, 'connect', f'127.0.0.1:{port}'], timeout=3)
    found = []
    for serial, state in _devices(adb_path).items():
        key, _host, port = preset_for(serial)
        label = KNOWN_PORTS.get(int(port), (key, 'emulator'))[1] if port and port.isdigit() else 'USB device'
        if state != 'device':
            label += f' ({state})'
        found.append((serial, label))
    # forget the probes that did not answer
    for serial, state in _devices(adb_path).items():
        if state == 'offline' and ':' in serial:
            _run([adb_path, 'disconnect', serial], timeout=3)
    return [f for f in found if '(offline)' not in f[1]]


# ---------------------------------------------------------------- resolution / DPI checks
# RaidNode's templates and fixed points are drawn for this screen.
EXPECTED_WIDTH, EXPECTED_HEIGHT, EXPECTED_DPI = 1600, 900, 300


def _wm_value(text, kind):
    """{'override': str, 'physical': str} from `wm size` / `wm density` output."""
    found = {}
    for line in (text or '').splitlines():
        label, sep, value = line.partition(':')
        if not sep:
            continue
        label = label.strip().lower()
        for prefix in ('override', 'physical'):
            if label == f'{prefix} {kind}':
                found[prefix] = value.strip()
    return found.get('override') or found.get('physical')


def parse_wm_output(size_out, density_out):
    """{'width', 'height', 'dpi'} from `adb shell wm size` and `wm density` output.

    An override (set by `wm size 1600x900`) wins over the physical value. Anything missing or
    unreadable is None.
    """
    width = height = dpi = None
    size = _wm_value(size_out, 'size')
    if size:
        w, sep, h = size.lower().partition('x')
        if sep and w.strip().isdigit() and h.strip().isdigit():
            width, height = int(w), int(h)
    density = _wm_value(density_out, 'density')
    if density and density.isdigit():
        dpi = int(density)
    return {'width': width, 'height': height, 'dpi': dpi}


def check_compatibility(width, height, dpi, expected_w=EXPECTED_WIDTH, expected_h=EXPECTED_HEIGHT,
                        expected_dpi=EXPECTED_DPI):
    """Human-readable warnings when the screen does not match what RaidNode expects."""
    warnings = []
    if width is not None and height is not None and (width, height) != (expected_w, expected_h):
        warnings.append(f'Screen is {width}x{height}; RaidNode expects {expected_w}x{expected_h}. '
                        f'Set the emulator resolution to {expected_w}x{expected_h} '
                        f'(or run: adb shell wm size {expected_w}x{expected_h}).')
    if dpi is not None and dpi != expected_dpi:
        warnings.append(f'Screen density is {dpi} DPI; RaidNode expects {expected_dpi} DPI. '
                        f'Set the emulator DPI to {expected_dpi} (or run: adb shell wm density {expected_dpi}).')
    return warnings


def probe_device(adb_path, serial):
    """Read one device's resolution and DPI over adb and check them. Never raises."""
    result = {'serial': serial, 'width': None, 'height': None, 'dpi': None, 'warnings': []}
    try:
        size_out = _run([adb_path, '-s', serial, 'shell', 'wm', 'size'])
        density_out = _run([adb_path, '-s', serial, 'shell', 'wm', 'density'])
        result.update(parse_wm_output(size_out, density_out))
        if result['width'] is None and result['dpi'] is None:
            result['warnings'].append(f'Could not read the screen size or DPI of {serial}; is it connected?')
        else:
            result['warnings'] += check_compatibility(result['width'], result['height'], result['dpi'])
    except Exception as e:  # diagnostics must never take the app down
        result['warnings'].append(f'Could not probe {serial}: {e}')
    return result
