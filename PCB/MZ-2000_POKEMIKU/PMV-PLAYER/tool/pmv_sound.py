# -*- coding: utf-8 -*-
"""
pmv_sound.py  -  PMM の曲と動画の音を鳴らす / 頭の位置を自動で合わせる       作成日: 2026-12-24
  曲は ポケミクの音ではなく、タイミングを見るための簡単な音で鳴らす
  必要: numpy av (av は動画の音を読む時だけ)
"""
import ctypes
import time
import numpy as np
import pmv_core as core

RATE = 22050


# ---------------------------------------------------------------- 曲 -> 音符 -> 音
def notes(song):
    """[(始まり秒, 終わり秒, CH 0-15, 音の高さ, 強さ 0-127, その時の音量 0-127)]"""
    n1 = (0x80, 0xA0, 0xC0, 0xD0) if song.packed else (0xC0, 0xD0)      # データが 1 バイトの命令
    out, on, vol, exp, lastv = [], {}, [100] * 16, [127] * 16, [100] * 16
    st, d0, sx = 0, None, False
    us, last, sec = song.tempo_us, 0, 0.0

    def off(c, n, t):
        if (c, n) in on:
            a, v, w = on.pop((c, n))
            out.append((a, max(t, a + 0.03), c, n, v, w))
    for t, k, b in song.events:
        now = sec + (t - last) * us / 1e6
        if k == "c":
            if b[:1] == b"U":
                sec, last, us = now, t, core._us(b, us)
            continue
        for x in b:
            if sx:
                sx = x != 0xF7
                continue
            if x == 0xF0:
                sx, st = True, 0
                continue
            if x & 0x80:
                st, d0 = x, None
                continue
            if not st:
                continue
            h, c = st & 0xF0, st & 15
            if h in n1:
                a, v = x, None
            elif d0 is None:
                d0 = x
                continue
            else:
                a, v, d0 = d0, x, None
            if h == 0x80 or h == 0x90 and v == 0:
                off(c, a, now)
            elif h == 0x90 or h == 0xA0 and song.packed:    # An kk = 前と同じ強さで鳴らす
                if v:
                    lastv[c] = v
                off(c, a, now)
                on[c, a] = (now, lastv[c], vol[c] * exp[c] / 127.0)
            elif h == 0xB0 and a == 7:
                vol[c] = v
            elif h == 0xB0 and a == 11:
                exp[c] = v
            elif h == 0xB0 and a in (120, 123):
                for q in [q for q in on if q[0] == c]:
                    off(c, q[1], now)
    end = core.ticks_to_time(song, song.end)
    for q in list(on):
        off(q[0], q[1], end)
    return sorted(out)


def synth(song, rate=RATE):
    """曲を簡単な音で作る (float32 -1..1)"""
    total = int((song.seconds() + 0.5) * rate)
    y = np.zeros(total + rate * 4, np.float32)
    noise = np.random.RandomState(1).uniform(-1, 1, rate).astype(np.float32)
    hiss = np.diff(noise, append=0).astype(np.float32) * 0.6
    for a, e, c, n, v, w in notes(song):
        g = (v / 127.0) * (w / 127.0) ** 1.5
        i = int(a * rate)
        if c == 9:                                  # ドラム
            if n in (35, 36, 41, 43, 45, 47, 48, 50):
                q = np.arange(int(rate * 0.16), dtype=np.float32) / rate
                f = 50 if n < 40 else 70 + (n - 41) * 8
                s = np.sin(2 * np.pi * (f * q + 2.0 * (1 - np.exp(-q * 40)))) * np.exp(-q * 22) * 0.9
            elif n in (37, 38, 39, 40):
                m = int(rate * 0.12)
                s = noise[:m] * np.exp(-np.arange(m, dtype=np.float32) / rate * 35) * 0.5
            else:
                m = int(rate * (0.3 if n in (46, 49, 51, 52, 55, 57, 59) else 0.05))
                s = hiss[:m] * np.exp(-np.arange(m, dtype=np.float32) / rate * (12 if m > rate * .1 else 70)) * 0.35
        else:
            m = int(min(e - a, 8.0) * rate) + int(rate * 0.03)
            q = np.arange(m, dtype=np.float32) / rate
            f = 440.0 * 2 ** ((n - 69) / 12.0)
            s = np.zeros(m, np.float32)
            for h, u in ((1, 1.0), (2, 0.45), (3, 0.3), (4, 0.15)):
                if f * h < rate * 0.45:
                    s += u * np.sin(2 * np.pi * f * h * q)
            s *= np.minimum(1, q * 250) * np.minimum(1, (m / rate - q) * 40)
            s *= 0.32 if c == 0 else 0.16 * (0.35 + 0.65 * np.exp(-q * 4))
        s = s[:len(y) - i]
        y[i:i + len(s)] += s * g
    y = y[:total]
    p = np.percentile(np.abs(y), 99.9) if total else 0
    return np.tanh(y / p * 0.8).astype(np.float32) if p > 0 else y


# ---------------------------------------------------------------- 動画の音
def movie_audio(path, rate=RATE):
    """動画の音 (float32、動画の 0 秒から)。音が無い時は None"""
    import av
    with av.open(path) as f:
        if not f.streams.audio:
            return None
        base = 0.0                                  # 絵の 1 コマ目を 0 秒とする
        if f.streams.video:
            v = f.streams.video[0]
            if v.start_time is not None:
                base = float(v.start_time * v.time_base)
        rs = av.AudioResampler(format="flt", layout="mono", rate=rate)
        out, first = [], None
        for fr in f.decode(audio=0):
            if first is None:
                first = (fr.time or 0.0) - base
            for g in rs.resample(fr):
                out.append(g.to_ndarray().reshape(-1))
        for g in rs.resample(None):
            out.append(g.to_ndarray().reshape(-1))
    if not out:
        return None
    y = np.concatenate(out).astype(np.float32)
    n = int(round(first * rate))
    y = np.concatenate([np.zeros(n, np.float32), y]) if n > 0 else y[-n:]
    p = np.percentile(np.abs(y), 99.9)
    return np.clip(y / p * 0.8, -1, 1).astype(np.float32) if p > 0 else None


# ---------------------------------------------------------------- 自動で合わせる
HOP = 220                                           # 約 10 ミリ秒


def feature(y):
    """音の鳴り始めを 音の高さ (12) + 低い打音 + 高い打音 に分けて並べる"""
    n = 2048
    y = np.concatenate([np.zeros(n // 2, np.float32), y, np.zeros(n, np.float32)])
    cnt = (len(y) - n) // HOP
    f = np.fft.rfftfreq(n, 1.0 / RATE)
    m = np.zeros((len(f), 14), np.float32)
    for i, x in enumerate(f):
        if 110 <= x <= 2500:
            m[i, int(round(12 * np.log2(x / 440.0))) % 12] = 1
        if 30 <= x < 110:
            m[i, 12] = 1
        if x > 4000:
            m[i, 13] = 1
    m /= m.sum(0)
    win, out = np.hanning(n).astype(np.float32), []
    for s in range(0, cnt, 1000):
        idx = np.arange(s, min(cnt, s + 1000))[:, None] * HOP + np.arange(n)[None]
        out.append(np.log1p(50 * np.abs(np.fft.rfft(y[idx] * win)).astype(np.float32)) @ m)
    x = np.concatenate(out)
    d = np.maximum(0, x[2:] - x[:-2])
    d -= d.mean(0)
    return d / (d.std(0) + 1e-6)


def _corr(a, b):
    """b (曲) を何コマ遅らせると a (動画) と合うか。[(遅れ) 順の強さ], 最初の遅れ"""
    n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    c = np.fft.irfft((np.fft.rfft(a, n, 0) * np.conj(np.fft.rfft(b, n, 0))).sum(1), n)
    return np.concatenate([c[n - len(b) + 1:], c[:len(a)]]), -(len(b) - 1)


def _stretch(b, r):
    m = int(len(b) * r)
    q = np.arange(m) / r
    i = np.minimum(q.astype(int), len(b) - 2)
    w = np.clip(q - i, 0, 1)[:, None].astype(np.float32)
    return b[i] * (1 - w) + b[i + 1] * w


def align(song_y, movie_y, progress=None):
    """曲と動画の音から (ずれ秒, 速さの比, 確かさ) を出す
       動画の時刻 = 曲の時刻 × 速さの比 + ずれ。 確かさ は 1 位の山が まわりより何倍目立つか"""
    a, b = feature(movie_y), feature(song_y)
    k = 4
    ca, cb = [x[:len(x) // k * k].reshape(-1, k, 14).mean(1) for x in (a, b)]
    rs = np.concatenate([[1.0], np.arange(0.90, 1.1001, 0.001)])
    best = (-1, 1.0)
    for i, r in enumerate(rs):
        c, _ = _corr(ca, _stretch(cb, r))
        p = c.max() / np.sqrt(r) * (1.05 if r == 1.0 else 1)    # 同じくらいなら 速さは同じとみる
        best = max(best, (p, r))
        if progress:
            progress((i + 1.0) / len(rs))
    top, r = (-1, 1.0), best[1]
    for q in ([1.0] if r == 1.0 else np.arange(r - 0.001, r + 0.00101, 0.0001)):
        c, o = _corr(a, _stretch(b, q))
        j = int(c.argmax())
        if c[j] > top[0]:
            u = 0.0
            if 0 < j < len(c) - 1:
                e = c[j - 1] - 2 * c[j] + c[j + 1]
                u = 0.5 * (c[j - 1] - c[j + 1]) / e if e else 0.0
            top = (c[j], q, (j + o + u) * HOP / float(RATE), c[j] / (c.std() + 1e-9))
    return float(top[2]), float(top[1]), float(top[3])


# ---------------------------------------------------------------- 鳴らす (Windows)
class _FMT(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("tag", ctypes.c_uint16), ("ch", ctypes.c_uint16), ("rate", ctypes.c_uint32), ("bps", ctypes.c_uint32),
                ("align", ctypes.c_uint16), ("bits", ctypes.c_uint16), ("size", ctypes.c_uint16)]


class _HDR(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("len", ctypes.c_uint32), ("rec", ctypes.c_uint32), ("user", ctypes.c_size_t),
                ("flags", ctypes.c_uint32), ("loops", ctypes.c_uint32), ("next", ctypes.c_void_p), ("res", ctypes.c_size_t)]


class _TIME(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("type", ctypes.c_uint32), ("u", ctypes.c_uint32), ("pad", ctypes.c_uint32)]


class Player(object):
    """16 ビットのモノラルを鳴らす。pos() = 実際に鳴り終えた秒数 (鳴らせない時は時計)"""

    def __init__(self):
        self.h, self.t0, self.ok = None, 0.0, False
        try:
            self.w = w = ctypes.WinDLL("winmm")
            V, U, P = ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER
            w.waveOutOpen.argtypes = [P(V), U, P(_FMT), ctypes.c_size_t, ctypes.c_size_t, U]
            for n in ("waveOutPrepareHeader", "waveOutUnprepareHeader", "waveOutWrite"):
                getattr(w, n).argtypes = [V, P(_HDR), U]
            w.waveOutGetPosition.argtypes = [V, P(_TIME), U]
            w.waveOutReset.argtypes = w.waveOutClose.argtypes = [V]
        except (AttributeError, OSError):
            self.w = None                           # Windows ではない

    def play(self, y):
        self.stop()
        self.t0 = time.perf_counter()
        self.ok = False
        if self.w is None or y is None or not len(y):
            return False
        self.buf = (np.clip(y, -1, 1) * 32000).astype("<i2").tobytes() + bytes(RATE)      # 終わりを過ぎたと分かるように 0.5 秒の無音を足す
        h, f = ctypes.c_void_p(), _FMT(1, 1, RATE, RATE * 2, 2, 16, 0)
        if self.w.waveOutOpen(ctypes.byref(h), 0xFFFFFFFF, ctypes.byref(f), 0, 0, 0):
            return False
        self.h = h
        self.hdr = _HDR(ctypes.cast(ctypes.c_char_p(self.buf), ctypes.c_void_p).value, len(self.buf))
        n = ctypes.sizeof(_HDR)
        if self.w.waveOutPrepareHeader(h, ctypes.byref(self.hdr), n) or self.w.waveOutWrite(h, ctypes.byref(self.hdr), n):
            self.stop()
            return False
        self.ok = True
        return True

    def pos(self):
        if self.ok:
            t = _TIME(4)                            # 4 = バイト数で答えてもらう
            if self.w.waveOutGetPosition(self.h, ctypes.byref(t), ctypes.sizeof(t)) == 0 and t.type in (1, 2, 4):
                return t.u / {1: 1000.0, 2: float(RATE), 4: RATE * 2.0}[t.type]
        return time.perf_counter() - self.t0

    def stop(self):
        if self.h is not None:
            self.w.waveOutReset(self.h)
            if getattr(self, "hdr", None) is not None:
                self.w.waveOutUnprepareHeader(self.h, ctypes.byref(self.hdr), ctypes.sizeof(_HDR))
            self.w.waveOutClose(self.h)
            self.h = self.hdr = None
        self.ok = False
