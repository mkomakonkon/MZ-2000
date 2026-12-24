# -*- coding: utf-8 -*-
"""
pmv_core.py  -  PMV データ (EMM に入れる 映像 + PMM の曲) を作る本体
                                                作成日: 2026-12-22 / 更新日: 2026-12-24  (V0.2)
  データの形は pmv_player.z80 の先頭の説明を参照。Python 3.8 以上 / numpy
"""
import base64
import re
import numpy as np

W, H, BPL = 640, 200, 80
FSIZE = BPL * H                 # 1 画面 16000 バイト
SLOT = 0x50000                  # EMM 1 スロット 320KB
MAXSLOT = 32
BLK = 512                       # かたまり。終わりの 3 バイトは 番号と 2 つの合計
NBLK = SLOT // BLK
BLKCOST = 23500                 # かたまり 1 つを読んで確かめる時間 (T)
SLOTCOST = 65000                # スロットの切り替え
FLASH = 0x10280000              # スロット 0 の書き込み先
CLOCK = 4000000.0
# 実機で EMM の読み出しと GRAM への書き込みにかかる待ち (1 回あたり T)。テストの LATE から合わせた値
WIO, WGR = 10, 10

OP_END, OP_WAIT, OP_LCOPY, OP_BFILL, OP_MIDI, OP_CMD, OP_ADR, OP_PLANE, \
    OP_SHOW, OP_BLOCK, OP_TEMPO, OP_PAL = [0x81 + 2 * k for k in range(12)]


class PmvError(Exception):
    pass


# ---------------------------------------------------------------- 曲 (PMM)
class Song(object):
    """events = [(合図の番号, 'm' か 'c', bytes)]   m = 9FH, c = 9EH"""

    def __init__(self):
        self.name = ""
        self.tempo_us = 5208
        self.bpm = ""
        self.events = []
        self.end = 0
        self.cg = (0, 0)
        self.packed = True          # 詰めた MIDI (PMM 04H)

    def seconds(self):
        return ticks_to_time(self, self.end)


def _us(b, cur):
    m = re.match(br"U(\d+)", b)
    return int(m.group(1)) if m else cur


def load_pmm(path):
    raw = open(path, "rb").read()
    d = raw[128:] if raw[128:131] == b"PMM" else raw
    if d[:3] == b"PMM" and d[3] == 5:                   # 大きい曲 (EMM 用): 04H の形に戻す
        q, n = d[512:], d[38] * 16
        blk = [q[i * 256:i * 256 + 256] for i in range(n)]
        if any(len(b) != 256 or b[253] != i & 255 or sum(b[0::2]) & 255 or sum(b[1::2]) & 255 for i, b in enumerate(blk)):
            raise PmvError("曲データが途中で切れているか、壊れています")
        d = d[:3] + b"\x04" + d[4:36] + d[64:80] + b"".join(b[:253] for b in blk)
    if d[:3] != b"PMM" or d[3] not in (2, 3, 4):
        raise PmvError("PMM の曲データ (PMM-曲名.mzt) ではありません")
    s = Song()
    s.packed = d[3] == 4
    s.name = d[4:20].split(b"\0")[0].decode("ascii", "replace")
    s.tempo_us = _us(d[20:28], 5208)
    s.bpm = d[28:32].split(b"\0")[0].decode("ascii", "replace")
    if not s.bpm.isdigit():
        s.bpm = ""
    s.cg = (d[32] | d[33] << 8, d[34] | d[35] << 8)
    t, ev, mid = 0, [], bytearray()

    def flush():
        if mid:
            ev.append((t, "m", bytes(mid)))
            del mid[:]
    try:
        if d[3] == 4:
            p = 52
            while True:
                b = d[p]; p += 1
                if b == 0xFF:
                    break
                if 0xD0 <= b <= 0xDF:
                    flush()
                    if b == 0xDF:
                        t += d[p] | d[p + 1] << 8; p += 2
                    else:
                        t += d[36 + (b & 15)]
                elif b == 0xF4:
                    flush()
                    n = d[p]; ev.append((t, "c", bytes(d[p + 1:p + 1 + n]))); p += 1 + n
                else:
                    mid.append(b)
        else:
            p = 36
            while True:
                b = d[p]; p += 1
                if b == 0xFF:
                    break
                if b & 0x80:
                    b = (b & 0x7F) << 8 | d[p]; p += 1
                t += b
                n = d[p]; p += 1
                kind = "c" if n & 0x80 else "m"
                n &= 0x7F
                if n:
                    ev.append((t, kind, bytes(d[p:p + n]))); p += n
    except IndexError:
        raise PmvError("曲データが途中で切れています")
    flush()
    s.events, s.end = ev, t
    return s


def ticks_to_time(song, tick):
    """合図の番号 -> 曲の頭からの秒"""
    us, last, sec = song.tempo_us, 0, 0.0
    for t, k, b in song.events:
        if t >= tick:
            break
        if k == "c" and b[:1] == b"U":
            sec += (t - last) * us / 1e6
            last, us = t, _us(b, us)
    return sec + (tick - last) * us / 1e6


def vocal_balance(song, db):
    """ミク (CH1) を伴奏より db 大きくした曲を作る。戻り値 (曲, 説明)
       まずミクの CC7 を上げ、最大 (127) で足りない分は ほかのチャンネルを下げる (smf2pmm の --vocal と同じ)"""
    n1 = (0x80, 0xA0, 0xC0, 0xD0) if song.packed else (0xC0, 0xD0)      # データが 1 バイトの命令
    first, vols, st, pos, sx = {}, {}, 0, 0, False
    d0 = 0
    for i, (t, k, b) in enumerate(song.events):
        if k != "m":
            continue
        for j, x in enumerate(b):
            if sx:
                sx = x != 0xF7
                if not sx:
                    st = 0
                continue
            if x == 0xF0:
                sx = True
                continue
            if x & 0x80:
                st, pos, head = x, 0, (i, j)
                continue
            if not st:
                continue
            h, c = st & 0xF0, st & 15
            if pos == 0 and h not in n1:
                d0, pos = x, 1
                continue
            pos = 0
            if h == 0xB0 and d0 == 7:
                vols.setdefault(c, []).append((i, j, x))
            elif h == 0x90 and (x or song.packed) or h == 0xA0 and song.packed:
                first.setdefault(c, head)           # 初めての音の命令は 必ずステータスから始まる
    if 0 not in first or len(first) < 2:
        return song, "音量は変えていません (ミクの歌と 伴奏の両方がある曲だけ変えられます)"
    add = {c: p for c, p in first.items() if c not in vols or vols[c][0][:2] > p}
    tops = {c: max([v for _, _, v in vols.get(c, [])] + ([100] if c in add else [])) for c in first}
    g = 10 ** (db / 40.0)
    up = g if db <= 0 else max(1.0, min(g, 127.0 / max(tops[0], 1)))
    down = 1.0 if db <= 0 else up / g

    def new(c, v):
        return 0 if v == 0 else max(1, min(127, int(round(v * (up if c == 0 else down)))))
    chg, ins = {}, {}
    for c, l in vols.items():
        for i, j, v in l:
            chg.setdefault(i, []).append((j, new(c, v)))
    for c, (i, j) in add.items():
        ins.setdefault(i, []).append((j, bytes((0xB0 | c, 7, new(c, 100)))))
    r = Song()
    r.__dict__.update(song.__dict__)
    r.events = []
    for i, (t, k, b) in enumerate(song.events):
        if i in chg or i in ins:
            b = bytearray(b)
            for j, v in chg.get(i, []):
                b[j] = v
            for j, m in sorted(ins.get(i, []), reverse=True):
                b[j:j] = m
            b = bytes(b)
        r.events.append((t, k, b))
    msg = "ミク %d→%d" % (tops[0], new(0, tops[0]))
    if down != 1.0:
        msg += "、伴奏 " + " ".join("CH%d:%d→%d" % (c + 1, tops[c], new(c, tops[c])) for c in sorted(first) if c)
    return r, msg


# ---------------------------------------------------------------- 1 コマの差分
def encode_frame(cur, ref):
    """ref の画面を cur にする命令 [(bytes, かかる時間 T)]"""
    ch = np.flatnonzero(cur != ref)
    if len(ch) == 0:
        return []
    br = np.flatnonzero(np.diff(ch) > 3)            # 近い所はまとめる
    st = np.r_[ch[0], ch[br + 1]].tolist()
    en = (np.r_[ch[br], ch[-1]] + 1).tolist()
    edge = np.flatnonzero(np.r_[True, cur[1:] != cur[:-1]])
    run = (np.repeat(np.r_[edge[1:], len(cur)], np.diff(np.r_[edge, len(cur)]))
           - np.arange(len(cur))).tolist()          # そこから同じ値が何バイト続くか
    raw = cur.tobytes()
    out, pos = [], None

    def seek(p):                                    # skip を返す (遠い時は ADR)
        nonlocal pos
        if pos is None or not 0 <= p - pos <= 255:
            a = 0xC000 + p
            out.append((bytes((OP_ADR, a & 255, a >> 8)), 160))
            pos = p
        k = p - pos
        return k

    def emit_raw(p, q):
        nonlocal pos
        while p < q:
            n = q - p
            k = seek(p)
            if n >= 32:
                u = min(n // 16, 4)
                out.append((bytes((OP_LCOPY, u, k)) + raw[p:p + u * 16], 200 + (266 + 16 * WGR) * u))
                n = u * 16
            else:
                out.append((bytes((n, k)) + raw[p:p + n], 76 + (21 + WGR) * n))
            p += n
            pos = p

    for a, b in zip(st, en):
        p = a
        while p < b:
            n = min(run[p], b - p)
            if n >= 64:
                u = min(n // 16, 64)
                k = seek(p)
                out.append((bytes((OP_BFILL, u, raw[p], k)), 370 + (102 + 16 * WGR) * u))
                p += u * 16; pos = p
            elif n >= 5:
                n = min(n, 63)
                k = seek(p)
                out.append((bytes((0x80 | 2 * (63 - n), k, raw[p])), 133 + (13 + WGR) * n))
                p += n; pos = p
            else:
                q = p
                while q < b and min(run[q], b - q) < 5:
                    q += run[q]
                q = min(q, b)
                emit_raw(p, q)
                p = q
    return out


# ---------------------------------------------------------------- 混ぜて 1 本にする
class _Writer(object):
    """命令を 512 バイトの かたまりに詰める。put は 読み込みにかかる時間 (T) を返す"""

    def __init__(self):
        self.blocks, self.cur = [], bytearray()

    def _close(self):
        k = len(self.blocks)
        n = (k % NBLK + k // NBLK * 37) & 255
        b = self.cur + bytes(BLK - 3 - len(self.cur)) + bytes((n,))
        self.blocks.append(bytes(b) + bytes((-sum(b[0::2]) & 255, -sum(b[1::2]) & 255)))
        self.cur = bytearray()

    def put(self, b):
        cost = 0
        if len(self.cur) + len(b) + 1 > BLK - 3:
            self.cur.append(OP_BLOCK)
            self._close()
            cost = BLKCOST
            if len(self.blocks) % NBLK == 0:
                cost += SLOTCOST
            if len(self.blocks) >= NBLK * MAXSLOT:
                raise PmvError("EMM の 32 スロット (約 10MB) に入りません。コマ数を減らすか、時間を短くしてください")
        self.cur += b
        return cost

    def close(self):
        self.put(bytes((OP_END,)))
        self._close()
        return b"".join(self.blocks)


def build(frame_at, seconds, song=None, fps=15.0, planes=2, margin=1.2,
          color=7, title="", progress=None):
    """frame_at(曲の頭からの秒) -> 16000 バイトの numpy 配列
       戻り値 (データ, 調べた結果の dict)"""
    if song is None:
        song = Song(); song.tempo_us = 5208
        ticks = int(round(seconds * 1e6 / song.tempo_us))
    else:
        ticks = song.end
        t_end = ticks_to_time(song, ticks)
        if seconds > t_end:
            us = song.tempo_us
            for _, k, b in song.events:
                if k == "c":
                    us = _us(b, us)
            ticks += int(round((seconds - t_end) * 1e6 / us))
    nm = (title or song.name or "NONAME").upper().encode("ascii", "replace")[:15]
    cmd = ("S/%s\r" % song.bpm if song.bpm else "S\r") + "U%d\r" % song.tempo_us
    head = bytearray(64)
    head[:4] = b"PMV\x03"
    head[4:4 + len(nm)] = nm
    p16 = min(65535, song.tempo_us // 2)
    head[20], head[21] = p16 & 255, p16 >> 8
    head[32:32 + len(cmd)] = cmd.encode("ascii")

    w = _Writer()
    w.put(bytes(head))
    if color != 1:
        w.put(bytes((OP_PAL, 0x10 | color)))
    if color != 2 and planes == 2:
        w.put(bytes((OP_PAL, 0x20 | color)))
    w.put(bytes((OP_SHOW, 1)))

    blank = np.zeros(FSIZE, np.uint8)
    buf = {1: blank, 2: blank}          # それぞれの面に今ある絵
    front = 1
    active = None                       # (絵, 書く面, 見せる時刻)
    queue, qi = [], 0
    lastk, idle = -1, -1.0
    us, t, budget, wait = song.tempo_us, 0.0, 0.0, 0
    ev, ei = song.events, 0
    shown = late = dropped = 0
    worst = 0.0
    n_ev = len(ev)

    owe = [0]                           # WAIT を書いた時の読み込み時間

    def flushwait():
        nonlocal wait
        while wait:
            n = min(wait, 255)
            owe[0] += w.put(bytes((OP_WAIT, n))); wait -= n

    for tick in range(ticks + 1):
        if progress and tick % 500 == 0:
            if progress(tick / float(ticks + 1)) is False:
                raise PmvError("中止しました")
        cost = 0
        while ei < n_ev and ev[ei][0] <= tick:
            _, kind, b = ev[ei]; ei += 1
            flushwait()
            if kind == "c":
                for i in range(0, len(b), 64):
                    c = b[i:i + 64]
                    cost += w.put(bytes((OP_CMD, len(c))) + c)
                n = _us(b, us)
                if n != us:
                    us = n
                    p16 = min(65535, us // 2)
                    w.put(bytes((OP_TEMPO, p16 & 255, p16 >> 8)))
            else:
                for i in range(0, len(b), 64):
                    c = b[i:i + 64]
                    cost += w.put(bytes((OP_MIDI, len(c))) + c)
                    cost += 230 + (37 + WIO) * len(c)
        rate = CLOCK / margin
        budget = min(budget, 0.0) + us / 1e6 * rate - cost - 400 - owe[0]
        owe[0] = 0
        while True:
            if active is not None:
                if qi < len(queue):
                    if budget <= 0:
                        break
                    flushwait()
                    while qi < len(queue) and budget > 0:
                        b, c = queue[qi]; qi += 1
                        budget -= c + w.put(b)
                    continue
                img, pl, due = active
                if t + 1e-9 < due:
                    break
                if planes == 2:
                    flushwait()
                    budget -= 160 + w.put(bytes((OP_SHOW, pl)))
                    front = pl
                buf[pl] = img
                shown += 1
                worst = max(worst, t - due)
                if t - due > 0.5 / fps:
                    late += 1
                active = None
                continue
            if t + 1e-9 < idle or t >= seconds:
                break
            if planes == 2:
                k = max(lastk + 1, int(np.floor(t * fps + 1e-6)) + 1)
                if lastk < 0:
                    k = 0
                pl = 3 - front
            else:
                k = max(lastk + 1, int(np.floor(t * fps + 1e-6)))
                pl = front
                if k / fps > t + 1e-9:
                    idle = k / fps
                    break
            img = frame_at(k / fps)
            if planes == 2 and lastk >= 0:          # 重い絵は、間に合うコマまで飛ばす
                q = encode_frame(img, buf[pl])
                need = t + (sum(c + len(b) * (BLKCOST / 500.0) for b, c in q) - budget) / rate
                k2 = int(np.ceil(need * fps - 0.25))
                if k2 > k:
                    dropped += k2 - k
                    k = k2
                    img = frame_at(k / fps)
                    q = encode_frame(img, buf[pl])
            else:
                q = encode_frame(img, buf[pl])
            lastk = k
            if np.array_equal(img, buf[front]):     # 見えている絵と同じ
                idle = (k + (planes == 1)) / fps
                continue
            queue = [(bytes((OP_PLANE, pl)), 160)] + q
            qi = 0
            active = (img, pl, k / fps)
        wait += 1
        t += us / 1e6
    flushwait()
    data = w.close()
    info = dict(bytes=len(data), slots=(len(data) + SLOT - 1) // SLOT, seconds=t,
                shown=shown, late=late, dropped=dropped, worst=worst,
                fps=shown / t if t else 0)
    return data, info


# ---------------------------------------------------------------- 確かめ用: 読み戻す
def decode(data, on_show=None, on_midi=None):
    """プレーヤーと同じ順に読む。on_show(合図の番号, 見えている絵 16000 バイト) """
    g = {0: np.zeros(0x4000, np.uint8), 1: np.zeros(0x4000, np.uint8), 2: np.zeros(0x4000, np.uint8),
         3: np.zeros(0x4000, np.uint8)}
    for k in range(len(data) // BLK):
        b = data[k * BLK:(k + 1) * BLK]
        if sum(b[0::2]) & 255 or sum(b[1::2]) & 255 or b[-3] != (k % NBLK + k // NBLK * 37) & 255:
            raise PmvError("かたまり %d がおかしい" % k)
    p, hl, pl, sh, tick = 64, 0, 0, 0, 0
    dirty = False

    def show():
        if on_show:
            on_show(tick, g[sh][:FSIZE])
    while True:
        op = data[p]; p += 1
        if op < 0x80:
            hl += data[p]; p += 1
            g[pl][hl:hl + op] = np.frombuffer(data, np.uint8, op, p); hl += op; p += op
            dirty = dirty or pl == sh
        elif not op & 1:
            n = 63 - ((op & 0x7F) >> 1)
            hl += data[p]; g[pl][hl:hl + n] = data[p + 1]; hl += n; p += 2
            dirty = dirty or pl == sh
        elif op == OP_END:
            if dirty:
                show()
            return tick
        elif op == OP_WAIT:
            if dirty:
                show(); dirty = False
            tick += data[p]; p += 1
        elif op == OP_LCOPY:
            n = data[p] * 16; hl += data[p + 1]; p += 2
            g[pl][hl:hl + n] = np.frombuffer(data, np.uint8, n, p); hl += n; p += n
            dirty = dirty or pl == sh
        elif op == OP_BFILL:
            n = data[p] * 16; hl += data[p + 2]
            g[pl][hl:hl + n] = data[p + 1]; hl += n; p += 3
            dirty = dirty or pl == sh
        elif op in (OP_MIDI, OP_CMD):
            n = data[p]
            if on_midi:
                on_midi(tick, "m" if op == OP_MIDI else "c", bytes(data[p + 1:p + 1 + n]))
            p += 1 + n
        elif op == OP_ADR:
            hl = (data[p] | data[p + 1] << 8) - 0xC000; p += 2
        elif op == OP_PLANE:
            pl = data[p]; p += 1
        elif op == OP_SHOW:
            sh = data[p]; p += 1; show(); dirty = False
        elif op == OP_BLOCK:
            p = (p + BLK - 1) // BLK * BLK
        elif op == OP_TEMPO:
            p += 2
        elif op == OP_PAL:
            p += 1
        else:
            raise PmvError("おかしな命令 %02X" % op)


# ---------------------------------------------------------------- SD カードから書き込む形 (.mzt)
def make_mzt(data, name):
    """PMV-名前.mzt の中身を作る。先頭は MZ 用の書き込みプログラム (pmv_sdwrite.z80)、続きが PMV のデータ"""
    d, k = bytearray(data), len(data) // BLK
    while k % 32:                                   # 16KB の倍数にそろえる
        b = bytes(BLK - 3) + bytes(((k % NBLK + k // NBLK * 37) & 255,))
        d += b + bytes((-sum(b[0::2]) & 255, -sum(b[1::2]) & 255))
        k += 1
    p = bytearray(base64.b64decode("".join(SDWRITE.split())))
    assert p[3:7] == b"PMVW"
    n = len(d) // 16384
    nm = name.upper().encode("ascii", "replace")[:15]
    p[7], p[8], p[9] = n & 255, n >> 8, (n + 19) // 20
    p[10:26] = nm.ljust(16, b"\0")
    p[26:59] = mzt_name(name).encode("ascii").ljust(33, b"\r")
    h = bytearray(128)
    h[0] = 1
    h[1:18] = (b"PMV-" + nm)[:16].ljust(17, b"\r")
    for i, v in ((18, len(p)), (20, 0x12A0), (22, 0x12A0)):
        h[i], h[i + 1] = v & 255, v >> 8
    return bytes(h) + bytes(p) + bytes(d)


def mzt_name(name):
    """SD カードで使えるファイル名 (最後の # と $ は 多段ロードの印なので使わない)"""
    s = re.sub(r"[^A-Za-z0-9 _.-]", "_", name)[:24].strip(" ._") or "DATA"
    return "PMV-%s.mzt" % s


# pmv_sdwrite.z80 をアセンブルしたもの
SDWRITE = """
w9sSUE1WVwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAxACAhmRfNHBchqhLNJBch
wxfNJBc6qRI9zS0XIdEXzSQXzUwX/lkoB/5OIPXDsQAxACCvMrgYMrwYZ28iwRgh8BfNJBfNEBYoDM1pFsLsE80QFsL8EyqnEiK6
GDq4GLcoHkfFBhTFIRQYzTEUzVkWwuwTKroYKyK6GMEQ6cEQ4zq4GEcEPtvGJRD8Mr8YMsAYrzK5GCEAGM0xFM1ZFsLsE81OFcLU
E827FcIBFM0PF8oGFCq6GCsiuhg6uRg8MrkY/hQoBHy1IMwhChjNMRTN2BTN+xTC1BMhuBg0KroYfLXCWxOv04whuBg1PmQhHhjN
bBQhORjDCRQhKBjNJBcxACAhvBg0fv4E2iUTIVUYGB31IXwYzSQX8c0tFyGMGBgNIWEYGAghcRgYAyGMGDEAIM0kFyGkGM0kFzrC
GM0tFzrBGM0tFyGtGM0kF81MF/5NIPnDsQDlOqkSzZwU7VunEhnlOrgYzZwU7VunEhntW7oYt+1SVF0hAAAGMhkQ/dEG/7cE7VIw
+xkpt+1SP3iI4eX1rzLRESH6F80kFzq4GDzNxBQ+L81AFzqpEs3EFD4gzUAX8c2jFD4lzUAX4cMkF4eHbyYAKckGIP5kOATWZAYx
9XjNQBfxy2AgDf4KMAn1PiDNQBfxGA8GLwTWCjD7xgr1eM1AF/HGMMNAF/M6uBhP040GHBEAABt6syD7EPZ504wGABD+edOMBgAQ
/vvJOr8YMsAYIQAAOrkYR8UGIMWvMr4Y5a/TpH3TpXzTpiEAIAGnAO2y7bIhACDNaBXhKBDNBhY6vhg8Mr4YINc8wcHJIyM6wBg8
MsAYwRDCwRC8r8khAEAGIMXlzWgV4cHAJCQ6wBg8MsAYEO2vyeXNehXhwCzNehXALv06wBi+ya8GCM2IFSQGCM2IFbfJhiwshiws
hiwshiwshiwshiwshiwshiwshiwshiwshiwshiwshiwshiwshiwshiwsEM7JrzK+GM3zFSEAQAGnABZA7bMVIPvN8xUhAEARAEDb
p74gCCMdIPcVIPTJzQYWOr4YPDK+GCDOPMmv06Q6uRgPD1/mwNOle+YH06bJ5SrBGCMiwRjhya8yvRjNTBbAIQNAEaMSBgTNURYg
CxEjBM2SFsDNTBbAIQBAEZUXBgTNURbAIQBCEQA+zZUWwDwyvRivyREAAhhBGr7AIxMQ+ck6vRi3KAWvMr0YyREAQBgpPpPN1Ra3
wCG6EgYhfiPN7xYQ+c3YFrfAzdgWt8AGgM3YFhD7zdgWt8khAEDVPpTN1Ra3IDXN2Ba3IC/N2Ba3ICnRe83vFnrN7xbbohcw+9uh
dyM+BdOj26IXOPs+BNOjG3qzIOXN2Ba3ydHJze8W26IXMPvbofU+BdOj26IXOPs+BNOj8cn1Hx8fH834FvHmD9OgPgXTo9uiFzD7
PgTTo9uiFzj7ydvo5vD2BtPo2+r+/cleI1Yj7VPREX4jp8jNQBcY9/UPDw8PzTYX8eYPxjD+OjgCxgf15cXVzcYI0cHh8cnlxdXN
KQwiAwDNPgwyDQAyDgAqAwA6DgD+HyALOg0AMg4AzVAMGAQ+Hxj0BkDFzQ8J/h7BIAQQ9RjY9SoDADoNAM1QDPHRweHJUE1WAwAA
BioqKiBQTVYgU0QtPkVNTSBXUklURVIgVjAuMSAqKioNREFUQTogAA1FTU0gU0xPVCAwMC0AIFdJTEwgQkUgT1ZFUldSSVRURU4N
T0s/IChZL04pAA1ROlNUT1ANDQBTTE9UIAAgIFJFQURJTkcAICBTQVZJTkcgACAgU0tJUCAgIAAgIE9LICAgICAAICBORw1SRUFE
IEFHQUlODQANQ09NUExFVEUhICBMT0FEIFBNVi1QTEFZRVIADURBVEEgRVJST1IADURBVEEgTk9UIEZPVU5EAA1FTU0gRVJST1IA
DVNEIENBUkQgRVJST1IgAA1TVE9QUEVEIChOT1QgQ09NUExFVEUpAA1SRVRSWTogAA1NOk1PTklUT1IAAAAAAAAAAAAAAAA=
"""
