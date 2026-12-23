# -*- coding: utf-8 -*-
"""
build_pmm_player.py  -  PMM プレーヤー (PMM-PLAYER.mzt) を作る

  使い方:  python build_pmm_player.py --images CMU-800PLAYER-V0.33B.mzt
           (--main pmm_main.bin : pmm_main.z80 を自分でアセンブルした時。最後の 1 バイトが GRAMF)
           (--images を付けないと画像なし。GRAM の展開もアニメーションもしない)

  出力:    このスクリプトと同じフォルダに PMM-PLAYER.mzt
             読み込み 12A0H / 実行 12A0H  (モニタの L で読み込むと そのまま起動する)
             12A0H-      : PMM プレーヤー (pmm_main.z80)
             2000H-DFFFH : GRAM の画像 (CMU-800 PLAYER V0.33B から。起動時に GRAM へ展開)
"""
import os
import sys

# pmm_main.z80 をアセンブルしたもの (12A0H-)
PMM_MAIN = bytes.fromhex(
    "310020cdad143ef9d39fcd1a13cd1213214c16cd1b1521a7167eb72011cd4013"
    "2017211c207efe30380ffe3a300bcd1b15218716cd1b151806218216cd1b1521"
    "5616cd1b15cd3015fe502819fe4f2818fe4c2807fe54ca791518eacd2413af32"
    "a716c3cb01af18023e0132af16cd51131898211c16cd1315180e3ab516b7c83e"
    "01d3f6c9afd3f6c9cd4013218c16c21b1521042006107eb7c8cd24152310f7c9"
    "2100207efe50c0237efe4dc0237efe4dc9cd4013c0cd1213219316cd1b15cde7"
    "153e0132b01621000022b2162114207eb72805d39e2318f73ef9d39fdb9e0f38"
    "fbcd5914caf013db9e0f30f53a0320fe04cafa132124207e23feff284c5f1600"
    "cb7f2805e67f575e237ab3281bcd5914283edb9e0f30f63ab0163d2005cd6614"
    "3e1832b0161b18e17e23b728caf2db13e67f477ed39e2310fa18bc47db9f0f30"
    "fb7ed39f2310fa18ae3aaf16b7c25e133ef9d39fcd591428fbc92134207e23fe"
    "d0380cfee0381dfef4280ffeff28da4fdb9f0f30fb79d39f18e346237ed39e23"
    "10fa18d9e60ffe0f280ce5212420856f5e1600e118045e2356237ab328bfcd59"
    "1428addb9e0f30f63ab0163d2005cd66143e1832b0161b18e1dbe8e6f0f606d3"
    "e8dbeafefdc9e5d52ab2162322b2162b7d32b116ed5b2020b7ed52381419ed5b"
    "22207ab32805b7ed5230063ab116cd9414d1e1c95f3ab516b7c87be60321a914"
    "856f3001247ed3f6c9040201023ab516b7c83ab416b7c0cd01153e01d3f72100"
    "201100c0010040edb03e02d3f72100601100c0010040edb0cd0a152100a01100"
    "60010040edb0cd01153e03d3f72100601100c0010040edb0cd0a153e0132b416"
    "c9dbe8cbffcbb7d3e8c9dbe8cbbfcbf7d3e8c95e235623ed53d1117e23a7c8cd"
    "241518f7f5e5c5d5cdc608d1c1e1f1c9e5c5d5cd290c220300cd3e0c320d0032"
    "0e002a03003a0e00fe1f200b3a0d00320e00cd500c18043e1f18f40640c5cd0f"
    "09fe1ec1200410f518d8f52a03003a0d00cd500cf1d1c1e1c9217316cd1b1521"
    "000011ab160600cd3015fe0d2826fe3038f5fe3a30f14f78fe0330eb79cd2415"
    "121304d529545d29291979d6305f160019d118d3af127cb52824111400b7ed52"
    "19daaa12119101b7ed52d2aa1221ab1611a716010400edb0cde715c3aa1232a7"
    "16cde715c3aa123e53d39e21a7167eb72805d39e2318f7cd4013201b3a1c20fe"
    "303814fe3a30103e2fd39e211c207eb72805d39e2318f73e0dd39ec90000062a"
    "2a2a204d5a2d504f4b454d494b5520504d4d20504c4159455220566572302e32"
    "202a2a2a0d534f4e473a20000d543a54454d504f20000d503a504c41590d4f3a"
    "4c4f4f5020504c41590d4c3a4c4f41440d3f000d42504d28303d534f4e47293f"
    "2000534f4e47002042504d00284e4f4e4529000d504c4159494e47202e2e2e20"
    "513a53544f5000000000000000000000000000000001"
)
MAIN_ORG = 0x12A0
IMG_TOP = 0x2000
IMG_END = 0xE000


def main():
    args = sys.argv[1:]
    main_bin = PMM_MAIN
    img_path = None
    if "--images" in args:
        i = args.index("--images"); img_path = args[i + 1]; del args[i:i + 2]
    if "--main" in args:
        i = args.index("--main"); main_bin = open(args[i + 1], "rb").read(); del args[i:i + 2]
    if img_path is None and not args and len(sys.argv) == 1:
        print(__doc__)
        if input("画像なしで作りますか? (y/N) ").strip().lower() != "y":
            return

    main_bin = bytearray(main_bin)
    images = None
    if img_path:
        v = open(img_path, "rb").read()
        vload = v[0x14] | (v[0x15] << 8)
        vsize = v[0x12] | (v[0x13] << 8)
        if vload > IMG_TOP or vload + vsize < IMG_END:
            raise SystemExit("画像のファイルが 2000H-DFFFH を含んでいません")
        images = v[128 + IMG_TOP - vload:128 + IMG_END - vload]
    main_bin[-1] = 1 if images else 0           # GRAMF
    if MAIN_ORG + len(main_bin) > IMG_TOP - 0x100:
        raise SystemExit("プレーヤーが大きすぎます (スタックの場所が足りない)")
    body = bytes(main_bin)
    if images:
        body = body + bytes(IMG_TOP - MAIN_ORG - len(body)) + images

    hdr = bytearray(128)
    hdr[0] = 0x01
    nm = b"PMM-PLAYER\x0d"
    hdr[1:1 + len(nm)] = nm
    for k in range(1 + len(nm), 18):
        hdr[k] = 0x0D
    hdr[0x12] = len(body) & 0xFF; hdr[0x13] = len(body) >> 8
    hdr[0x14] = MAIN_ORG & 0xFF;  hdr[0x15] = MAIN_ORG >> 8
    hdr[0x16] = MAIN_ORG & 0xFF;  hdr[0x17] = MAIN_ORG >> 8
    dst = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PMM-PLAYER.mzt")
    open(dst, "wb").write(bytes(hdr) + body)
    print(f"出力 : {dst}")
    print(f"番地 : {MAIN_ORG:04X}-{MAIN_ORG + len(body) - 1:04X}  実行 {MAIN_ORG:04X}"
          + ("   (画像 2000-DFFF 入り)" if images else "   (画像なし)"))
    if len(sys.argv) <= 3:
        input("Enter で終了")


if __name__ == "__main__":
    main()
