# -*- coding: utf-8 -*-
"""
smf2pmm.py  V4  -  MIDI ファイル (SMF) を MZ-2000 で演奏する PMM-曲名.mzt にする

  変更履歴
    V4  曲の頭の無音を縮められるようにした (--trim-head)。音色などの設定は残す
        55296 バイトを超える曲は EMM 用の形で作る (PMM-PLAYER Ver0.3 から。偽RAMFILE が必要)
    V3  ボーカル (ミク) と伴奏の音量のバランスを変えられるようにした (--vocal)
    V2  ポケミクに無い音色のバンク (124 など) を標準の 0 に直す (楽器が鳴らない曲の対策。--keep-bank で直さない)
        バンクの指定が無いチャンネルにも標準の 0 を入れる (前の曲のバンクが残って鳴らないのを防ぐ)
    V1  最初の公開版

  使い方:  python smf2pmm.py 曲.mid                     (インスト。ファイルを D&D でも可)
           python smf2pmm.py 曲.mid --miku 4 --no-bend

  出力:    同じフォルダに PMM-<曲名>.mzt  (曲データ。2000H から, 実行 12A0H)
           モニタの L で PMM-PLAYER.mzt を読み込んで起動し、
           プレーヤーの L でこの曲を読み込み、P で演奏する
           (くり返しは プレーヤーの O)
           55296 バイトを超えた曲は 自動で EMM 用の形になる (ファイル名と使い方は同じ。
           PMM-PLAYER Ver0.3 以上と 偽RAMFILE が必要。323840 バイトまで)

  歌詞 (ミク = ポケミクの CH1 に歌わせる)
    1. --miku N でメロディのチャンネルを CH1 にして変換すると、
       同じフォルダに PMM-<曲名>_LYRIC.txt (小節ごとの音符と空欄) ができる
    2. 空欄にローマ字で歌詞を書く (書き方は PMK と同じ: ka si n * - 2gin ...)
    3. python smf2pmm.py 曲.mid --miku N --lyric PMM-<曲名>_LYRIC.txt
       -> ノートオンの前に 歌詞の SysEx (1 音 9 バイト) が入る

  オプション
    --lyric F     歌詞テキスト F を CH1 の音符に 1 つずつ当てる
    --miku N      SMF の チャンネル N をミク (ポケミクの CH1) に歌わせる
                  メロディが CH1 なら --miku 1 (CH1 のまま), CH4 なら --miku 4 (CH4 と CH1 を入れ替え)
                  付けない時: SMF の CH1 は空いているチャンネルに移す (ピアノなどがミクにならないように)
                  ポケミク用の歌詞 SysEx (F0 43 79 ...) が入っている SMF はそのまま
    --vocal 6     ミクの声を 伴奏より 6 dB 大きくする (-6 なら小さくする。既定 0 = MIDI のまま)
                  まずミクの音量 (CC7) を上げ、最大 (127) で足りない分は ほかの全部のチャンネルを下げる
    --trim-head 0.5  最初の音が鳴るまでを 約 0.5 秒に縮める (付けなければ MIDI のまま)
                  音色や音量などの設定は 順番のまま全部残し、間の待ちだけを 長い所から縮める
                  短くしすぎると 設定が間に合わず 最初の音が欠けることがある
                  歌詞テキストの小節番号は変わらない
    --no-bend     ピッチベンドを捨てる (データが小さくなる)
    --no-bend 3,7 そのチャンネルだけピッチベンドを捨てる (ギターソロのベンドは残す時)
    --bend 12     ピッチベンドを 12/96 拍より細かい所だけ間引く (頂点や戻しは残る。数を大きくするほど小さくなる)
    --vel 8       ベロシティを 8 段階に丸める (既定 8。--vel 16 で細かく, --vel 0 で丸めない)
    --miku-early 12  ミク (CH1) の続けて歌う音を 12/96 拍 (32 分音符) 早く出す (既定 12。0 で出さない)
                     休符の後の歌いだしはそのまま
    --lyric-send now   歌詞を 音ごとに 1 文字ずつ ノートオンの直前に送る (前の形。リズムがばらつく)
                       既定は preset = 64 文字ずつまとめて送る
    --off-snap 3  ノートオフを 3/96 拍以内で後ろのイベントにそろえる (既定 3。0 でそろえない)
    --plain       詰めずに MIDI のまま出す (ファーム v0.2 用。大きくなる)
    --drop 11,12  SMF のそのチャンネルを捨てる (大きすぎて入らない時)
    --poly 4,5    そのチャンネルの和音を 上から 3 音だけにする (ギターのバッキングなど)
                  --poly 4,5:2 なら 2 音
    --keep-bank   音色のバンク番号を MIDI のまま送る (既定は ポケミクに無いバンクを標準の 0 に直す。
                  無いバンクのままだと そのチャンネルの楽器が鳴らない)
    --keep-sysex  ヤマハと共通以外の SysEx も残す (既定は捨てる)

  残すもの: ノート / 音色 / ピッチベンド / CC (0 1 6 7 10 11 32 38 64 91 93 98-101 121)
            SysEx (F0 43 ヤマハ, F0 7E/7F 共通)
  捨てるもの: アフタータッチ / その他の CC / メタイベント (テンポは時間の計算に使う)
"""
import os
import struct
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v4c2pmk                  # 歌詞の読み方とポケミクの文字コード (同じフォルダに置く)

SONG_TOP = 0x2000            # 曲データを置く所 (PMM プレーヤーと同じ)
PLAYER_START = 0x12A0        # 読み込んだ後に飛ぶ所 (PMM プレーヤーのメニュー)
SONG_END = 0xF800             # F800H-FFFFH は MZ-2000_SD とモニタのスタックが使うので使わない
SONG_MAX = SONG_END - SONG_TOP   # 55296 バイト (2000H-F7FFH)
BIG_MAX = 80 * 16 * 253          # EMM 用の曲の演奏データの上限 (1 スロット 320KB)
PPQ = 96                     # 4 分音符 = 96 (プレーヤーは 24 ごとに GRAM のコマを進める)
FRAME = PPQ // 4

KEEP_CC = {0, 1, 6, 7, 10, 11, 32, 38, 64, 91, 93, 98, 99, 100, 101, 121}


# ---------------------------------------------------------------------------
# SMF を読む
# ---------------------------------------------------------------------------
def read_vlq(d, i):
    v = 0
    while True:
        b = d[i]; i += 1
        v = (v << 7) | (b & 0x7F)
        if not b & 0x80:
            return v, i


def read_smf(path):
    d = open(path, "rb").read()
    if d[:4] != b"MThd":
        raise SystemExit("MIDI ファイル (SMF) ではありません")
    hlen = struct.unpack(">I", d[4:8])[0]
    fmt, ntrk, div = struct.unpack(">HHH", d[8:14])
    if div & 0x8000:
        raise SystemExit("SMPTE 形式の時間には対応していません")
    i = 8 + hlen
    events = []                 # (tick, track, order, kind, data)
    for trk in range(ntrk):
        while d[i:i + 4] != b"MTrk":
            i += 8 + struct.unpack(">I", d[i + 4:i + 8])[0]
        tlen = struct.unpack(">I", d[i + 4:i + 8])[0]
        p, end = i + 8, i + 8 + tlen
        i = end
        tick, run, order = 0, 0, 0
        while p < end:
            dt, p = read_vlq(d, p)
            tick += dt
            b = d[p]
            if b == 0xFF:
                typ = d[p + 1]
                ln, p = read_vlq(d, p + 2)
                events.append((tick, trk, order, "meta", (typ, d[p:p + ln])))
                p += ln
            elif b in (0xF0, 0xF7):
                ln, p = read_vlq(d, p + 1)
                data = d[p:p + ln]
                p += ln
                events.append((tick, trk, order, "sysex", (bytes([b]) if b == 0xF0 else b"") + data))
                run = 0
            else:
                if b & 0x80:
                    run = b; p += 1
                st = run
                n = 1 if (st & 0xF0) in (0xC0, 0xD0) else 2
                events.append((tick, trk, order, "ch", bytes([st]) + d[p:p + n]))
                p += n
            order += 1
    events.sort(key=lambda e: (e[0], e[1], e[2]))
    return events, div, fmt, ntrk


def tick_to_us(events, div):
    """テンポマップから、各イベントの時刻 (マイクロ秒) を出す"""
    out = []
    tempo, last_tick, last_us = 500000, 0, 0.0
    for tick, trk, order, kind, data in events:
        us = last_us + (tick - last_tick) * tempo / div
        last_tick, last_us = tick, us
        if kind == "meta" and data[0] == 0x51 and len(data[1]) == 3:
            tempo = (data[1][0] << 16) | (data[1][1] << 8) | data[1][2]
        out.append((us, kind, data))
    return out


# ---------------------------------------------------------------------------
# MIDI バイト列を作る
# ---------------------------------------------------------------------------
PLAIN = False       # True: MIDI のまま (古いファーム用)  --plain
VEL_LEVELS = 8      # ベロシティを何段階に丸めるか (0 = 丸めない)  --vel


def vel_round(v):
    if VEL_LEVELS <= 0 or v == 0:
        return v
    step = 128 / VEL_LEVELS
    return max(1, min(127, int(int((v - 1) / step) * step + step / 2)))


def pack04(frames, tempo_at, ucmd):
    """04H の形: 待ちの表 16 バイト + 演奏データ (MIDI の間に 1 バイトの待ちを入れる)
         D0-DEH = 待ちの表の n 番目 / DFH lo hi = 待ち 16 ビット
         F4H n データ = 基板へのコマンド / FFH = 終わり"""
    times = sorted(set(frames) | set(tempo_at))
    waits, prev = [], 0
    for t in times:
        waits.append(t - prev); prev = t
    cnt = {}
    for w in waits:
        if 0 < w < 256:
            cnt[w] = cnt.get(w, 0) + 1
    table = sorted(cnt, key=lambda w: -cnt[w])[:15]
    idx = {w: i for i, w in enumerate(table)}
    out = bytearray(table + [0] * (16 - len(table)))
    out += bytes([0xF4, 3]) + b"X1\r"                     # 基板を詰めた MIDI の受け取りにする
    for t, w in zip(times, waits):
        while w > 0xFFFF:
            out += bytes([0xDF, 0xFF, 0xFF]); w -= 0xFFFF
        if w in idx:
            out.append(0xD0 + idx[w])
        elif w:
            out += bytes([0xDF, w & 0xFF, w >> 8])
        if t in tempo_at:
            c = ucmd(tempo_at[t])
            out += bytes([0xF4, len(c)]) + c
        fr = frames.get(t, b"")
        if any(0xD0 <= b <= 0xDF or b in (0xF4, 0xFF) for b in fr):
            raise SystemExit("!! MIDI の中に D0-DFH / F4H / FFH があります (04H の形に入れられない)")
        out += fr
    out.append(0xFF)
    return out


class Packer:
    """MIDI を詰めた形にする (ファーム v0.3 の X1 モードで MIDI に戻す)
         8n kk      ノートオフ (ベロシティの 00 を省く)
         9n kk vv   ノートオン (vv を そのチャンネルの「前のベロシティ」として覚える)
         An kk      ノートオン 前のベロシティで (vv を省く)
         ほか (Bn Cn En, SysEx) は MIDI と同じ。どれもランニングステータスが使える"""
    def __init__(self):
        self.run = 0
        self.vel = [100] * 16           # ファームも X1 で 100 にする
        self.count = {"off": 0, "same": 0, "on": 0}

    def put(self, b, is_sx):
        if is_sx:
            self.run = 0
            return bytes(b)
        st, ch = b[0] & 0xF0, b[0] & 0x0F
        if st == 0x90 and b[2] == 0:
            st = 0x80
        if st == 0x80:
            self.count["off"] += 1
            if self.run == 0x80 | ch:
                return bytes([b[1]])
            if self.run == 0x90 | ch:
                return bytes([b[1], 0])
            self.run = 0x80 | ch
            return bytes([self.run, b[1]])
        if st == 0x90:
            v = vel_round(b[2])
            if v == self.vel[ch]:
                self.count["same"] += 1
                if self.run == 0xA0 | ch:
                    return bytes([b[1]])
                if self.run == 0x90 | ch:
                    return bytes([b[1], v])
                self.run = 0xA0 | ch
                return bytes([self.run, b[1]])
            self.count["on"] += 1
            self.vel[ch] = v
            if self.run == 0x90 | ch:
                return bytes([b[1], v])
            self.run = 0x90 | ch
            return bytes([self.run, b[1], v])
        if self.run == b[0]:
            return bytes(b[1:])
        self.run = b[0]
        return bytes(b)


FIX_BANK = True     # ポケミクに無いバンクを標準に直す  --keep-bank で直さない
OK_BANK = {0, 64, 126, 127}     # そのまま送るバンク MSB (0 = 標準, 64 = 効果音, 126/127 = ドラム)
DROP = set()        # 捨てる SMF チャンネル (0-15)  --drop
VOCAL_DB = 0.0      # ミクを伴奏より何 dB 大きくするか  --vocal
TRIM_HEAD = None    # 最初の音までを この秒数に縮める (None = 縮めない)  --trim-head
BEND_STEP = 0       # ピッチベンドを間引く間隔 (4 分音符/96 単位)  --bend
POLY = {}           # SMF チャンネル (0-15) -> 和音の音の数の上限  --poly


MIKU_EARLY = 12     # ミク (CH1) を早く出す (4 分音符/96。12 = 32 分音符)  --miku-early
OFF_SNAP = 3        # ノートオフを後ろにずらしてまとめる最大の幅 (4 分音符/96)  --off-snap


def snap_offs(outev):
    """ノートオフを、すぐ後ろ (OFF_SNAP 以内) にあるほかのイベントの時刻までずらす
       (音が 1/32 拍ほど長くなるだけで聞こえは変わらない。待ちとバイト数の 2 バイトが減る)"""
    if OFF_SNAP <= 0:
        return outev, 0
    def is_off(e):
        b = e[2]
        return not e[3] and (b[0] & 0xF0 == 0x80 or (b[0] & 0xF0 == 0x90 and b[2] == 0))
    import bisect
    keys = sorted({e[0] for e in outev if not is_off(e)})
    # 同じチャンネル・同じ高さの次のノートオンを越えてはずらさない
    limit = {}
    nxt_on = {}
    for e in reversed(outev):
        if e[3]:
            continue
        b = e[2]
        if is_off(e):
            limit[id(e)] = nxt_on.get((b[0] & 0x0F, b[1]), 1 << 30)
        elif b[0] & 0xF0 == 0x90:
            nxt_on[(b[0] & 0x0F, b[1])] = e[0]
    keyset = set(keys)
    moved = 0
    for e in outev:
        if is_off(e) and e[0] not in keyset:       # 同じ時刻にほかのイベントがあれば動かさない
            k = bisect.bisect_right(keys, e[0])
            if k < len(keys) and keys[k] - e[0] <= OFF_SNAP and keys[k] <= limit[id(e)]:
                e[0] = keys[k]; moved += 1
    # 残ったノートオフどうしも まとめる (後ろのノートオフの時刻へ)
    offs = sorted({e[0] for e in outev if is_off(e)} - set(keys))
    tgt = {}
    j = 0
    while j < len(offs):
        k = j
        while k + 1 < len(offs) and offs[k + 1] - offs[j] <= OFF_SNAP:
            k += 1
        for x in offs[j:k + 1]:
            tgt[x] = offs[k]
        j = k + 1
    for e in outev:
        if is_off(e) and e[0] in tgt and tgt[e[0]] != e[0] and tgt[e[0]] <= limit[id(e)]:
            e[0] = tgt[e[0]]; moved += 1
    outev.sort(key=lambda e: (e[0], e[1]))
    return outev, moved


def thin_bend(outev):
    """ピッチベンドを間引く
       - 同じ tick に同じチャンネルのベンドが続いたら最後の 1 つだけ (いつも)
       - BEND_STEP > 0 なら、前に残したベンドから BEND_STEP 未満のものを捨てる
         ただし 真ん中 (戻した所)・動きの折り返し (チョーキングの頂点など)・
         ひと続きの最後 (次のベンドまで BEND_STEP 以上空く) は必ず残す"""
    def bend(e):
        b = e[2]
        if e[3] or b[0] & 0xF0 != 0xE0:
            return None
        return b[0] & 0x0F, b[1] | (b[2] << 7)

    idx = {}                            # ch -> [outev の番号]
    for i, e in enumerate(outev):
        bb = bend(e)
        if bb:
            idx.setdefault(bb[0], []).append(i)
    drop = set()
    for ch, lst in idx.items():
        # 同じ tick の続き: 間に同じ CH のほかのイベントが無ければ前のを捨てる
        for a, b in zip(lst, lst[1:]):
            if outev[a][0] == outev[b][0] and not any(
                    not outev[k][3] and outev[k][2][0] & 0x0F == ch for k in range(a + 1, b)):
                drop.add(a)
        if BEND_STEP <= 0:
            continue
        lst = [i for i in lst if i not in drop]
        last_t = None
        for n, i in enumerate(lst):
            t, v = outev[i][0], bend(outev[i])[1]
            nxt = lst[n + 1] if n + 1 < len(lst) else None
            prv = lst[n - 1] if n else None
            turn = False
            if prv is not None and nxt is not None:
                d1 = v - bend(outev[prv])[1]
                d2 = bend(outev[nxt])[1] - v
                turn = d1 * d2 < 0
            end = nxt is None or outev[nxt][0] - t >= BEND_STEP
            if last_t is None or t - last_t >= BEND_STEP or v == 0x2000 or turn or end:
                last_t = t
            else:
                drop.add(i)
    return [e for i, e in enumerate(outev) if i not in drop], len(drop)


def limit_poly(timed, div):
    """POLY のチャンネルの和音を 上から N 音だけにする (ギターのバッキングなど)
       ほぼ同時 (32 分音符以内) に始まる音を 1 つの和音とみなす。ストロークのずれもまとめる"""
    if not POLY:
        return timed, 0
    win = max(1, div // 8)
    drop = set()
    for ch, n in POLY.items():
        ons = [(i, e[0], e[3][1]) for i, e in enumerate(timed)
               if e[2] == "ch" and e[3][0] & 0xF0 == 0x90 and e[3][0] & 0x0F == ch and e[3][2] > 0]
        k = 0
        while k < len(ons):
            j = k
            while j < len(ons) and ons[j][1] - ons[k][1] <= win:
                j += 1
            chord = ons[k:j]
            keep = sorted({p for _, _, p in chord}, reverse=True)[:n]
            used = set()
            for i, _, p in chord:
                if p in keep and p not in used:
                    used.add(p)
                else:
                    drop.add(i)
            k = j
    # 捨てたノートオンに対応するノートオフも捨てる
    out, pend = [], {}
    for i, e in enumerate(timed):
        if e[2] == "ch" and e[3][0] & 0xE0 == 0x80 and (e[3][0] & 0x0F) in POLY:
            ch, p = e[3][0] & 0x0F, e[3][1]
            q = pend.setdefault((ch, p), [])
            if e[3][0] & 0xF0 == 0x90 and e[3][2] > 0:          # ノートオン
                q.append(i in drop)
                if i in drop:
                    continue
            else:                                               # ノートオフ
                if q and q.pop(0):
                    continue
        out.append(e)
    return out, len(drop)


def vocal_gain(db, vmax):
    """ミクを伴奏より db 大きくする時の CC7 の倍率 (ミク, ほか)。vmax = 今のミクの CC7 の最大
       CC7 と音の大きさは 40*log10(CC7/127) dB の関係 (GM の決まり) として計算する"""
    g = 10 ** (db / 40.0)
    if db <= 0:
        return g, 1.0
    up = max(1.0, min(g, 127.0 / max(vmax, 1)))
    return up, up / g


def balance(outev):
    """VOCAL_DB に合わせて 全部のチャンネルの CC7 (音量) を変える
       CC7 の無いチャンネルは 100 とみなし、最初の音の前に入れる
       (outev, 説明)。ミク (CH1) か伴奏のどちらかが無い時は 何もしない"""
    is_on = lambda e: not e[3] and e[2][0] & 0xF0 == 0x90 and e[2][2] > 0
    is_vol = lambda e: not e[3] and e[2][0] & 0xF0 == 0xB0 and e[2][1] == 7
    first, vol = {}, {}
    for k, e in enumerate(outev):
        c = e[2][0] & 0x0F
        if is_on(e):
            first.setdefault(c, k)
        elif is_vol(e):
            vol.setdefault(c, []).append((k, e[2][2]))
    if 0 not in first or len(first) < 2:
        return outev, "!! 音量のバランスは変えていません (ミクの歌と 伴奏の両方がある曲だけ変えられます)"
    add = {c: k for c, k in first.items() if c not in vol or vol[c][0][0] > k}
    tops = {c: max([v for _, v in vol.get(c, [])] + ([100] if c in add else [])) for c in first}
    gv, go = vocal_gain(VOCAL_DB, tops[0])
    new = lambda c, v: 0 if v == 0 else max(1, min(127, int(round(v * (gv if c == 0 else go)))))
    ins = {k: c for c, k in add.items()}
    res = []
    for k, e in enumerate(outev):
        if k in ins:
            c = ins[k]
            res.append([e[0], e[1] - 0.6, bytes([0xB0 | c, 7, new(c, 100)]), False])
        if is_vol(e):
            c = e[2][0] & 0x0F
            e = [e[0], e[1], bytes([e[2][0], 7, new(c, e[2][2])]), False]
        res.append(e)
    info = f"音量: ミクを伴奏より {VOCAL_DB:+g} dB  ミク {tops[0]} -> {new(0, tops[0])}"
    if go != 1.0:
        info += "  伴奏 " + " ".join(f"CH{c + 1}:{tops[c]}->{new(c, tops[c])}" for c in sorted(first) if c)
    return res, info


def big_song(data, fname, name):
    """55296 バイトを超える曲を EMM 用の形 (05H) にする。中身は pmm_main.z80 の先頭の説明を参照"""
    body = data[52:]
    blk = bytearray()
    n = -(-len(body) // (253 * 16)) * 16            # 4096 バイト (16 ブロック) の倍数にそろえる
    for k in range(n):
        b = body[k * 253:k * 253 + 253].ljust(253, b"\0") + bytes([k & 255])
        blk += b + bytes([-sum(b[0::2]) & 255, -sum(b[1::2]) & 255])
    top = bytearray(512)
    top[0:36] = data[0:36]
    top[3], top[36], top[38] = 5, 0xFF, n // 16
    top[64:80] = data[36:52]
    top[80:113] = fname.encode("ascii", "replace")[:32].ljust(33, b"\r")
    return mzt(name, bytes(top)) + bytes(blk)


def trim_head(outev, tempo_at, init_tempo, sec):
    """最初の音が鳴るまでを 約 sec 秒に縮める。それまでの設定は 順番のまま全部残す
       間の待ちを 長い所から縮める (リセットの後の短い待ちなどは なるべく残す)
       ずらす幅は コマ (1/4 拍) の倍数なので、曲の中の拍の位置は変わらない
       (outev, tempo_at, init_tempo, 前の秒, 後の秒, 元の最初の音の tick, 新しい tick)。縮められない時は None"""
    ons = [e[0] for e in outev if not e[3] and e[2][0] & 0xF0 == 0x90 and e[2][2] > 0]
    if not ons:
        return None
    first = min(ons)
    tmap = sorted({0: init_tempo, **tempo_at}.items())

    def at(t):                              # tick -> 秒 (元のテンポ)
        s = 0.0
        for k, (a, tp) in enumerate(tmap):
            b = tmap[k + 1][0] if k + 1 < len(tmap) else t
            if t > a:
                s += (min(t, b) - a) * tp / PPQ / 1e6
        return s
    tempo = [tp for t, tp in tmap if t <= first][-1]    # 最初の音の所のテンポ。頭からこれにそろえる
    tk = tempo / PPQ / 1e6
    ts = sorted({0, first} | {e[0] for e in outev if e[0] < first})
    gaps = [at(b) - at(a) for a, b in zip(ts, ts[1:])]
    new_first = first % FRAME
    while new_first * tk < sec - 1e-9:
        new_first += FRAME
    while True:
        if new_first >= first or new_first * tk >= at(first) - 1e-9:
            return None                     # もう十分短い
        goal, lo, hi = new_first * tk, 0.0, max(gaps)
        for _ in range(60):                 # 待ちの上限を探す
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if sum(min(g, mid) for g in gaps) < goal else (lo, mid)
        step = [max(1, int(min(g, hi) / tk)) for g in gaps]
        rest = new_first - sum(step[:-1])
        if rest >= 1:
            break
        new_first += FRAME                  # 設定の数が多くて入らない時は 少しのばす
    step[-1] = rest
    pos, p = {}, 0
    for t, d in zip(ts, step):
        pos[t] = p
        p += d
    sh = first - new_first
    for e in outev:
        e[0] = pos[e[0]] if e[0] < first else e[0] - sh
    return (outev, {t - sh: tp for t, tp in tempo_at.items() if t > first}, tempo,
            at(first), new_first * tk, first, new_first)


def build(path, miku, no_bend, keep_sysex, lyric=None):
    """時間の単位は 4 分音符の 1/PPQ。テンポは基板へのコマンド (U<マイクロ秒>) で入れる
       lyric = 歌詞の音のリスト (ミク = CH1 のノートオン 1 つに 1 つ)。None なら歌詞を入れない"""
    events, div, fmt, ntrk = read_smf(path)
    timed = tick_to_us(events, div)
    timed = [(e[0],) + t for e, t in zip(events, timed)]    # (SMF tick, us, kind, data)

    timed = [e for e in timed if not (e[2] == "ch" and (e[3][0] & 0x0F) in DROP)]
    timed, npoly = limit_poly(timed, div)
    poly_note = (f"和音を減らした: " + ", ".join(f"CH{c + 1}={n} 音" for c, n in sorted(POLY.items()))
                 + f"  (捨てたノート {npoly})") if POLY else None
    used = set()
    nsx_lyric = False
    for _, _, kind, data in timed:
        if kind == "ch":
            used.add(data[0] & 0x0F)
        elif kind == "sysex" and data[:4] == b"\xF0\x43\x79\x09":
            nsx_lyric = True

    # チャンネルの付け替え (ポケミクの CH1 はミク専用)
    remap = list(range(16))
    note = []
    if miku:
        m = miku - 1
        remap[m], remap[0] = 0, m
        note.append(f"SMF CH{miku} -> ミク (CH1)" + (f" / SMF CH1 -> CH{miku}" if m != 0 else ""))
    elif 0 in used and not nsx_lyric:
        free = [c for c in range(1, 16) if c not in used and c != 9]
        if free:
            remap[0], remap[free[0]] = free[0], 0
            note.append(f"SMF CH1 -> CH{free[0] + 1} (ミクにならないように)")
        else:
            note.append("!! 空きチャンネルが無いので SMF CH1 がミクになります")

    if poly_note:
        note.append(poly_note)
    outev = []                  # (tick, 順番, バイト列, SysEx か)
    tempo_at = {}               # tick -> テンポ (4 分音符のマイクロ秒)
    stats = {"notes": 0, "dropped": 0}

    def put(t, b, is_sysex=False):
        outev.append([t, len(outev), bytes(b), is_sysex])

    # CH10 はドラムに固定 (XG 系のポケミクは CH10 にバンク選択 0 が来るとピアノになる)
    put(0, bytes([0xB9, 0, 127]))
    put(0, bytes([0xB9, 32, 0]))
    drum_bank = 0
    bank_msb, bank_chs = {}, {}              # CH -> 今のバンク MSB / 直したバンク {CH: {番号}}
    if FIX_BANK:
        # バンクの指定が無いチャンネルは 標準の 0 にしておく
        # (前に演奏した曲のバンクが ポケミクに残っていると 鳴らないことがある)
        on, has = set(), set()
        for _, _, kind, data in timed:
            if kind == "ch":
                if data[0] & 0xF0 == 0x90 and data[2]:
                    on.add(remap[data[0] & 0x0F])
                elif data[0] & 0xF0 == 0xB0 and data[1] == 0:
                    has.add(remap[data[0] & 0x0F])
        for c in sorted(on - has - {0, 9}):
            put(0, bytes([0xB0 | c, 0, 0]))
            put(0, bytes([0xB0 | c, 32, 0]))
    note_first, note_last = [None], [0]      # 最初のノートオン / 最後のノート (CG を動かす範囲)

    for tick, us, kind, data in timed:
        t = int(round(tick * PPQ / div))
        if kind == "meta":
            if data[0] == 0x51 and len(data[1]) == 3:
                tempo_at[t] = (data[1][0] << 16) | (data[1][1] << 8) | data[1][2]
            continue
        if kind == "ch":
            st, typ, ch = data[0], data[0] & 0xF0, remap[data[0] & 0x0F]
            body = data[1:]
            if typ == 0x80:                                 # ノートオフ -> ベロシティ 0
                typ, body = 0x90, bytes([body[0], 0])
            if typ == 0x90:
                if body[1]:
                    stats["notes"] += 1
                    if note_first[0] is None:
                        note_first[0] = t
                note_last[0] = max(note_last[0], t)
            elif typ == 0xB0:
                if body[0] not in KEEP_CC:
                    stats["dropped"] += 1; continue
                if ch == 9 and body[0] in (0, 32):            # CH10 のバンク選択は捨てる
                    drum_bank += 1; continue
                if FIX_BANK and body[0] == 0:
                    bank_msb[ch] = body[1]
                    if body[1] not in OK_BANK:                # ポケミクに無いバンク -> 標準の 0
                        bank_chs.setdefault(ch, set()).add(body[1])
                        if ch != 0:                           # (CH1 はミクなので 送らない)
                            put(t, bytes([typ | ch, 0, 127 if body[1] == 120 else 0]))
                            put(t, bytes([typ | ch, 32, 0]))
                        continue
                if FIX_BANK and body[0] == 32 and bank_msb.get(ch, 0) not in OK_BANK:
                    continue
            elif typ == 0xE0:
                if no_bend is True or (no_bend and (data[0] & 0x0F) in no_bend):
                    stats["dropped"] += 1; continue
            elif typ in (0xA0, 0xD0):
                stats["dropped"] += 1; continue
            put(t, bytes([typ | ch]) + body)
        elif kind == "sysex":
            if not data.startswith(b"\xF0"):
                stats["dropped"] += 1; continue
            if not (keep_sysex or data[1:2] in (b"\x43", b"\x7E", b"\x7F")):
                stats["dropped"] += 1; continue
            if not data.endswith(b"\xF7"):
                data = data + b"\xF7"
            put(t, data, True)

    def ucmd(tempo):
        return f"U{max(200, round(tempo / PPQ))}\r".encode("ascii")

    init_tempo = tempo_at.pop(0, 500000)
    outev.sort(key=lambda e: (e[0], e[1]))
    if VOCAL_DB:
        outev, vinfo = balance(outev)
        note.append(vinfo)
    outev, nthin = thin_bend(outev)
    outev, nsnap = snap_offs(outev)
    if nsnap:
        note.append(f"ノートオフを {OFF_SNAP}/96 拍以内でずらしてまとめた: {nsnap} 個")
    if nthin:
        note.append(f"ピッチベンドを間引いた: {nthin} 個" + (f" (間隔 {BEND_STEP}/96 拍)" if BEND_STEP else " (同じ時刻の重なり)"))
    ch1 = ch1_notes(outev)
    lyr_info = None
    if lyric is not None:
        outev, lyr_info = add_lyrics(outev, ch1, lyric)
        outev.sort(key=lambda e: (e[0], e[1]))

    # ミク (CH1) は続けて歌う音だけ 声が出るのが遅れるので、その音だけ前に出す
    if MIKU_EARLY and ch1:
        outev, nearly = miku_early(outev)
        if nearly:
            note.append(f"ミク (CH1) の続けて歌う音 {nearly} 個を {MIKU_EARLY}/96 拍 早く出す (休符の後の歌いだしはそのまま)")

    # 歌詞の送り方 (--lyric-send)
    if lyric is not None and LYRIC_SEND != "now":
        outev, linfo = relyric(outev)
        note.append(linfo)

    # 頭の無音を縮める (歌詞テキスト用の ch1 は 元の時刻のまま = 小節番号は変わらない)
    head_cut = 0.0
    if TRIM_HEAD is not None:
        r = trim_head(outev, tempo_at, init_tempo, TRIM_HEAD)
        if r:
            outev, tempo_at, init_tempo, s0, s1, t0, t1 = r
            head_cut = s0 - s1
            note_first[0] = max(t1, note_first[0] - t0 + t1)
            note_last[0] = max(note_first[0], note_last[0] - t0 + t1)
            note.append(f"頭の無音を縮めた: 最初の音まで {s0:.2f} 秒 -> {s1:.2f} 秒 (設定は残した)")
        else:
            note.append("頭の無音は もう十分短いので 縮めていません")

    # tick ごとにまとめる (ランニングステータス)
    # 同じ tick の中はチャンネルごとに並べ替えて、ステータスを省ける所を増やす
    # (同じチャンネルの中の順番は変えない。歌詞の SysEx は CH1 の仲間。
    #  ほかの SysEx がある tick は並べ替えない)
    def is_lyric(b):
        return b[:6] == b"\xF0\x43\x79\x09\x11\x0A"

    def ch_of(e):
        return 0 if e[3] else e[2][0] & 0x0F

    ordered, k, run_ch = [], 0, -1
    while k < len(outev):
        j = k
        while j < len(outev) and outev[j][0] == outev[k][0]:
            j += 1
        grp = outev[k:j]
        if all(not e[3] or is_lyric(e[2]) for e in grp):
            grp.sort(key=lambda e: (ch_of(e) != run_ch, ch_of(e)))     # 安定ソート
        ordered += grp
        last = grp[-1]
        run_ch = -1 if (last[3] and not is_lyric(last[2])) else ch_of(last)
        k = j
    outev = ordered

    frames = {}
    if PLAIN:
        run = 0
        for t, _, b, is_sx in outev:
            fr = frames.setdefault(t, bytearray())
            if is_sx:
                fr += b
                run = 0
            elif b[0] == run:
                fr += b[1:]
            else:
                fr += b
                run = b[0]
    else:
        enc = Packer()
        for t, _, b, is_sx in outev:
            frames.setdefault(t, bytearray()).extend(enc.put(b, is_sx))
        stats["packer"] = enc.count
    for t in tempo_at:
        frames.setdefault(t, bytearray())

    # 曲データにする
    out = bytearray()
    if not PLAIN:
        out = pack04(frames, tempo_at, ucmd)
        frames = {}
    prev = 0
    for t in sorted(frames if PLAIN else []):
        chunks = []
        if t in tempo_at:
            c = ucmd(tempo_at[t])
            chunks.append(bytes([0x80 | len(c)]) + c)      # 81-8FH: 基板へのコマンド
        fr = frames[t]
        for k in range(0, len(fr), 64):
            chunks.append(bytes([len(fr[k:k + 64])]) + fr[k:k + 64])
        d = t - prev
        prev = t
        for n, ch in enumerate(chunks):
            dd = d if n == 0 else 0
            while dd > 0x7EFF:                              # 長すぎる待ちは分ける
                out += bytes([0xFE, 0xFF, 0])
                dd -= 0x7EFF
            if dd < 0x80:
                out.append(dd)
            else:
                out += bytes([0x80 | (dd >> 8), dd & 0xFF])
            out += ch
    if PLAIN:
        out.append(0xFF)
    length_s = max(0.0, timed[-1][1] / 1e6 - head_cut) if timed else 0
    if bank_chs:
        note.append("ポケミクに無い音色のバンクを標準に直した: "
                    + ", ".join(f"CH{c + 1} ({'/'.join(map(str, sorted(v)))})" for c, v in sorted(bank_chs.items())))
    if drum_bank:
        note.append(f"CH10 のバンク選択 {drum_bank} 個を捨ててドラムに固定")
    # 曲のテンポ = 最初のノートから最後のノートまでで いちばん長く続くテンポ
    # (頭の設定だけの小節が 120 BPM のままの曲などがあるので、最初のテンポとは限らない)
    tmap = sorted([(0, init_tempo)] + list(tempo_at.items()))
    a0 = note_first[0] if note_first[0] is not None else 0
    a1 = note_last[0] if note_last[0] is not None else (tmap[-1][0] + 1)
    dur = {}
    for k, (t, tp) in enumerate(tmap):
        t_end = tmap[k + 1][0] if k + 1 < len(tmap) else max(a1, t)
        lo, hi = max(t, a0), min(t_end, a1)
        if hi > lo:
            dur[tp] = dur.get(tp, 0) + hi - lo
    stats["main_tempo"] = max(dur, key=dur.get) if dur else init_tempo
    return (bytes(out), stats, note, length_s, fmt, ntrk, div, ucmd(init_tempo), init_tempo,
            len(tempo_at), note_first[0], note_last[0], ch1, lyr_info)


# ---------------------------------------------------------------------------
# 歌詞 (ミク = CH1)
# ---------------------------------------------------------------------------
def lyric_sysex(code):
    """歌詞スロット 0 に 1 文字書く (次のノートオンでこの文字を歌う)"""
    return bytes([0xF0, 0x43, 0x79, 0x09, 0x11, 0x0A, 0x00, code, 0xF7])


LYRIC_SEND = "preset"  # 歌詞の送り方  preset / now  --lyric-send
MIKU_REST = 24      # 前の音との間がこれ以上 (16 分音符) なら「休符の後」とみなす


def relyric(outev):
    """歌詞をまとめて送る (preset)
         64 文字までまとめて送り、ノートオンごとにポケミクが自分で次の文字へ進む。
         音ごとに 1 文字ずつ送るとリズムがばらつくため (鍵盤で弾くのと同じ形にする)。
         次の 64 文字は かたまりの最後の音と次の音の 間の真ん中で送る
         (ノートオンの直後に書くと、ポケミクが読む位置を進めるのとぶつかって 1 文字ずれる)"""
    def is_lyr(e):
        return e[3] and e[2][:6] == b"\xF0\x43\x79\x09\x11\x0A"
    def is_on(e):
        return not e[3] and e[2][0] == 0x90 and e[2][2] > 0
    ons, codes, pend, last = [], [], None, 0x00
    rest = []
    for e in outev:
        if is_lyr(e):
            pend = e[2][7]
            continue
        rest.append(e)
        if is_on(e):
            if pend is not None:
                last = pend
            ons.append(e)
            codes.append(last)          # 歌詞が尽きた所は 最後の文字のくり返し
            pend = None
    if not ons:
        return outev, "歌詞の送り方: (ミクの音なし)"
    add = []
    if True:
        k, nchunk = 0, 0
        while k < len(ons):
            n = min(64, len(ons) - k)
            if k + n < len(ons):        # なるべく休符の前で区切る (かたまりの後ろ 16 音の中で)
                best = None
                for m in range(n, max(n - 16, 1), -1):
                    a, b = ons[k + m - 1], ons[k + m]
                    if b[0] - a[0] >= 48:
                        best = m
                        break
                n = best or n
            chunk = bytes([0xF0, 0x43, 0x79, 0x09, 0x11, 0x0A, 0x00]) + bytes(codes[k:k + n]) + b"\xF7"
            if k == 0:
                add.append([ons[0][0], ons[0][1] - 0.5, chunk, True])
            else:
                a, b = ons[k - 1], ons[k]
                if b[0] - a[0] >= 2:
                    add.append([(a[0] + b[0]) // 2, -1, chunk, True])
                else:                   # 間が無い時は 次の音の直前
                    add.append([b[0], b[1] - 0.5, chunk, True])
            k += n
            nchunk += 1
        info = f"歌詞: {len(ons)} 音分を {nchunk} 回に分けて まとめて送る"
    new = rest + add
    new.sort(key=lambda e: (e[0], e[1]))
    return new, info


def miku_early(outev):
    """CH1 の、前の音から続けて歌う音 (間が MIKU_REST 未満) を MIKU_EARLY だけ前に出す
       一緒に動かすもの: その音の歌詞 SysEx・同じ時刻の CH1 のイベント
       前の音のノートオフが新しい時刻より後ろなら、新しい時刻まで前に出す (前の音が少し短くなる)"""
    def ch1(e):
        return not e[3] and e[2][0] & 0x0F == 0
    def is_on(e):
        return ch1(e) and e[2][0] & 0xF0 == 0x90 and e[2][2] > 0
    def is_off(e):
        return ch1(e) and (e[2][0] & 0xF0 == 0x80 or (e[2][0] & 0xF0 == 0x90 and e[2][2] == 0))
    def is_lyr(e):
        return e[3] and e[2][:6] == b"\xF0\x43\x79\x09\x11\x0A"

    last_off = None
    sounding = 0
    prev_new = 0
    prev_t = None
    moved = 0
    plan = []                           # (ノートオンの tick, 新しい tick)
    for e in outev:
        if is_off(e):
            sounding = max(0, sounding - 1)
            last_off = e[0]
        elif is_on(e):
            t = e[0]
            sounding += 1
            if plan and plan[-1][0] == t or prev_t == t:   # 和音 (同じ時刻のノートオン) は 1 回だけ
                continue
            prev_t = t
            cont = sounding > 1 or (last_off is not None and t - last_off < MIKU_REST)
            nt = max(prev_new, t - MIKU_EARLY) if cont else t
            if nt < t:
                plan.append((t, nt))
            prev_new = nt
    if not plan:
        return outev, 0
    for t, nt in plan:
        grp = [e for e in outev if e[0] == t and (ch1(e) or is_lyr(e)) and not is_off(e)]
        if not grp:
            continue
        first = min(e[1] for e in grp)
        for e in grp:
            e[0] = nt
        for e in outev:                 # 前の音のノートオフ
            if is_off(e) and nt < e[0] <= t:
                e[0] = nt
                e[1] = min(e[1], first - 0.5)
        moved += 1
    outev.sort(key=lambda e: (e[0], e[1]))
    return outev, moved


def ch1_notes(outev):
    """CH1 のノートオン: [(outev の番号, tick, ノート番号, 終わりの tick)]"""
    res = []
    for i, (t, _, b, sx) in enumerate(outev):
        if sx or b[0] != 0x90 or b[2] == 0:
            continue
        end = None
        for t2, _, b2, sx2 in outev[i + 1:]:
            if not sx2 and b2[0] == 0x90 and b2[1] == b[1] and b2[2] == 0:
                end = t2
                break
        res.append((i, t, b[1], end if end is not None else t + PPQ))
    return res


def add_lyrics(outev, ch1, tokens):
    """CH1 のノートオンの前に歌詞の SysEx を入れる
         *     = その音は歌わない (ノートオンを消す)
         -     = 前の音の母音を伸ばす
         2gin  = 音符を N 等分して前から音節を当てる (最後の音節は残りを伸ばす)"""
    drop = set()
    add = []
    prev = "a"
    split = short = 0
    for k, (i, t, nn, end) in enumerate(ch1):
        if k >= len(tokens):
            break
        tok = tokens[k]
        seq = outev[i][1]
        vel = outev[i][2][2]
        if tok == "*":
            drop.add(i)
            continue
        if tok == "-":
            add.append([t, seq - 0.5, lyric_sysex(v4c2pmk.vowel_code(prev)), True])
            continue
        c = v4c2pmk.parse_compound(tok)
        if not c:
            add.append([t, seq - 0.5, lyric_sysex(v4c2pmk.syllable_code(tok)), True])
            prev = tok
            continue
        n, syls = c
        part = (end - t) // n
        if part < 1:
            short += 1
            add.append([t, seq - 0.5, lyric_sysex(v4c2pmk.syllable_code(syls[0])), True])
            prev = syls[0]
            continue
        add.append([t, seq - 0.5, lyric_sysex(v4c2pmk.syllable_code(syls[0])), True])
        for j, syl in enumerate(syls[1:], 1):           # 同じ高さで 止めて すぐ次の文字
            tj = t + j * part
            add.append([tj, seq + 0.1, bytes([0x90, nn, 0]), False])
            add.append([tj, seq + 0.2, lyric_sysex(v4c2pmk.syllable_code(syl)), True])
            add.append([tj, seq + 0.3, bytes([0x90, nn, vel]), False])
        prev = syls[-1]
        split += 1
    new = [e for k, e in enumerate(outev) if k not in drop] + add
    return new, {"rest": len(drop), "split": split, "short": short, "used": min(len(tokens), len(ch1))}


def channel_report(path):
    """チャンネルごとのノート数と、同じ音を重ねているチャンネルを表示する"""
    events, div, fmt, ntrk = read_smf(path)
    notes, prog = {}, {}
    for e in events:
        if e[3] != "ch":
            continue
        d = e[4]; ch = d[0] & 0x0F; typ = d[0] & 0xF0
        if ch in DROP:
            continue
        if typ == 0x90 and d[2] > 0:
            notes.setdefault(ch, []).append((e[0], d[1]))
        elif typ == 0xC0 and ch not in prog:
            prog[ch] = d[1]
    total = sum(len(v) for v in notes.values())
    print(f"   チャンネルごとのノート数 (全部で {total}):")
    for ch in sorted(notes):
        pg = f"音色 {prog[ch] + 1:3d}" if ch in prog else "        "
        same = [c for c in sorted(notes) if c < ch and notes[c] == notes[ch]]
        dup = f"  <- CH{same[0] + 1} と同じ音符 (音色違いの重ね)" if same else ""
        print(f"     CH{ch + 1:2d} {pg}  {len(notes[ch]):5d}{dup}")


def mzt(name, data):
    h = bytearray(128)
    h[0] = 0x01
    nm = name.encode("ascii", "replace")[:16] + b"\x0d"
    h[1:1 + len(nm)] = nm
    for i in range(1 + len(nm), 18):
        h[i] = 0x20
    h[0x12] = len(data) & 0xFF;     h[0x13] = len(data) >> 8
    h[0x14] = SONG_TOP & 0xFF;      h[0x15] = SONG_TOP >> 8
    # 実行 12A0H: モニタの L で読んだ後、PMM プレーヤーのメニューに戻る
    h[0x16] = PLAYER_START & 0xFF;  h[0x17] = PLAYER_START >> 8
    return bytes(h) + data


def song_name(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    if stem.upper().startswith("PMM-"):
        stem = stem[4:]
    return stem


NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
BAR = PPQ * 4                # 1 小節 (拍子の指定が無い時は 4/4)
SIGMAP = [(0, 1, BAR, 4, 4)]  # (始まりの tick, その小節番号, 1 小節の長さ, 分子, 分母)  拍子の変化


def make_sigmap(path):
    """SMF の拍子 (FF 58) から 小節の区切りを作る"""
    global SIGMAP
    events, div, fmt, ntrk = read_smf(path)
    sigs = {}
    for e in events:
        if e[3] == "meta" and e[4][0] == 0x58 and len(e[4][1]) >= 2:
            num, den = e[4][1][0], 1 << e[4][1][1]
            sigs[round(e[0] * PPQ / div)] = (num, den)
    m = [(0, 1, BAR, 4, 4)]
    for t in sorted(sigs):
        num, den = sigs[t]
        st, bar, ln, pn, pd = m[-1]
        if (num, den) == (pn, pd):              # 同じ拍子の書き直しは無視
            continue
        nb = bar + (t - st + ln - 1) // ln     # 拍子が変わる所は 新しい小節の頭
        if t == st:
            m[-1] = (st, bar, PPQ * 4 * num // den, num, den)
        else:
            m.append((t, nb, PPQ * 4 * num // den, num, den))
    SIGMAP = m


def bar_of(t):
    for st, bar, ln, num, den in reversed(SIGMAP):
        if t >= st:
            return bar + (t - st) // ln
    return 1


def note_name(n):
    return f"{NOTE_NAMES[n % 12]}{n // 12 - 1}"


def write_lyric_txt(dst, name, ch1):
    """ミク (CH1) の音符を小節ごとに並べた、空の歌詞テキストを作る"""
    lines = [f"# {name} 歌詞  (1 行 = 1 小節。各小節の「# 小節 | 音符」の下の空いた行に歌詞を書く)"] \
        + v4c2pmk.LYRIC_REFERENCE
    bars = {}
    for i, t, nn, end in ch1:
        bars.setdefault(bar_of(t), []).append(nn)
    changes = [(bar, f"{num}/{den}") for st, bar, ln, num, den in SIGMAP if st > 0]
    for bar in sorted(bars):
        while changes and changes[0][0] <= bar:          # 拍子が変わる所に しるし
            b, sig = changes.pop(0)
            lines.append(f"# ---- {b} 小節から {sig} 拍子 ----")
        lines.append(f"# {bar} | " + " ".join(note_name(n) for n in bars[bar]))
        lines.append("")
    open(dst, "w", encoding="utf-8").write("\n".join(lines) + "\n")


def check_bars(ch1, lbars):
    cnt = {}
    for i, t, nn, end in ch1:
        cnt[bar_of(t)] = cnt.get(bar_of(t), 0) + 1
    return [(b, cnt.get(b, 0), n) for b, n in lbars if cnt.get(b, 0) != n]


def main():
    args = sys.argv[1:]
    miku, no_bend, keep_sysex, lyric_path = None, False, False, None
    if "--miku" in args:
        i = args.index("--miku"); miku = int(args[i + 1]); del args[i:i + 2]
    if "--lyric" in args:
        i = args.index("--lyric"); lyric_path = args[i + 1]; del args[i:i + 2]
    global PLAIN, VEL_LEVELS
    if "--plain" in args:
        args.remove("--plain"); PLAIN = True
    if "--vel" in args:
        i = args.index("--vel"); VEL_LEVELS = int(args[i + 1]); del args[i:i + 2]
    global OFF_SNAP, MIKU_EARLY, LYRIC_SEND
    if "--lyric-send" in args:
        i = args.index("--lyric-send"); LYRIC_SEND = args[i + 1]; del args[i:i + 2]
        if LYRIC_SEND not in ("now", "preset"):
            raise SystemExit("--lyric-send は preset / now")
    if "--miku-early" in args:
        i = args.index("--miku-early"); MIKU_EARLY = int(args[i + 1]); del args[i:i + 2]
    if "--off-snap" in args:
        i = args.index("--off-snap"); OFF_SNAP = int(args[i + 1]); del args[i:i + 2]
    global FIX_BANK, VOCAL_DB, TRIM_HEAD
    if "--trim-head" in args:
        i = args.index("--trim-head"); TRIM_HEAD = max(0.0, float(args[i + 1])); del args[i:i + 2]
    if "--vocal" in args:
        i = args.index("--vocal"); VOCAL_DB = float(args[i + 1]); del args[i:i + 2]
    if "--keep-bank" in args:
        args.remove("--keep-bank"); FIX_BANK = False
    if "--bend" in args:
        global BEND_STEP
        i = args.index("--bend"); BEND_STEP = int(args[i + 1]); del args[i:i + 2]
    if "--poly" in args:
        i = args.index("--poly")
        spec = args[i + 1]
        chs, _, n = spec.partition(":")
        for c in chs.split(","):
            if c.strip():
                POLY[int(c) - 1] = int(n) if n else 3
        del args[i:i + 2]
    if "--drop" in args:
        i = args.index("--drop")
        DROP.update(int(c) - 1 for c in args[i + 1].split(",") if c.strip())
        del args[i:i + 2]
    if "--no-bend" in args:
        i = args.index("--no-bend")
        if i + 1 < len(args) and re.fullmatch(r"[0-9,]+", args[i + 1]):
            no_bend = {int(c) - 1 for c in args[i + 1].split(",") if c}   # そのチャンネルだけ
            del args[i:i + 2]
    for flag in ("--no-bend", "--keep-sysex"):
        if flag in args:
            args.remove(flag)
            if flag == "--no-bend": no_bend = True
            if flag == "--keep-sysex": keep_sysex = True
    if not args:
        print(__doc__)
        input("Enter で終了")
        return
    path = args[0]

    tokens, lbars, lunknown = None, None, []
    if lyric_path:
        tokens, lunknown, lbars, _ = v4c2pmk.read_lyric_txt(lyric_path)

    (song, stats, note, length_s, fmt, ntrk, div, cmd, tempo0, ntempo, first_on, last_off,
     ch1, lyr_info) = build(path, miku, no_bend, keep_sysex, tokens)
    make_sigmap(path)
    # CG を動かす範囲 (コマ = 1/4 拍 = 24)。ノートが無ければ動かさない
    if first_on is None:
        cg_start, cg_end = 0xFFFF, 0
    else:
        cg_start = first_on // FRAME
        cg_end = min(0xFFFF, -(-last_off // FRAME) + 1)

    title = song_name(path).upper().encode("ascii", "replace")[:15]
    if len(cmd) > 11:
        raise SystemExit("テンポのコマンドが長すぎます")
    # +20 最初のテンポのコマンド (8 バイトまで) / +28 曲のテンポ (BPM の文字。プレーヤーの T の基準)
    cmdf = cmd.ljust(8, b"\x00")
    if len(cmdf) == 8:
        cmdf += str(min(400, max(20, round(60e6 / stats["main_tempo"])))).encode().ljust(4, b"\x00")
    head = ((b"PMM\x02" if PLAIN else b"PMM\x04") + title.ljust(16, b"\x00") + cmdf.ljust(12, b"\x00")
            + bytes([cg_start & 0xFF, cg_start >> 8, cg_end & 0xFF, cg_end >> 8]))
    data = head + song

    name = "PMM-" + song_name(path)
    folder = os.path.dirname(os.path.abspath(path))
    dst = os.path.join(folder, name + ".mzt")
    big = len(data) > SONG_MAX
    if big and (data[3] != 4 or len(data) - 52 > BIG_MAX):
        if data[3] != 4:
            print(f"!! 曲データが {len(data)} バイトで、入るのは {SONG_MAX} バイトまでです。mzt は作りませんでした")
            print("   「古いファーム用 (--plain)」を外すと EMM 用の大きい曲として作れます")
        else:
            print(f"!! 曲データが {len(data)} バイトで、EMM に入る {BIG_MAX} バイトも超えています。mzt は作りませんでした")
        channel_report(path)
        print("   小さくする方法:  --no-bend (ピッチベンドを捨てる)  /  --drop 11,12 (そのチャンネルを捨てる)")
        if len(sys.argv) <= 2:
            input("Enter で終了")
        return
    open(dst, "wb").write(big_song(data, os.path.basename(dst), name.upper()) if big else mzt(name.upper(), data))

    last = SONG_TOP + len(data) - 1
    print(f"入力 : {path}  (SMF format {fmt}, トラック {ntrk}, 分解能 {div})")
    print(f"出力 : {dst}")
    if big:
        print(f"大きさ: {len(data)} バイト  ★ 大きい曲 (EMM 用)。PMM-PLAYER Ver0.3 以上と 偽RAMFILE が必要です")
        print(f"        EMM 無しで鳴らすには あと {len(data) - SONG_MAX} バイト "
              f"({(len(data) - SONG_MAX) * 100 // len(data) + 1}%) 減らして {SONG_MAX} バイトまでにしてください")
    else:
        print(f"番地 : {SONG_TOP:04X}-{last:04X} ({len(data)} バイト / 入るのは {SONG_MAX} バイトまで)")
    print(f"長さ : {int(length_s // 60)} 分 {length_s % 60:.1f} 秒   ノート {stats['notes']}   "
          f"捨てたイベント {stats['dropped']}")
    if cg_start != 0xFFFF:
        print(f"CG   : {cg_start / 4:.2f} 拍目から {cg_end / 4:.2f} 拍目まで動かす (最初と最後のノート)")
    print(f"テンポ: 曲のテンポ {60e6 / stats['main_tempo']:.1f} BPM  最初 {60e6 / tempo0:.1f} BPM" + (f"  途中で {ntempo} 回変わる" if ntempo else "")
          + f"   (時間の単位 4 分音符/{PPQ})")
    for n in note:
        print("CH   : " + n)
    if "packer" in stats:
        pc = stats["packer"]
        print(f"詰め : ノートオフ {pc['off']} (00 を省く)   前と同じベロシティ {pc['same']}   "
              f"ベロシティあり {pc['on']}   (ベロシティ " + (f"{VEL_LEVELS} 段階)" if VEL_LEVELS else "丸めない)"))

    # 歌詞
    over = sum(1 for k, (i, t, nn, end) in enumerate(ch1) if k and t < ch1[k - 1][3])
    if ch1:
        print(f"ミク : CH1 の音符 {len(ch1)} 個" + (f"   (重なっている音 {over} 個。ミクは単音)" if over else ""))
    if lyr_info:
        print(f"歌詞 : {len(tokens)} 音 / 使ったのは {lyr_info['used']}   歌わない * {lyr_info['rest']}"
              f"   分割 {lyr_info['split']}" + (f"   (短すぎて分割できない {lyr_info['short']})" if lyr_info['short'] else ""))
        if len(tokens) < len(ch1):
            print(f"注意 : 歌詞が {len(ch1) - len(tokens)} 音足りません (残りの音符は最後の文字のまま歌う)")
        for ln, t, _ in lunknown:
            print(f"!! {ln} 行目の「{t}」が読めないので * にしました")
        if lbars:
            bad = check_bars(ch1, lbars)
            if bad:
                print("!! 音符と歌詞の数が合わない小節 (最初の所から直す):")
                for b, nn, nl in bad[:10]:
                    print(f"   {b:3d} 小節: 音符 {nn} / 歌詞 {nl}")
                if len(bad) > 10:
                    print(f"   ほか {len(bad) - 10} 小節")
            else:
                print("小節 : 音符と歌詞の数は全部の小節で合っています")
    elif ch1 and miku:
        tdst = os.path.join(folder, name + "_LYRIC.txt")
        if os.path.exists(tdst):
            print(f"歌詞 : 入れていません。歌詞テキストがあります -> --lyric \"{tdst}\"")
        else:
            write_lyric_txt(tdst, name, ch1)
            print(f"歌詞 : 入れていません。歌詞テキストのひな形を作りました: {tdst}")
            print("       歌詞を書いて  --lyric にこのファイルを指定して もう一度変換")
    elif ch1:
        print("歌詞 : なし (CH1 の音はミクの声で鳴ります。歌わせない時は 空きチャンネルを作る)")
    else:
        print("歌詞 : なし (インスト。ミクは歌いません)")
    if len(sys.argv) <= 2:
        input("Enter で終了")


if __name__ == "__main__":
    main()
