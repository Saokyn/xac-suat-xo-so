# -*- coding: utf-8 -*-
"""Gieo quẻ ba đồng xu, rút bài Tarot, và quy tắc đổi ra số (của app, không thuộc truyền thống)."""
from __future__ import annotations

import hashlib
import random
import secrets
from dataclasses import dataclass, field

from xsxs.oracle.hexagrams import BY_LINES, BY_NUMBER, change_lines, lookup_lines
from xsxs.oracle.tarot import BY_ID, CARDS, MAJORS, MINORS
from xsxs.oracle.trigrams import TRIGRAMS

# Giá trị ba đồng xu truyền thống: ngửa (dương) = 3, sấp (âm) = 2.
# 6 = lão âm (hào âm động → dương); 7 = thiếu dương (dương tĩnh);
# 8 = thiếu âm (âm tĩnh); 9 = lão dương (dương động → âm).
COIN_YANG = 3  # ngửa
COIN_YIN = 2   # sấp
YOUNG_YANG = 7
YOUNG_YIN = 8
OLD_YIN = 6
OLD_YANG = 9

SEED_PREFIX = "xsxs-oracle-v1"


def make_rng(mode: str = "random", date_iso: str = "", station: str = "") -> random.Random:
    """mode='random' dùng nguồn ngẫu nhiên hệ thống; 'daily' gieo xác định theo ngày + đài."""
    if mode != "daily":
        # SystemRandom không có seed; bọc bằng seed từ secrets cho API thống nhất
        r = random.Random()
        r.seed(secrets.randbits(128))
        return r
    key = f"{SEED_PREFIX}|{date_iso or ''}|{station or ''}"
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    seed = int.from_bytes(digest[:8], "big")
    return random.Random(seed)


def toss_line(rng: random.Random) -> int:
    """Một hào: tổng 3 đồng xu ∈ {6,7,8,9}, xác suất 1/8, 3/8, 3/8, 1/8."""
    return sum(COIN_YANG if rng.randint(0, 1) == 1 else COIN_YIN for _ in range(3))


def value_to_yang(v: int) -> int:
    if v in (OLD_YANG, YOUNG_YANG):
        return 1
    if v in (OLD_YIN, YOUNG_YIN):
        return 0
    raise ValueError("Giá trị hào phải là 6, 7, 8 hoặc 9")


def is_moving(v: int) -> bool:
    return v in (OLD_YIN, OLD_YANG)


@dataclass
class DerivedNumber:
    value: int
    formula: str
    source: str


@dataclass
class HexagramCast:
    values: list[int]  # 6 giá trị 6/7/8/9, hào 1→6 (dưới lên)
    lines: tuple
    moving: list[int]
    primary: dict
    changed: dict | None
    derived: list[DerivedNumber] = field(default_factory=list)
    mode: str = "random"
    date_iso: str = ""
    station: str = ""
    game: str = "mega"


def cast_hexagram(rng: random.Random) -> tuple[list[int], tuple, list[int], dict, dict | None]:
    values = [toss_line(rng) for _ in range(6)]
    lines = tuple(value_to_yang(v) for v in values)
    moving = [i + 1 for i, v in enumerate(values) if is_moving(v)]
    primary = lookup_lines(lines)
    changed = None
    if moving:
        changed = lookup_lines(change_lines(lines, moving))
    return values, lines, moving, primary, changed


def _mega(n: int) -> int:
    """Đưa số nguyên không âm về 1–45: 0 → 45, còn lại ((n-1) mod 45)+1."""
    if n <= 0:
        n = abs(n)
    r = ((n - 1) % 45) + 1
    return r


def _lo(n: int) -> int:
    """Đưa về 00–99 bằng n mod 100."""
    return n % 100


def derive_from_hexagram(primary: dict, changed: dict | None, moving: list[int], game: str) -> list[DerivedNumber]:
    """Quy tắc của app — không phải phép số truyền thống của Kinh Dịch.

    Mega (1–45):
      - số Văn Vương N → ((N-1) mod 45)+1
      - số Tiên Thiên / Hậu Thiên của quẻ trên và quẻ dưới (1–8 / 1–9, không có 5)
        giữ nguyên nếu đã nằm trong 1–45
      - vị trí hào động 1–6 giữ nguyên
      - nếu có quẻ biến: số Văn Vương của quẻ biến, cùng quy tắc
    Miền Nam (00–99):
      - số Văn Vương N → N (1–64), viết 01–64
      - số Tiên Thiên / Hậu Thiên giữ nguyên
      - hào động 1–6 giữ nguyên
      - quẻ biến: số Văn Vương
    Nếu chưa đủ 6 (Mega) hoặc 10 (lô) số *khác nhau*, phần bù lấy từ SHA-256
    của chuỗi vạch + hào động (công thức được ghi rõ) — đây là quy tắc đệm của app.
    """
    out: list[DerivedNumber] = []
    seen: set[int] = set()
    mapper = _mega if game == "mega" else _lo

    def add(raw: int, formula: str, source: str):
        v = mapper(raw) if game == "mega" else (_lo(raw) if raw >= 0 else _lo(-raw))
        # Với miền Nam, số Văn Vương 1–64 đã nằm trong 00–99, không cần mod trừ khi raw lớn.
        if game != "mega":
            v = raw % 100
        if v in seen:
            out.append(DerivedNumber(v, formula + f" → {v:02d} (trùng, bỏ qua khi chọn bộ số)", source))
            return
        seen.add(v)
        out.append(DerivedNumber(v, formula, source))

    n = primary["number"]
    if game == "mega":
        add(n, f"((số Văn Vương {n} − 1) mod 45) + 1 = {_mega(n):02d}", "king_wen")
    else:
        add(n, f"số Văn Vương {n} (đã nằm trong 00–99) = {n:02d}", "king_wen")

    for role, key in (("trên", primary["upper"]), ("dưới", primary["lower"])):
        tr = TRIGRAMS[key]
        add(tr["tien_thien"],
            f"Tiên Thiên quẻ {role} {tr['hv']} = {tr['tien_thien']}",
            f"tt_{role}")
        add(tr["hau_thien"],
            f"Hậu Thiên quẻ {role} {tr['hv']} = {tr['hau_thien']} (Lạc Thư, không dùng số 5 trung cung)",
            f"ht_{role}")

    for i in moving:
        add(i, f"vị trí hào động (đếm từ dưới lên) = {i}", f"moving_{i}")

    if changed is not None:
        cn = changed["number"]
        if game == "mega":
            add(cn, f"quẻ biến: ((số Văn Vương {cn} − 1) mod 45) + 1 = {_mega(cn):02d}", "changed_kw")
        else:
            add(cn, f"quẻ biến: số Văn Vương {cn} = {cn:02d}", "changed_kw")

    need = 6 if game == "mega" else 10
    if len(seen) < need:
        payload = "lines:" + "".join(str(x) for x in primary["lines"])
        payload += "|mv:" + ",".join(str(i) for i in moving)
        payload += f"|game:{game}"
        digest = hashlib.sha256((SEED_PREFIX + "|pad|" + payload).encode()).digest()
        pos = 0
        step = 0
        while len(seen) < need and step < 64:
            raw = digest[pos] if game != "mega" else digest[pos]
            if game == "mega":
                cand = (raw % 45) + 1
                formula = (
                    f"đệm app: byte[{pos}] của SHA-256('{SEED_PREFIX}|pad|{payload}') "
                    f"= {raw} → (byte mod 45)+1 = {cand:02d}"
                )
            else:
                cand = raw % 100
                formula = (
                    f"đệm app: byte[{pos}] của SHA-256('{SEED_PREFIX}|pad|{payload}') "
                    f"= {raw} → byte mod 100 = {cand:02d}"
                )
            pos = (pos + 1) % len(digest)
            step += 1
            if cand in seen:
                continue
            seen.add(cand)
            out.append(DerivedNumber(cand, formula, "pad"))
    return out


def perform_cast(mode: str, game: str, date_iso: str = "", station: str = "", rng=None) -> HexagramCast:
    rng = rng or make_rng(mode, date_iso, station)
    values, lines, moving, primary, changed = cast_hexagram(rng)
    derived = derive_from_hexagram(primary, changed, moving, game)
    return HexagramCast(
        values=values, lines=lines, moving=moving,
        primary=primary, changed=changed, derived=derived,
        mode=mode, date_iso=date_iso, station=station, game=game,
    )


def unique_picks(derived: list[DerivedNumber], k: int) -> list[int]:
    out = []
    seen = set()
    for d in derived:
        if d.value in seen:
            continue
        if "trùng, bỏ qua" in d.formula:
            continue
        seen.add(d.value)
        out.append(d.value)
        if len(out) >= k:
            break
    return out


# ----- Tarot -----

@dataclass
class DrawnCard:
    card: dict
    reversed: bool
    derived: list[DerivedNumber]


@dataclass
class TarotDraw:
    cards: list[DrawnCard]
    mode: str
    date_iso: str
    station: str
    game: str


def _tarot_number(card: dict, game: str) -> tuple[int, str]:
    if card["arcana"] == "major":
        n = card["number"]  # 0–21
        if game == "mega":
            # 0 (Kẻ Khờ) không phải số Mega: đặt thành 22, rồi ((n-1) mod 45)+1
            raw = 22 if n == 0 else n
            v = _mega(raw)
            formula = (
                f"Ẩn chính «{card['vi']}» số RWS {n}"
                + (" → 22 (Kẻ Khờ không có số 0 trong Mega)" if n == 0 else "")
                + f" → {v:02d}"
            )
            return v, formula
        v = n % 100  # 00–21
        formula = f"Ẩn chính «{card['vi']}» số RWS {n} → lô {v:02d}"
        return v, formula
    # minor: rank 1–14, suit offset Wands 0, Cups 14, Swords 28, Pentacles 42 → 1–56
    suit_off = {"wands": 0, "cups": 14, "swords": 28, "pentacles": 42}[card["suit"]]
    raw = suit_off + card["rank"]
    if game == "mega":
        v = _mega(raw)
        formula = (
            f"Ẩn phụ «{card['vi']}»: thứ tự trong bộ = offset chất ({suit_off}) + hạng ({card['rank']}) "
            f"= {raw} → (({raw}−1) mod 45)+1 = {v:02d}"
        )
        return v, formula
    v = raw % 100
    formula = (
        f"Ẩn phụ «{card['vi']}»: offset chất ({suit_off}) + hạng ({card['rank']}) = {raw} → lô {v:02d}"
    )
    return v, formula


def draw_tarot(rng: random.Random, n_cards: int = 3, game: str = "mega") -> list[DrawnCard]:
    ids = [c["id"] for c in CARDS]
    rng.shuffle(ids)
    picked = ids[:n_cards]
    out = []
    for cid in picked:
        card = BY_ID[cid]
        rev = bool(rng.randint(0, 1))
        val, formula = _tarot_number(card, game)
        # Lá ngược không đổi số — chỉ đổi từ khóa. Ghi rõ.
        note = formula + (" · lá ngược: số vẫn lấy theo thứ tự bài, không đổi" if rev else "")
        out.append(DrawnCard(card=card, reversed=rev, derived=[DerivedNumber(val, note, "tarot")]))
    return out


def perform_tarot(mode: str, game: str, date_iso: str = "", station: str = "", n_cards: int = 3, rng=None) -> TarotDraw:
    rng = rng or make_rng(mode, date_iso, station + "|tarot")
    cards = draw_tarot(rng, n_cards=n_cards, game=game)
    return TarotDraw(cards=cards, mode=mode, date_iso=date_iso, station=station, game=game)


def tarot_unique_picks(draw: TarotDraw, k: int) -> list[int]:
    out, seen = [], set()
    for dc in draw.cards:
        for d in dc.derived:
            if d.value in seen:
                continue
            seen.add(d.value)
            out.append(d.value)
    # đệm nếu thiếu (ít khi, vì 3 lá)
    if len(out) < k:
        payload = "|".join(dc.card["id"] + ("R" if dc.reversed else "U") for dc in draw.cards)
        digest = hashlib.sha256((SEED_PREFIX + "|tarot-pad|" + payload + "|" + draw.game).encode()).digest()
        pos = 0
        while len(out) < k and pos < 64:
            raw = digest[pos]
            cand = (raw % 45) + 1 if draw.game == "mega" else raw % 100
            pos += 1
            if cand in seen:
                continue
            seen.add(cand)
            out.append(cand)
    return out[:k]
