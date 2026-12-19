# smart/planner.py - upgrade planning helpers used by upgrades.py.
#
#   never idle        look for a free builder / lab every few minutes instead of every 30
#   upgrade order     start the cheapest (or the most expensive) affordable upgrade on screen first
#   war-aware heroes  while a clan war is on, do not start King / Queen / Warden / Champion / Prince
#                     upgrades (an upgrading hero cannot fight)
import re

HERO_WORDS = ('king', 'queen', 'warden', 'champion', 'prince', 'duke')
WAR_BUTTON_REGION = (0, 500, 220, 660)        # home screen war button with its countdown
WINDOW_TITLE_REGION = (300, 20, 1300, 200)    # upgrade window: the building / hero name
COST_X = (1400, 1570)
NEVER_IDLE_SECONDS = 300


def _log(msg):
    print(f'[SMART] {msg}')


def _ocr(image, config='--psm 6'):
    import cv2
    import pytesseract
    big = cv2.resize(image, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    try:
        return pytesseract.image_to_string(big, config=config)
    except pytesseract.TesseractNotFoundError:     # no Tesseract (a zip install): read nothing
        return ''


def interval(cfg, default):
    """Seconds between upgrade checks."""
    return NEVER_IDLE_SECONDS if (cfg or {}).get('SMART_NEVER_IDLE') else default


# FIX (12 Dec 2026): Tesseract read the whole row (time and cost together) and got most costs wrong
# or nothing (checked on 4 saved Build menus: 6 of 34 right). The cost line is now cut out and each
# white (or red) digit is matched against samples of the game's own digits (runtime/templates/digits/
# cost, taken from Build menus with known prices): 34 of 34 right on those menus.
COST_LINE_X = (1380, 1562)                    # cost digits; the resource icon starts at ~1562
_cost_digits = {}


def _cost_samples():
    if not _cost_digits:
        import os
        import cv2
        from utils.runtime_paths import resolve_resource_path
        folder = None
        for cand in (os.path.join('templates', 'digits', 'cost'),
                     resolve_resource_path(os.path.join('templates', 'digits', 'cost'))):
            if cand and os.path.isdir(cand):
                folder = cand
                break
        if folder:
            for name in sorted(os.listdir(folder)):
                img = cv2.imread(os.path.join(folder, name), cv2.IMREAD_GRAYSCALE)
                if img is not None and name[:1].isdigit():
                    _cost_digits.setdefault(name[0], []).append(cv2.resize(img, (20, 28)))
    return _cost_digits


def _cost_glyphs(screen, card):
    import cv2
    import numpy as np
    y1, y2 = card
    h = y2 - y1
    roi = screen[y1 + h // 2 - 3:y2 - 1, COST_LINE_X[0]:COST_LINE_X[1]]
    if roi.size == 0:
        return []
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    r, g = roi[..., 2].astype(int), roi[..., 1].astype(int)
    mask = (((hsv[..., 2] > 200) & (hsv[..., 1] < 70)) | ((r > 200) & (r - g > 70))).astype(np.uint8) * 255
    mask = cv2.resize(mask, None, fx=2, fy=2, interpolation=cv2.INTER_LINEAR)
    _, mask = cv2.threshold(mask, 180, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = sorted((cv2.boundingRect(c) for c in contours), key=lambda b: b[0])
    return [mask[y:y + bh, x:x + bw] for x, y, bw, bh in boxes if bh > 14 and bw > 3]


def read_cost(screen, card):
    """Cost shown on a Build-menu row, or None when it cannot be read."""
    import cv2
    samples = _cost_samples()
    if not samples:
        return None
    text = ''
    for glyph in _cost_glyphs(screen, card):
        g = cv2.resize(glyph, (20, 28)).astype('float32')
        best, best_score = None, 0.0
        for digit, imgs in samples.items():
            for s in imgs:
                score = float(cv2.matchTemplate(g, s.astype('float32'), cv2.TM_CCOEFF_NORMED).max())
                if score > best_score:
                    best, best_score = digit, score
        if best_score < 0.6:
            return None
        text += best
    return int(text) if text else None


# TH19 (Dec 2026) Strategic Rushing priority tiers (offense -> heroes -> core/TH19 defenses ->
# storages/helper -> standard defenses/traps -> collectors -> other -> war-demoted heroes -> walls).
STRATEGIC_RUSH_OFFENSE = (
    'town hall', 'laboratory', 'hero hall', 'army camp', 'clan castle',
    'blacksmith', 'pet house', 'squad barracks', 'dark barracks', 'barracks',
    'dark spell factory', 'spell factory', 'workshop',
)
STRATEGIC_RUSH_HEROES = (
    'dragon duke', 'barbarian king', 'archer queen', 'grand warden',
    'royal champion', 'minion prince',
)
STRATEGIC_RUSH_HEAVY_DEFENSE = (
    'spiky tower', 'firecracker tower', 'builders hut', 'builder hut',
    'monolith', 'eagle artillery', 'eagle', 'scattershot', 'inferno tower',
    'inferno', 'firespitter', 'spell tower', 'multi-gear', 'multi-archer',
    'ricochet', 'x-bow',
)
STRATEGIC_RUSH_ECONOMY = (
    'helper hut', 'gold storage', 'elixir storage', 'dark elixir storage',
)
STRATEGIC_RUSH_DEFENSE = (
    'wizard tower', 'air defense', 'spring trap', 'seeking air',
    'skeleton trap', 'tornado trap', 'hidden tesla', 'tesla', 'bomb tower',
    'mortar', 'archer tower', 'cannon', 'air sweeper', 'sweeper',
    'giant bomb', 'air bomb', 'trap', 'bomb',
)
STRATEGIC_RUSH_COLLECTORS = (
    'gold mine', 'elixir collector', 'dark elixir drill',
)
STRATEGIC_RUSH_RANKS = {
    'offense': 0,
    'heroes': 1,
    'heavy_defense': 2,
    'economy': 3,
    'defense': 4,
    'collectors': 5,
    'other': 6,
    'heroes_war': 7,
    'walls': 8,
}


def strategic_rush_rank(title, war_on=False):
    """Priority bucket (0 = highest) for TH19 Strategic Rushing: offense core -> heroes (demoted
    during war) -> TH19/signature defenses -> helper/storages -> standard defenses/traps ->
    collectors -> other -> walls."""
    raw = str(title or '').strip().lower()
    if not raw:
        return STRATEGIC_RUSH_RANKS['other']
    compact = _letters(raw)
    words = set(re.findall(r'[a-z]+', raw))
    # Exclude Siege Machine "Wall Wrecker" from the walls overflow bucket.
    if compact.startswith('wall') and 'wallwrecker' not in compact:
        return STRATEGIC_RUSH_RANKS['walls']
    for group, bucket in (
        (STRATEGIC_RUSH_OFFENSE, 'offense'),
        (STRATEGIC_RUSH_HEAVY_DEFENSE, 'heavy_defense'),
        (STRATEGIC_RUSH_ECONOMY, 'economy'),
        (STRATEGIC_RUSH_DEFENSE, 'defense'),
        (STRATEGIC_RUSH_COLLECTORS, 'collectors'),
    ):
        for name in group:
            if _letters(name) in compact:
                return STRATEGIC_RUSH_RANKS[bucket]
    if (any(_letters(h) in compact for h in STRATEGIC_RUSH_HEROES)
            or any(h in words for h in HERO_WORDS)):
        return STRATEGIC_RUSH_RANKS['heroes_war' if war_on else 'heroes']
    return STRATEGIC_RUSH_RANKS['other']


def order_cards(cfg, screen, cards):
    cfg = cfg or {}
    mode = str(cfg.get('SMART_UPGRADE_ORDER', 'list'))
    if mode not in ('cheapest', 'priciest', 'strategic_rush') or len(cards) < 2:
        return cards
    cards = [tuple(c) for c in cards]
    if mode == 'strategic_rush':
        war_on = bool(cfg.get('SMART_WAR_AWARE_HEROES')) and bool(_war['active'])
        ranked = []
        for idx, card in enumerate(cards):
            title = read_title(screen, card)
            cost = read_cost(screen, card)
            rank = strategic_rush_rank(title, war_on=war_on)
            ranked.append((rank, cost if cost is not None else float('inf'), idx, card))
        ranked.sort(key=lambda item: (item[0], item[1], item[2]))
        return [item[3] for item in ranked]
    costs = {card: read_cost(screen, card) for card in cards}
    known = [c for c in cards if costs[c] is not None]
    unknown = [c for c in cards if costs[c] is None]
    known.sort(key=lambda c: costs[c], reverse=(mode == 'priciest'))
    return known + unknown


def war_active(vision, screen=None):
    """True when the home screen's war button shows a countdown (preparation or battle day)."""
    screen = vision.grab() if screen is None else screen
    x1, y1, x2, y2 = WAR_BUTTON_REGION
    text = _ocr(screen[y1:y2, x1:x2], '--psm 11').lower()
    return bool(re.search(r'\d+\s*[dhm]\b', text))


_war = {'active': False}


def note_home_screen(cfg, vision):
    """Call on the home village before the Build menu opens."""
    if (cfg or {}).get('SMART_WAR_AWARE_HEROES'):
        _war['active'] = war_active(vision)


def block_hero_upgrade(cfg, vision, window):
    """True when the open upgrade window is a hero and a war is on."""
    if not (cfg or {}).get('SMART_WAR_AWARE_HEROES') or not _war['active']:
        return False
    x1, y1, x2, y2 = WINDOW_TITLE_REGION
    title = _ocr(window[y1:y2, x1:x2]).lower()
    if any(word in title for word in HERO_WORDS):
        _log('War is on: leaving this hero upgrade for after the war')
        return True
    return False


# NEW (12 Dec 2026, GitHub issue 6: "only focus on certain heroes or certain upgrades above this amount
# of gold"). Two filters for the Buildings & Heroes tab of the Build menu:
#   AUTO_UPGRADE_ONLY      names, comma separated ("king, queen, eagle"): only rows whose name holds
#                          one of them. Names are read with Tesseract (row names read right on 25 of 25
#                          saved rows, upper/lower case aside).
#   AUTO_UPGRADE_MIN_COST  gold/elixir rows cheaper than this are left alone. Dark elixir rows (heroes,
#                          dark buildings) cost far less and are never held back by it.
FILTER_KINDS = ('builders', 'bb_builders')
TITLE_X = (1238, 1470)
_said = set()


def _say_once(key, msg):
    if key not in _said:
        _said.add(key)
        _log(msg)


def read_title(screen, card):
    import cv2
    import numpy as np
    y1, y2 = card
    h = y2 - y1
    roi = screen[y1 + 2:y1 + h // 2 + 4, TITLE_X[0]:TITLE_X[1]]
    if roi.size == 0:
        return ''
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    mask = ((hsv[..., 2] > 200) & (hsv[..., 1] < 80)).astype(np.uint8) * 255
    img = cv2.resize(255 - mask, None, fx=3, fy=3, interpolation=cv2.INTER_LINEAR)
    img = cv2.copyMakeBorder(img, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
    import pytesseract
    try:
        return pytesseract.image_to_string(img, config='--psm 7').strip()
    except pytesseract.TesseractNotFoundError:
        return ''


def _letters(text):
    return re.sub(r'[^a-z]', '', str(text).lower())


def name_matches(title, wanted):
    """True when one of the wanted names is in the row name (OCR slips like "TOoWeR" allowed)."""
    import difflib
    t = _letters(title)
    for word in wanted:
        w = _letters(word)
        if not w:
            continue
        if w in t:
            return True
        if len(w) >= 4 and len(t) >= len(w):
            for i in range(len(t) - len(w) + 1):
                if difflib.SequenceMatcher(None, w, t[i:i + len(w) + 1]).ratio() >= 0.8:
                    return True
    return False


def cost_resource(screen, card):
    """'gold', 'elixir' or 'dark' from the icon after the cost (None when unclear)."""
    y1, y2 = card
    h = y2 - y1
    roi = screen[y1 + h // 2:y2 - 2, COST_LINE_X[1]:COST_LINE_X[1] + 30].astype(int)
    if roi.size == 0:
        return None
    b, g, r = roi[..., 0], roi[..., 1], roi[..., 2]
    gold = int(((r > 180) & (g > 150) & (b < 100)).sum())
    elixir = int(((r > 150) & (b > 150) & (g < 120)).sum())
    dark = int(((r < 90) & (g < 90) & (b < 110) & (abs(r - b) < 50)).sum())
    best = max(gold, elixir, dark)
    if best < 20:
        return None
    return 'gold' if best == gold else 'elixir' if best == elixir else 'dark'


def card_allowed(cfg, kind, screen, card):
    """False when the upgrade filters leave this Build-menu row alone."""
    cfg = cfg or {}
    if kind not in FILTER_KINDS:
        return True
    wanted = [w.strip() for w in str(cfg.get('AUTO_UPGRADE_ONLY', '') or '').split(',') if w.strip()]
    excluded = [w.strip() for w in str(cfg.get('AUTO_UPGRADE_EXCLUDE', '') or '').split(',') if w.strip()]
    if wanted or excluded:
        title = read_title(screen, card)
        if not title:
            _say_once('no-title', 'Row names cannot be read (Tesseract missing?): upgrade name filter '
                                  'leaves every row alone')
            return False
        if wanted and not name_matches(title, wanted):
            return False
        if excluded and name_matches(title, excluded):
            return False
    min_cost = int(cfg.get('AUTO_UPGRADE_MIN_COST', 0) or 0)
    if min_cost > 0 and cost_resource(screen, card) != 'dark':
        cost = read_cost(screen, card)
        if cost is None or cost < min_cost:
            return False
    return True

