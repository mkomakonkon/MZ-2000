# POKEMIKU & MIDI Prototype

MZ-2000 から ポケット・ミク (NSX-39) を MIDI 音源として鳴らし、歌わせる試作です。
MIDI ファイルを変換して MZ-2000 で演奏します (CH1 = ミクの歌、CH2〜16 = 楽器)。

![PCB](picture/PCB.png)

## 必要なもの
- MZ-2000
- 基板: yanataka さんの [MZ-2000_SD-NiseRamFile-](https://github.com/yanataka60/MZ-2000_SD-NiseRamFile-/tree/main/Kiacd/PCB) 用の基板 + WeAct RP2350B
- USB Type-C → A 変換アダプタ (RP2350B の Type-C に挿し、ポケミクをつなぐ。ダイソーで１００円で売ってました。)
- ポケット・ミク

## ファイル
| ファイル | 内容 |
|---|---|
| `pokemiku_if.uf2` | RP2350B のファームウェア |
| `PMM-PLAYER.mzt` | MZ-2000 用プレーヤー |
| `PMM-seisyun_cpx.mzt` | サンプル曲 |
| `PMM-seisyun_cpx_LYRIC.txt` | サンプル曲の歌詞テキスト (変換用) |
| `smf2pmm_gui.exe` | MIDI → 曲データ (PMM-曲名.mzt) 変換ツール (Windows) |

## 準備
1. RP2350B の BOOT ボタンを押しながら PC に USB でつなぎ、現れたドライブに `pokemiku_if.uf2` をコピーします。
2. 基板を MZ-2000 に挿し、RP2350B の Type-C に変換アダプタ経由でポケミクをつなぎます。

## 演奏
1. モニタの `L` で `PMM-PLAYER.mzt` を読み込みます (自動で起動します)。
2. プレーヤーのメニューで操作します。

| キー | 動作 |
|---|---|
| `L` | 曲 (`PMM-曲名.mzt`) を読み込む |
| `P` | 演奏 |
| `O` | くり返し演奏 |
| `T` | テンポを BPM で変える (0 か 何も入れずに CR で曲のテンポ) |
| `Q` | 演奏を止める |

## 曲データを作る
1. `smf2pmm_gui.exe` に MIDI ファイルをドラッグ＆ドロップし、「変換」を押します。
   MIDI ファイルと同じフォルダに `PMM-曲名.mzt` ができます。
2. ミクに歌わせる場合: 最初の変換で歌詞のひな形 `PMM-曲名_LYRIC.txt` ができます。
   音符ごとにローマ字で歌詞を書き (書き方はひな形の先頭にあります)、MIDI と一緒にドロップして もう一度変換します。

- ポケミクの CH1 はミクの声専用です。歌わせるメロディは MIDI の CH1 に入れてください (変換ツールで別の CH も選べます)。
- 曲データは 55296 バイト (2000H〜F7FFH) までです。入らない時は、変換ツールでチャンネルを捨てる・和音を減らす などで小さくします。
- 変換ツールの各項目は、マウスを乗せると説明が出ます。
