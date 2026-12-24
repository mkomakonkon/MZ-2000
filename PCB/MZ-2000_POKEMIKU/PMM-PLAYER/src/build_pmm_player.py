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
    "310020cd99173ef9d39fcd4815cd1d13cd1513213819cd071821cf197eb72011"
    "cd43132017211c207efe30380ffe3a300bcd0718217319cd07181806216e19cd"
    "0718214219cd0718cd1c18fe502819fe4f2818fe4c2807fe54ca651818eacd27"
    "13af32cf19c3cb01af18023e0132d719cd54131898210819cdff17180e3ae219"
    "b7c83e01d3f6c9afd3f6c9cd4313217819c2071821042006107eb7c8cd101823"
    "10f7c92100207efe50c0237efe4dc0237efe4dc9cd4313c0cd151321bb19cd07"
    "183a0320fe05ccdb14cdd3183e0132d81921000022da192114207eb72805d39e"
    "2318f73ef9d39fdb9e0f38fbcd4517ca0014db9e0f30f53a0320fe04ca0a14fe"
    "05ca69142124207e23feff284c5f1600cb7f2805e67f575e237ab3281bcd4517"
    "283edb9e0f30f63ad8193d2005cd52173e1832d8191b18e17e23b728caf2eb13"
    "e67f477ed39e2310fa18bc47db9f0f30fb7ed39f2310fa18ae3ad719b7c26113"
    "3ef9d39fcd451728fbc92134207e23fed0380cfee0381dfef4280ffeff28da4f"
    "db9f0f30fb79d39f18e346237ed39e2310fa18d9e60ffe0f280ce5212420856f"
    "5e1600e118045e2356237ab328bfcd451728addb9e0f30f63ad8193d2005cd52"
    "173e1832d8191b18e1210022cdd214fed0380dfee03821fef42810feffcaf913"
    "4fdb9f0f30fb79d39f18e1cdd21447cdd214d39e10f918d4e60ffe0f280ce521"
    "4020856f5e1600e11808cdd2145fcdd214577ab328b6cd4517ca0014db9e0f30"
    "f53ad8193d2005cd52173e1832d8191b18e07dfefdcce1147e2cc921000022dc"
    "19c5d516002adc19afd3a47dd3a57cd3a65d21002201a700edb2254bcd1b1528"
    "0d1520e13100203ef9d39fc3ad122adc192322dc19210022d1c1c9afcd2a15c0"
    "2ccd2a15c02efd7eb9c90610862c2c862c2c862c2c862c2c862c2c862c2c862c"
    "2c862c2c10e6b7c9cd4313c03a0320fe05c03a2520b7c0cd2713cd1513217f19"
    "cd07183e0432df19cd7316280acda216204ccd73162047af32de19cdd1152100"
    "3211000e1809cdd115210030110010cdcb16202acd1116201acd2a162025cd45"
    "17282921de19343a2620be20d93e01322520c921df193520b421a01918082191"
    "19180321ac19cd0718cd1c18af320020c9af32d111218819cd07182100001164"
    "003ade19b72804471910fd3a26205f160006ff04b7ed5230fa78062f04d60a30"
    "fbc63a4f78cd101879cd10183e25c310183ade19878787874f2100301610cd1b"
    "15c02e00240c1520f5c9af32e019cd5e1621003001a7001610edb31520fbcd5e"
    "16210030110010dba7be2008231d20f71520f4c921e0193420d43cf601c9afd3"
    "a43ade190f0f0f0f5fe6f0d3a57be60fd3a6c9cd9a16c021003011b71906041a"
    "be2008231310f8cd9a16c02100300e00cd1b15c024690cc31b15210030110002"
    "18293e93cd0b17b7c021502006217e23cd251710f9cd0e17b7c0cd0e17b7c006"
    "80cd0e1710fbcd0e17b7c9d53e94cd0b17b72035cd0e17b7202fcd0e17b72029"
    "d17bcd25177acd2517dba21730fbdba177233e05d3a3dba21738fb3e04d3a31b"
    "7ab320e5cd0e17b7c9d1c9cd2517dba21730fbdba1f53e05d3a3dba21738fb3e"
    "04d3a3f1c9f51f1f1f1fcd2e17f1e60fd3a03e05d3a3dba21730fb3e04d3a3db"
    "a21738fbc9dbe8e6f0f606d3e8dbeafefdc9e5d52ada192322da192b7d32d919"
    "ed5b2020b7ed52381419ed5b22207ab32805b7ed5230063ad919cd8017d1e1c9"
    "5f3ae219b7c87be603219517856f3001247ed3f6c9040201023ae219b7c83ae1"
    "19b7c0cded173e01d3f72100201100c0010040edb03e02d3f72100601100c001"
    "0040edb0cdf6172100a0110060010040edb0cded173e03d3f72100601100c001"
    "0040edb0cdf6173e0132e119c9dbe8cbffcbb7d3e8c9dbe8cbbfcbf7d3e8c95e"
    "235623ed53d1117e23a7c8cd101818f7f5e5c5d5cdc608d1c1e1f1c9e5c5d5cd"
    "290c220300cd3e0c320d00320e002a03003a0e00fe1f200b3a0d00320e00cd50"
    "0c18043e1f18f40640c5cd0f09fe1ec1200410f518d8f52a03003a0d00cd500c"
    "f1d1c1e1c9215f19cd071821000011d3190600cd1c18fe0d2826fe3038f5fe3a"
    "30f14f78fe0330eb79cd1018121304d529545d29291979d6305f160019d118d3"
    "af127cb52824111400b7ed5219daad12119101b7ed52d2ad1221d31911cf1901"
    "0400edb0cdd318c3ad1232cf19cdd318c3ad123e53d39e21cf197eb72805d39e"
    "2318f7cd4313201b3a1c20fe303814fe3a30103e2fd39e211c207eb72805d39e"
    "2318f73e0dd39ec90000062a2a2a204d5a2d504f4b454d494b5520504d4d2050"
    "4c4159455220566572302e33202a2a2a0d534f4e473a20000d543a54454d504f"
    "20000d503a504c41590d4f3a4c4f4f5020504c41590d4c3a4c4f41440d3f000d"
    "42504d28303d534f4e47293f2000534f4e47002042504d00284e4f4e4529000d"
    "513a53544f500d004c4f4144494e4720000d53442043415244204552524f5200"
    "0d44415441204552524f52000d454d4d204552524f5200504d4d050d504c4159"
    "494e47202e2e2e20513a53544f50000000000000000000000000000000000000"
    "000001"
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
