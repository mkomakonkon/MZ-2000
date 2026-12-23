# -*- coding: utf-8 -*-
"""
pmv_video.py  -  素材 (動画・画像) の 切り取り・切り抜き・白黒化・重ね合わせ
                                                作成日: 2026-12-22
  できあがりは 640x200。画面は 4:3 なので、置く場所は 640x480 で考えて縦を 200 に縮める
"""
import glob
import os
import numpy as np
import cv2

VW, VH = 640, 480
IMG = (".png", ".bmp", ".jpg", ".jpeg", ".webp")
BAYER = np.array([[0, 32, 8, 40, 2, 34, 10, 42], [48, 16, 56, 24, 50, 18, 58, 26],
                  [12, 44, 4, 36, 14, 46, 6, 38], [60, 28, 52, 20, 62, 30, 54, 22],
                  [3, 35, 11, 43, 1, 33, 9, 41], [51, 19, 59, 27, 49, 17, 57, 25],
                  [15, 47, 7, 39, 13, 45, 5, 37], [63, 31, 55, 23, 61, 29, 53, 21]]) * 4 + 2


def imread(path):
    """日本語のファイル名でも読める imread (BGRA か BGR)"""
    im = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    if im is None:
        raise IOError("画像を読めません: " + os.path.basename(path))
    if im.dtype != np.uint8:
        im = (im / 257).astype(np.uint8)
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    return im


class Source(object):
    """素材 1 つ。get(秒) -> 画像 (無ければ None)"""

    def __init__(self, path, seq_fps=30.0):
        self.path, self.cap, self.files, self.frames = path, None, None, None
        self.last = (-1, None)
        ext = os.path.splitext(path)[1].lower()
        if os.path.isdir(path):
            self.files = sorted(f for f in glob.glob(os.path.join(glob.escape(path), "*"))
                                if f.lower().endswith(IMG))
            if not self.files:
                raise IOError("フォルダに画像がありません")
            self.fps, self.n = float(seq_fps), len(self.files)
        elif ext in IMG:
            self.files, self.fps, self.n = [path], 1.0, 1
        elif ext == ".gif":
            from PIL import Image, ImageSequence
            g = Image.open(path)
            fr, t = [], 0.0
            for f in ImageSequence.Iterator(g):
                fr.append((t, cv2.cvtColor(np.array(f.convert("RGBA")), cv2.COLOR_RGBA2BGRA)))
                t += (f.info.get("duration") or 100) / 1000.0
            self.frames, self.n, self.fps, self.dur = fr, len(fr), len(fr) / t, t
        else:
            self.cap = cv2.VideoCapture(path)
            if not self.cap.isOpened():
                raise IOError("動画を開けません: " + os.path.basename(path))
            self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
            self.n = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
            self.pos = 0
        if self.frames is None:
            self.dur = self.n / self.fps
        self.still = self.n == 1
        im = self.get(0)
        if im is None:
            raise IOError("最初のコマを読めません")
        self.h, self.w = im.shape[:2]

    def get(self, t):
        if self.still:
            i = 0
        elif self.frames is not None:
            i = 0
            while i + 1 < self.n and self.frames[i + 1][0] <= t + 1e-6:
                i += 1
        else:
            i = int(t * self.fps + 1e-6)
        if i < 0 or i >= self.n:
            return None
        if self.last[0] == i:
            return self.last[1]
        if self.frames is not None:
            im = self.frames[i][1]
        elif self.files is not None:
            im = imread(self.files[i])
        else:
            if i < self.pos or i - self.pos > 200:
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, i)
                self.pos = i
            while self.pos < i:
                self.cap.grab(); self.pos += 1
            ok, im = self.cap.read(); self.pos += 1
            if not ok:
                im = self.last[1]           # 最後の数コマが読めない動画
        self.last = (i, im)
        return im


DEFAULT = dict(name="", path="", seq_fps=30.0, show=True, start=0.0, src_in=0.0, length=0.0, loop=False,
               crop=None, poly=[], pos=[0, 0, 640, 480], key="なし", keycol=[0, 255, 0], tol=60,
               method="明るさ", thr=128, invert=False, edge=0)


class Layer(object):
    def __init__(self, d):
        self.__dict__.update({k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULT.items()})
        self.__dict__.update(d)
        self.src = Source(self.path, self.seq_fps)
        if not self.name:
            self.name = os.path.basename(self.path.rstrip("/\\"))
        if not self.crop:
            self.crop = [0, 0, self.src.w, self.src.h]
            if "pos" not in d:
                self.fit()

    def fit(self):
        """切り取った形のまま、画面いっぱいに置く"""
        s = min(VW / float(self.crop[2]), VH / float(self.crop[3]))
        w, h = int(round(self.crop[2] * s)), int(round(self.crop[3] * s))
        self.pos = [(VW - w) // 2, (VH - h) // 2, w, h]

    def todict(self):
        return {k: getattr(self, k) for k in DEFAULT}

    def srctime(self, t):
        """曲の時刻 -> 素材の時刻 (出ていない時は None)"""
        u = t - self.start
        if u < -1e-9:
            return None
        if self.src.still:
            return None if self.length and u >= self.length else 0.0
        part = self.src.dur - self.src_in
        if self.length:
            part = min(part, self.length)
        if part <= 0:
            return None
        if u >= part:
            if not self.loop:
                return None
            u %= part
        return self.src_in + max(0.0, u)

    def render(self, t):
        """(絵 0/1, 見える所 bool) 640x200 のうち置く場所の大きさ。無ければ None"""
        st = self.srctime(t)
        im = self.src.get(st) if st is not None else None
        if im is None:
            return None
        x, y, w, h = [int(v) for v in self.crop]
        x, y = max(0, x), max(0, y)
        im = im[y:y + h, x:x + w]
        if im.size == 0:
            return None
        h, w = im.shape[:2]
        dw = max(1, int(round(self.pos[2])))
        dh = max(1, int(round(self.pos[3] * 200.0 / VH)))
        al = im[:, :, 3].copy() if im.shape[2] == 4 else np.full((h, w), 255, np.uint8)
        im = im[:, :, :3]
        gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        if len(self.poly) >= 3:
            m = np.zeros((h, w), np.uint8)
            p = np.array([[px - x, py - y] for px, py in self.poly], np.int32)
            cv2.fillPoly(m, [p], 255)
            al = cv2.min(al, m)
        if self.key == "黒を透明":
            al[gray <= self.tol] = 0
        elif self.key == "白を透明":
            al[gray >= 255 - self.tol] = 0
        elif self.key == "拾った色を透明":
            c = np.array(self.keycol, np.int32)
            al[(np.abs(im.astype(np.int32) - c).sum(2)) <= self.tol * 2] = 0
        itp = cv2.INTER_AREA if dw < w or dh < h else cv2.INTER_LINEAR
        a = cv2.resize(al, (dw, dh), interpolation=itp) >= 128
        if self.method == "線画":
            k = max(3, int(round(w / float(dw) * 9)) | 1)
            g = cv2.GaussianBlur(gray, (3, 3), 0)
            e = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV,
                                      k, max(1, (255 - self.thr) // 16))
            v = cv2.resize(e, (dw, dh), interpolation=itp) >= 80
        else:
            g = cv2.resize(gray, (dw, dh), interpolation=itp)
            if self.method == "網点":
                b = np.tile(BAYER, (dh // 8 + 1, dw // 8 + 1))[:dh, :dw]
                v = g.astype(np.int32) + (self.thr - 128) * -1 > b
            else:
                v = g >= self.thr
        if self.invert:
            v = ~v
        return v, a


def compose(layers, t):
    """できあがり 200x640 bool"""
    out = np.zeros((200, 640), bool)
    for L in layers:                        # 前のものが奥
        if not L.show:
            continue
        r = L.render(t)
        if r is None:
            continue
        v, a = r
        ox, oy = int(round(L.pos[0])), int(round(L.pos[1] * 200.0 / VH))
        e = int(L.edge)
        if e:                               # ふち: まわりを黒くして 後ろの絵と分ける
            a2 = np.pad(a, ((e, e), (e * 2, e * 2)))
            ring = cv2.dilate(a2.astype(np.uint8), np.ones((2 * e + 1, 4 * e + 1), np.uint8)) > 0
            v = np.pad(v, ((e, e), (e * 2, e * 2))) & a2
            a = ring
            ox -= e * 2; oy -= e
        h, w = a.shape
        x0, y0, x1, y1 = max(0, ox), max(0, oy), min(640, ox + w), min(200, oy + h)
        if x0 >= x1 or y0 >= y1:
            continue
        aa, vv = a[y0 - oy:y1 - oy, x0 - ox:x1 - ox], v[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
        d = out[y0:y1, x0:x1]
        d[aa] = vv[aa]
    return out


def pack(b):
    return np.packbits(b, axis=1, bitorder="little").reshape(-1)
