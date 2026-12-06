# VOCALUINO4CMU(Rev.1.1)
音声合成・MIDI 送出デモ<br>
[![VOCALUINO4CMU](https://img.youtube.com/vi/cioncoJ0mZI/0.jpg)](https://www.youtube.com/watch?v=cioncoJ0mZI)<br>
EXINT 割り込みを使った BGM デモ<br>
[![EXINTデモ](https://img.youtube.com/vi/vsmBn3RxtVs/0.jpg)](https://youtu.be/vsmBn3RxtVs)  <br>

MZ-2000 および CMU-800 システムに向けた音声合成（ボーカル）機能および MIDI インタフェース拡張ボードです。  
CMU-800 のバス信号を傍受・エミュレートすることで、リアルタイムでの音声合成発音や MIDI 送出をします。  
また、テンポクロック生成により疑似的に CMU-800 同等の動作をするようになり、基板単体でも CMU アプリによる演奏が可能です。  
**Rev.1.0 以降、/EXINT（割り込み要求）を出力できるようになり、MZ-2000 のプログラム（BASIC＋マシン語）から、割り込みで一定テンポの BGM を鳴らせます。**（[9. EXINT 割り込みによる BGM 演奏](#9-exint-割り込みによる-bgm-演奏)）  
VOCALUINO4CMU-ADP を使用することで MZ-2000以外のCMU-800 インターフェースにも接続可能になります。   
（VOCALUINO4CMU-ADP 使用時は電源がありませんので、5V-GND 間に給電してください。Arduino につながった USB ケーブルでの給電では動作しませんでした。）

---
## 1. ファイルについて

### CAD データ：<br>

　　VOCALUINO4CMU_Rev.1.1.zip（メイン基板）<br>
　　VOCALUINO4CMU-ADP.zip（CMU インタフェース用変換基板）<br>

### スケッチ：sketch/<br>

　【最小構成】<br>
 　　A1: `CLOCK_UNIT4`（テンポクロック、EXINT、CH8 コマンド、音声発声）<br>
 　　A2: `MIDI_MULTI_FIX`（MIDI インタフェース）<br>

　`CLOCK_UNIT2` の機能は、`CLOCK_UNIT4` に含まれます。新しく作る場合は `CLOCK_UNIT4` を使ってください。<br>

### MZ-2000 側のソフト：SOFT/<br>

　BGM 演奏ルーチン、MIDI から曲データへの変換ツール、使い方は、[SOFT/README.md](SOFT/README.md) にまとめています。<br>

### 部品の補足情報：PARTS_LIST.xlsx<br>

---
## 2. 概要と基本機能

### 基本機能

CMU-800 動作時にやり取りされるバス信号を傍受し、以下の動作を行います。

* **音声合成ボーカル**: 音声合成 LSI（ATP3011R4-PU）を使用し、指定したチャンネルの音階に合わせて歌詞を歌わせます。

* **MIDI 信号送出**: CMU-800 の演奏データ（メロディ・コード・ドラム）を標準 MIDI 信号に変換して外部音源へ送出します。

### 追加機能

* **テンポクロック**: 本ボード自身を CMU-800 のクロック源（擬似 CMU-800）として動作させることができます。供給方法は、基板上の Arduino Nano（A1）で自己生成します。
  * Rev.1.0 以降は、クロック入力端子が、クロック出力端子（CLK-OUT1）に変わりました（実機 CMU-800 のテンポ設定用）。

* **EXINT 割り込み**（Rev.1.0 で追加）: A1 が MZ-2000 の /EXINT に、テンポクロックと同じ周期で割り込み要求を出します。MZ-2000 のプログラムが重くなっても、BGM のテンポが乱れません。

* **CH8 コマンド**（Rev.1.0 で追加）: CMU-800 の CH8 に、決まった値（CV）を書くことで、Arduino(A1) を操作できます。テンポ変更、音声の発声、EXINT の ON/OFF(MZ-2000のみ)などです。

### 前提条件・必要環境

* **音声合成発音時**: 音声合成 LSI **ATP3011R4-PU** が必須です。

* **クロック自己生成時**: Arduino IDE のシリアルモニタ等（115200 bps）から BPM 設定を行うか、マイコン側 から CH8 コマンドで指定します。

* **MIDI 演奏時**: 外部 MIDI 音源および 5 ピン DIN MIDI ケーブルが必要です。

* **EXINT 割り込みを使う時(MZ-2000のみ)**: A1 に `CLOCK_UNIT4.ino` を書き込みます。

---
## 3. 入出力インタフェースと設定端子

<img src="https://github.com/mkomakonkon/MZ-2000/blob/master/PCB/VOCALUINO4CMU/Images/IF%E5%9B%B3.png" width="600"><br>

| 番号 | 名称 | 説明 |
| ----- | ----- | ----- |
| **①** | **カードエッジコネクタ (J1)** | MZ-2000 の拡張 I/O ポート 4 に直接実装・接続します。/EXINT（b19）もここにつながっています。 |
| **②** | **J2 ピンヘッダ** | 2×22（44 ピン）のピンヘッダ。変換サブ基板 `VOCALUINO4CMU-ADP` を実装することで、CMU-800 標準ピンアサインインタフェースへ拡張可能です。 |
| **③** | **Arduino Nano (A1, A2)** | 2個の Arduino Nano（A1, A2）を実装可能。クロック生成、EXINT、音声合成制御、MIDI 送出などの処理を分担します。 |
| **④** | **LED (V1〜V4)** | ATP3011R4-PU の発音時（`/PLAY` 端子アクティブ時）に点灯するステータス表示 LED です。 |
| **⑤** | **CLK-OUT1** | A1 が生成したテンポクロックを出力する端子です（実機 CMU-800 のテンポ設定用）。 |
| **⑥** | **SW2（スライドスイッチ）** | クロックの出力先と、8255 の RD の有効/無効を、1 つのスイッチで切り替えます。基板のシルクにも説明があります。（[6. 動作モード](#6-動作モードとスイッチ設定)） |
| **⑦** | **RST1（手動リセット）** | Arduino Nano および ATP3011R4-PU を手動でリセットするスイッチです。 |
| **⑧** | **J6 (MIDI OUT)** | 5 ピン DIN コネクタによる標準 MIDI 出力端子です。 |
| **⑨** | **OUT1 (音声出力)** | ATP3011R4-PU から合成された音声信号が出力されるオーディオジャックです。 |
| **⑩** | **J7 (DC ジャック)** | DC 電源の入力です。入力に、保護用のダイオード（D2、ショットキー）が入っています。 |

---
## 4. 主要部品一覧<BR>

### ATP が入手できない場合など、不要な回路が出てきますので<br>
### 無駄な部品を買いたくない場合は[PARTS_LIST.xlsx](PARTS_LIST.xlsx) を参考に必要な部品を確認してください。必須部品は E 列に○をつけてあります。<br>

|品名|購入先|備考|参考URL|
|---|---|---|---|
|Arduino NANO|Amazonとか|A1,A2||
|ダイオード|秋月など|D1,D3,D4,1S1588や1N4148などの<br>汎用小信号高速スイッチング・ダイオード|[参考URL](https://akizukidenshi.com/goodsaffix/1n4148.pdf)|
|ショットキーダイオード|秋月など|D2（DC 入力の保護用）<br>順方向電流 1A 以上、逆耐圧 20V 以上、Vf 0.5V 以下が目安<br>例: 1N5819（40V/1A）||
|8255|樫木総業など|IC6(μPD8255AC-2)|[参考URL](https://www.kashinoki.shop/?pid=143423188)|
|74LS139|樫木総業など|IC9|[参考URL](https://www.kashinoki.shop/?pid=122646178)|
|74LS138|樫木総業など|IC10|[参考URL](https://www.kashinoki.shop/?pid=122646176)|
|ピンヘッダ|秋月など|VOCALUINO4CMU-ADP を使う場合にも使用可|[参考URL](https://akizukidenshi.com/catalog/g/g100167/)|
|スライドスイッチ|Amazonなど|SW2<br>MSS22D18 または JS202011CQN<br>1x3のピンヘッダ＋ショートプラグでもOK|[参考URL](https://www.amazon.co.jp/Moechando-MSS22D18-%E3%82%B9%E3%83%A9%E3%82%A4%E3%83%89%E3%82%B9%E3%82%A4%E3%83%83%E3%83%81-%EF%BC%88%E5%85%A5%E8%8D%B7%E4%BA%88%E5%AE%9A%E3%81%82%E3%82%8A%EF%BC%89-%E5%9E%8B%E7%95%AA%EF%BC%9AMSS22D18-DIP/dp/B0992L2C1T/ref=pd_lpo_d_sccl_1/355-3740418-0222466?pd_rd_w=YHMTj&content-id=amzn1.sym.855d8f70-df76-4181-80b0-56e48ae3bb9b&pf_rd_p=855d8f70-df76-4181-80b0-56e48ae3bb9b&pf_rd_r=1K475RC5FGA6KESNVT6K&pd_rd_wg=5bmXq&pd_rd_r=0bd7d6ca-add1-47c1-b151-93f5c52463c7&pd_rd_i=B0992L2C1T&psc=1)|
|DINコネクタ|秋月など|J6、MIDIコネクタ|[参考URL](https://akizukidenshi.com/catalog/g/g109565/)|
|ゆっくりチップ|アクエスト|U1,U2,U3,U4、ATP3011R4-PU<br>★この型番以外のATPは歌えないので注意！！|[参考URL](https://store.a-quest.com/items/7414356)|
|AudioJack<br>ST-005-G|秋月など|CLK-OUT1,VOUT1<br>★ATP や クロック出力 未使用時は不要<br>アリエク、PJ321でも可|[参考URL](https://akizukidenshi.com/goodsaffix/ST-005-G.pdf)|
|トランジスタ|秋月など|Q1、2SC1815L-GR<br>★外部クロック未使用の場合不要<br>GRはアナログシンセにも使える<BR>CMU-800に使われている2SC945でもOK|[参考URL](https://akizukidenshi.com/catalog/g/g106477/)|

---
## 5. 他機種（MZ-2000 以外）での利用：CMU-800 変換基板
VOCALUINO4CMU-ADP.zip<br>

MZ-2000_VOCALUINO4CMU は MZ-2000 の拡張 I/O ポート（J1）に直接挿して使用する構造になっていますが、**「CMU-800 ピンアサイン変換基板」**（`VOCALUINO4CMU-ADP`）を接続することで、**MZ-2000 以外の CMU-800 対応機種**（PC-8801 シリーズ、FM-7 シリーズ等）に接続可能になります。<br>
CMU-800 と同じインタフェースのため、CPU アプリを使えば動作すると思います。<br>

### 接続・使用方法
1. MZ-2000_VOCALUINO4CMU 上の **J2**（2×22 ピンヘッダ）に変換サブ基板 `VOCALUINO4CMU-ADP` をはんだ付け・実装します。
2. 各機種用 CMU-800 インタフェースボードと `VOCALUINO4CMU-ADP` の間を **50pin フラットケーブル** で接続します。

<img src="https://github.com/mkomakonkon/MZ-2000/blob/master/PCB/MZ-2000_VOCALUINO4CMU/Images/ADP-F.png" width="300"><img src="https://github.com/mkomakonkon/MZ-2000/blob/master/PCB/MZ-2000_VOCALUINO4CMU/Images/ADP-B.png" width="300"><br>
<img src="https://github.com/mkomakonkon/MZ-2000/blob/master/PCB/MZ-2000_VOCALUINO4CMU/Images/50pin%E3%83%95%E3%83%A9%E3%83%83%E3%83%88%E3%82%B1%E3%83%BC%E3%83%96%E3%83%AB.jpg" width="300"><br>
カードエッジ用のコネクタはアリエクなどで入手可能です。<br>
https://ja.aliexpress.com/item/33056457025.html?spm=a2g0o.order_list.order_list_main.116.79cf585aADnaRj&gatewayAdapt=glo2jpn<br>
ケーブルは 1 ピン同士が導通するようにストレート接続してください。<br>
これにより、MZ-2000 以外の環境でも本ボードを「CMU-800 互換の音声合成・MIDI 機器」として使用できると思います。

---
## 6. 動作モードとスイッチ設定

Rev.0.x の JP1 / J8（ジャンパ）は、Rev.1.0 で **SW2（スライドスイッチ 1 個）** にまとめました。クロックの切り替えと、8255 の RD の有効/無効を、同時に切り替えます。

| SW2 の位置 | モード | 説明 |
|---|---|---|
| **上側**（シルク: 「CMU-800 未使用時 マイコンに出力」） | **スタンドアロンモード**（CMU-800 なし） | CMU-800 実機を使わず、Arduino（A1）で生成したテンポクロックを、基板内のマイコンへ送ります。ボード単体が CMU-800 として動作します。**EXINT 割り込みで BGM を鳴らす時は、このモードです。** |
| **下側**（シルク: 「CMU-800 のテンポ設定用 クロック端子出力」） | **CMU-800へのクロック供給モード** | CMU-800 実機を接続して使います。Arduino（A1）で生成したテンポクロックを、クロック出力端子（CLK-OUT1）から、CMU-800 に送ります（CMU-800 のテンポ設定用）。 |

* SW2 は、8255 の RD の有効/無効も、同時に切り替えます。
* 外部クロックモジュールからクロックを入力する Rev.0.x の「Mode C」は、Rev.1.0 にはありません。クロックは、基板上の A1（`CLOCK_UNIT4.ino`）が作ります。

---
## 7. Arduino Nano スケッチ（プログラム）説明

### 【A1 用スケッチ】

#### 1. `CLOCK_UNIT4.ino`（Rev.1.0 標準）

>* **概要**:
>  Arduino Nano（A1）を「内部クロック生成ユニット」として動作させるスケッチです。CMU-800 が無い環境でも、MZ-2000 側にテンポクロックと割り込み（EXINT）を供給します。`CLOCK_UNIT2.ino` の機能を含みます。
>
>* **主な機能・特徴**:
>
>  * D9 ピンから、Timer1 のハードウェアクロックを出力します。周波数は $\text{周波数 (Hz)} = \text{BPM} / 2.5$ です（BPM=0 で停止）。
>
>  * Arduino IDE のシリアルモニタ（115200 bps）から、任意の BPM（例: `120`, `135.5`）を入力して、テンポを変更できます。
>
>  * D10 から、テンポクロックの周期ごとに、MZ-2000 の /EXINT に割り込み要求を出します。シリアルの `E1` / `E0` で、ON/OFF できます。
>
>  * MZ-2000 のプログラムから、CMU-800 の CH8 に値（CV）を書くことで、テンポ変更、EXINT の ON/OFF、音声の発声ができます（[9.3 CH8 コマンド](#93-ch8-コマンド)）。
>
>  * MZ-2000 が割り込みを受け付けるたびに送ってくる「受け取りの知らせ（ACK）」を受けて、MZ-2000 が割り込みを禁止している間に来た割り込みを、取りこぼさないようにします（保持モード）。
>
>  * 音声合成 LSI（ATP3011R4-PU）に、`long_text_table`（`PROGMEM`）に登録した文を、CH8 コマンドで発声させられます。

#### 2. `Vocaluino4CMU_setisyun_CPX.ino`
>* **概要**:
>  MZ-2000（または変換基板経由の CMU-800 バス）の動作時にやり取りされる信号（アドレス `CHA`〜`CHC`、ゲート `/G`, `GATE`、音階データ `VD[5:0]`）を基板上の 74LS259 エミュレート処理を介して傍受し、音声合成 LSI（ATP3011R4-PU）に歌わせるためのスケッチです。
>
>* **主な機能・特徴**:
>
>  * メロディの音階データ（VD 値）を AquesTalk 用のピッチパラメータに変換し、I2C 経由で ATP3011R4-PU を駆動します。
>
>  * ピン変化割り込み（PCINT）を利用し、Q エッジの検出イベントをリングバッファへ格納することで高速・安全な信号処理を実現しています。
>
>  * `PIN_VOICE_RST`（D9）の立ち下がりを検知すると、歌詞インデックスをリセットして先頭から再演奏する機能を搭載（※配線・運用により調整可能）。
>
>  * 歌詞データ（文字列テーブル）は Flash メモリ（`PROGMEM`）上に保持し、SRAM 容量を節約しています。

### 【A2 用スケッチ】

#### 1. `MIDI_MULTI_FIX.ino`

>* **概要**:
>  Arduino Nano（A2）を MIDI インタフェースとして動作させ、CMU-800 のバス信号を標準 MIDI メッセージ（ノート ON/OFF、プログラムチェンジ、コントロールチェンジ等）にリアルタイム変換して送出するスケッチです。
>
>* **主な機能・特徴**:
>
>  * メロディ・コード用として CH1〜CH8（Q0〜Q7）の信号を監視し、対応する MIDI チャンネルおよびノート番号で発音・停止信号を送信します（TX/D1 ピンから 31250 bps 出力）。
>
>  * ドラムパート用として 7 本の独立入力ピン（D9〜D13, A6, A7）の立ち下がりエッジを監視し、指定された GM ドラムのノート番号を MIDI 通信（CH10）でトリガーします。
>
>  * 各チャンネルの GM 楽器番号（Program Change）や初期ボリューム（Control Change #7）をコード内で柔軟にアサイン可能です。
>
#### 2. （補足）A2 への `Vocaluino4CMU_setisyun_CPX.ino` 流用について

Arduino Nano（A2）側のソケットに挿入した ATP3011R4-PU を使用して歌唱させる場合、`Vocaluino4CMU_setisyun_CPX.ino` をそのまま流用・書き込みすることが可能です。

* A1/A2 で同時にボーカルスケッチを使用する場合は、それぞれのコード内の定数 `V_CH`（担当チャンネル）を変更（例: A1 を CH1、A2 を CH2）することで、マルチパート（デュエット等）の音声合成歌唱が実現できます。

---
## 8. システム拡張性と運用ノート

1. **A1 / A2 の役割分担パターン**

   * **標準構成（ボーカル ＋ MIDI）**:

     * A1: `Vocaluino4CMU_setisyun_CPX.ino`（音声合成歌唱）

     * A2: `MIDI_MULTI_FIX.ino`（外部 MIDI 音源演奏）

   * **スタンドアロン演奏構成（内部クロック ＋ MIDI インタフェース）**:

     * A1: `CLOCK_UNIT4.ino`（BPM クロック供給、EXINT）

     * A2: `MIDI_MULTI_FIX.ino`（MIDI インタフェース）

   * **スタンドアロン演奏構成（内部クロック ＋ ボーカル）**:

     * A1: `CLOCK_UNIT4.ino`（BPM クロック供給、EXINT）

     * A2: `Vocaluino4CMU_setisyun_CPX.ino`（音声合成ボーカル）

   * **ツインボーカル構成**:

     * A1: `Vocaluino4CMU_setisyun_CPX.ino`（パート 1）

     * A2: `Vocaluino4CMU_setisyun_CPX.ino`（パート 2）

2. **配線および設定上の注意点**

   * D9 ピンは `CLOCK_UNIT4.ino` ではクロック出力、`Vocaluino4CMU_setisyun_CPX.ino` ではリセット入力（`PIN_VOICE_RST`）、`MIDI_MULTI_FIX.ino` ではドラム入力ピンとして使用されます。書き込むスケッチと基板のスイッチ設定（SW2）が合致しているか確認してください。

   * I2C アドレスの重複を避けるため、基板上に複数の ATP3011R4-PU を実装する場合は、LSI ごとにアドレス設定（`0x2E`, `0x2F` 等）が正しく行われていることを確認してください。

---
## 9. EXINT 割り込みによる BGM 演奏

MZ-2000 のゲームなどで、BGM を一定のテンポで鳴らすための機能です。BASIC のループが重くなっても、テンポが乱れません。デモ動画: https://youtu.be/vsmBn3RxtVs

### 9.1 仕組み
1. A1（`CLOCK_UNIT4.ino`）が、BPM から決まる一定の周期で、MZ-2000 の /EXINT に割り込み要求を出します（D10 → J1 の b19）。
2. MZ-2000 側の演奏ルーチン（Z80 マシン語）が、割り込みのたびに、曲データを 1 ステップ進めて、CMU-800 に音を出します。
3. 演奏ルーチンは、割り込みのたびに、CH8 に ACK（CV=2）を書いて、A1 に「受け取った」ことを知らせます。

テンポの変更や EXINT の ON/OFF は、MZ-2000 のプログラムから CH8 コマンドで行えます。

### 9.2 配線
* **A1 の D10 → /EXINT（J1 の b19）**。Rev.1.0 では、基板上で配線済みです。MZ-2000 側で、プルアップされています。A1 は、LOW と Hi-Z を切り替えて出力します。
* **MZ-2000 の RESET → A1 の D12**（正論理）は、**Rev.1.0 では未接続**で、スケッチも使わない設定です（`USE_MZRESET 0`）。そのため、MZ-2000 をリセットしても、A1 は EXINT を止めません。
  * **MZ-2000 をリセットする前や、LOAD する前に、ソフトで EXINT を止めてください**（CH8 コマンド CV=62。[SOFT/README.md](SOFT/README.md) の 7.5）。EXINT が出たままだと、LOAD などが失敗します。
  * ソフトで止められなかった場合は、**RST1 ボタンで A1 をリセット**するか、**基板ごと装置の電源を入れ直して**ください。
  * 将来のオプション: J1 の RST（b17）から D12 に配線して、スケッチの `USE_MZRESET` を 1 にすると、MZ-2000 のリセットで、自動で EXINT が OFF になります。

### 9.3 CH8 コマンド
MZ-2000 から、CMU-800 の CH8 に、次の値（CV）を書きます。

| CV | 意味 |
|---|---|
| 0 | 何もしない |
| 1 | BPM=0（テンポクロック停止） |
| 2 | ACK（受け取りの知らせ）。演奏ルーチンが、割り込みのたびに自動で送ります |
| 3〜60 | BPM ＝ CV × 4（12〜240 BPM。4 BPM 刻み） |
| 61 | EXINT ON |
| 62 | EXINT OFF |
| 63 | ATP で、登録した音声を発声 |

詳しい使い方（BASIC から呼ぶ手順、割り込みの開始と終了の順番）は、[SOFT/README.md](SOFT/README.md) を見てください。**割り込みの開始手順を間違えると、何も起動しなくなります。**

### 9.4 MZ-2000 側のソフト
| ファイル | 役割 |
|---|---|
| `SOFT/bgm_cmu800_v2.2/bgm_cmu800_v2.2.z80` | 演奏ルーチン（Z80、AILZ80ASM 用）。割り込み基板に対応した最初の版 |
| `SOFT/mid2bgm_gui/mid2bgm_gui.py` | MIDI から曲データへの変換ツール（GUI 付き） |
| `SOFT/README.md` | BASIC からの使い方、曲データの作り方、トラブルシューティング |

---
## 10. 改版履歴

* **Rev.1.0**（2026-11-23）
  * /EXINT 追加（EXINT 専用の出力）、CH8 コマンド対応
  * DC プラグ追加、DC 入力に保護ダイオード追加
  * クロックコネクタを、入力から出力に変更（実機 CMU-800 のテンポ設定用）
  * クロック切替と 8255 の RD 有効/無効を、1 つのスイッチ（SW2）に統一
  * Arduino の電源を、VIN から 5V に修正
  * ドラム信号（A6, A7）にプルアップ追加
  * 74LS138, 74LS139, 8255 にバイパスコンデンサ追加
* **Rev.0.3**: MIDI 出力、ドラム入力、テンポクロック、VOICE_RST、手動リセット追加。8255 の RD の有効/無効を選択可能に
* **Rev.0.2**: バグ修正版（8255 の RD 固定、ポートアサインのミス、Arduino と ATP 間の I2C の接続ミスなど）
