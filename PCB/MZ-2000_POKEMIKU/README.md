# MZ-2000_POKEMIKU

SHARP MZ-2000 の実機から ポケット・ミク (NSX-39) を鳴らして、演奏させる・歌わせるための基板とソフトです。
動画を流しながら歌わせることもできます。

![ポケミク基板](POKEMIKU%20%26%20MIDI%20Prototype/picture/PCB.png)

## フォルダ
| フォルダ | 内容 |
|---|---|
| [POKEMIKU & MIDI Prototype](POKEMIKU%20%26%20MIDI%20Prototype/README.md) | **最初に見る所。** ポケミク基板の準備とファームウェア、サンプル曲 |
| [PMM-PLAYER](PMM-PLAYER/README.md) | **曲だけ**を演奏するプレーヤーと、MIDI の変換ツール (smf2pmm) |
| [PMV-PLAYER](PMV-PLAYER/README.md) | **動画 + 曲**を流すプレーヤーと、動画の変換ツール (pmv_gui) |

プレーヤーと smf2pmm は `POKEMIKU & MIDI Prototype` にも入っていますが、新しい版は `PMM-PLAYER` にあります。

## やりたいこと別の案内
| やりたいこと | 見る所 |
|---|---|
| まずサンプル曲を鳴らす | [POKEMIKU & MIDI Prototype](POKEMIKU%20%26%20MIDI%20Prototype/README.md) |
| 自分の MIDI を演奏する・歌わせる | [PMM-PLAYER](PMM-PLAYER/README.md) |
| 動画を流しながら歌わせる | [PMV-PLAYER](PMV-PLAYER/README.md) |
| ポケミク無しで動画だけ流す | [PMV-PLAYER の「ポケミクが無い場合」](PMV-PLAYER/README.md#ポケミクが無い場合-動画だけ) |
| 作る手順の全体を見る | [フローチャート](PMV-PLAYER/README.md#作って再生するまでの流れ) |

## 必要なもの
| もの | 曲だけ (PMM) | 動画 + 曲 (PMV) | 動画だけ (PMV) |
|---|:-:|:-:|:-:|
| MZ-2000 | ○ | ○ (GRAM 2 面以上) | ○ (GRAM 2 面以上) |
| SD カードから `.mzt` を読み込める環境 | ○ | ○ | ○ |
| ポケミク基板とポケット・ミク | ○ | ○ | - |
| 偽RAMFILE の基板 (EMM 用) | 大きい曲だけ | ○ | ○ |
| 変換に使う Windows パソコン | ○ | ○ | ○ |

「大きい曲」は 55296 バイトを超える曲です。変換した時に自動で決まり、結果の欄に「★ 大きい曲」と出ます。

SD カードの読み込みと偽RAMFILE は、[MZ-2000_SD-NiseRamFile-](https://github.com/yanataka60/MZ-2000_SD-NiseRamFile-) の複合ボード 1 枚で両方使えます。

## 変換ツールのダウンロード
どちらも Python は不要です。

| ツール | 置き場所 |
|---|---|
| `smf2pmm_gui.exe` (MIDI → 曲データ) | [PMM-PLAYER/smf2pmm](PMM-PLAYER/smf2pmm) |
| `pmv_gui.exe` (動画 + 曲 → 動画データ) | [Releases (PMV-V0.3)](https://github.com/mkomakonkon/MZ-2000/releases/tag/PMV-V0.3) |

## お借りしたもの
- 偽RAMFILE (原作): しっぽいいんちょさん
- MZ-2000_SD + 偽RAMFILE 複合ボード、ポケミク基板に使った基板: [yanataka60 さん](https://github.com/yanataka60/MZ-2000_SD-NiseRamFile-)
