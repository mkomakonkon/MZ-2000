# PMM-PLAYER

MIDI ファイルを変換して、MZ-2000 から ポケット・ミク (NSX-39) で演奏するプレーヤーです。
CH1 = ミクの歌、CH2〜16 = 楽器 (CH10 はドラム) として鳴ります。

動画も一緒に流したい時は [PMV-PLAYER](../PMV-PLAYER/README.md) を使います。曲データ (`PMM-曲名.mzt`) は共通です。

**どちらを使うか迷ったら、[作って再生するまでの流れ (フローチャート)](../PMV-PLAYER/README.md#作って再生するまでの流れ) を見てください。**

## 必要なもの
- MZ-2000
- ポケミク基板とファームウェア、ポケット・ミク (作り方と書き込み方は [POKEMIKU & MIDI Prototype](../POKEMIKU%20%26%20MIDI%20Prototype/README.md))
- SD カードから `.mzt` を読み込める環境 ([MZ-2000_SD-NiseRamFile-](https://github.com/yanataka60/MZ-2000_SD-NiseRamFile-) など)
- MIDI を変換する Windows パソコン

## ファイル
| ファイル | 内容 |
|---|---|
| `PMM-PLAYER.mzt` | MZ-2000 用プレーヤー Ver0.2 |
| `smf2pmm/smf2pmm_gui.exe` | MIDI → 曲データ (`PMM-曲名.mzt`) 変換ツール V2 (Windows。これだけで動く) |
| `smf2pmm/` のほかのファイル | 変換ツールのソース (Python) と exe を作るバッチ |
| `src/pmm_main.z80` | プレーヤーのソース (AILZ80ASM) |
| `src/build_pmm_player.py` | プレーヤーの `.mzt` を作るスクリプト |
| [docs/PMM_詳しい説明.md](docs/PMM_詳しい説明.md) | 変換のオプション、歌詞の書き方、曲データの形 |

サンプル曲 (`PMM-seisyun_cpx.mzt`) は [POKEMIKU & MIDI Prototype](../POKEMIKU%20%26%20MIDI%20Prototype) にあります。

## 演奏
1. モニタの `L` で `PMM-PLAYER.mzt` を読み込みます (自動で起動します)。
2. メニューの `L` で `PMM-曲名.mzt` を読み込み、`P` を押します。

| キー | 動作 |
|---|---|
| `L` | 曲を読み込む |
| `P` | 演奏 |
| `O` | くり返し演奏 |
| `T` | テンポを BPM で変える (0 か 何も入れずに CR で曲のテンポ) |
| `Q` | 演奏を止める |

## 曲データを作る
1. `smf2pmm_gui.exe` に MIDI ファイルをドラッグ＆ドロップし、「変換」を押します。
   MIDI ファイルと同じフォルダに `PMM-曲名.mzt` ができます。
2. ミクに歌わせる場合: 最初の変換で歌詞のひな形 `PMM-曲名_LYRIC.txt` ができます。
   音符ごとにローマ字で歌詞を書き、MIDI と一緒にドロップして もう一度変換します。

- CH1 はミクの声専用です。歌わせるメロディの CH は「ミクが歌う CH」で選びます。
- 曲データは 55296 バイトまでです。入らない時は、チャンネルを捨てる・和音を減らす などで小さくします。

## 変更履歴
**PMM-PLAYER**
- Ver0.2: 最初のテンポの合図を待ってから演奏を始めるようにした
- Ver0.1: 最初の公開版

**smf2pmm**
- V2: ポケミクに無い音色のバンク (124 など) を標準の 0 に直すようにした (ほかのアプリでは鳴るのに ポケミクでは楽器が鳴らない曲の対策)。バンクの指定が無いチャンネルにも標準の 0 を入れる
- V1: 最初の公開版
