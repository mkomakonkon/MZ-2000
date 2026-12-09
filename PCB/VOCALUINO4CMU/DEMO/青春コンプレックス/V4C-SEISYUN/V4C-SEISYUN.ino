/*
============================================================
  VOCALUINO4CMU - Serial Tempo Clock & Singing & CH8 Command

  ファイル名 : V4C-SEISYUN.ino  (V4C = VOCALUINO4CMU + 曲名)
  作成日     : 2026-12-07
  ベース     : CLOCK_UNIT4.ino (テンポクロック・CH8コマンド)
               VOCALUINO4U_seisyun.ino (ATP3011R4 で歌詞を歌うルーチン)
  変更点     : ・EXINT 機能(D10出力・保持モード・ACK・MZリセット検出 D12)を削除
               ・CH8 CV=2 を「歌詞リセット」に変更 (旧 VOICE_RST(D9) の代わり)
                 ※ D9 はテンポクロック出力なので、VOICE_RST 入力は使えない
               ・CV=61 を「テンポ直接指定(10進3回方式)」に変更 (旧 EXINT ON)
               ・CV=62 (旧 EXINT OFF) は削除し、何もしない(予約)
               ・CV=63 の長文発声(セリフ)は残す
               ・ATP3011 は atp1 (0x2E) 1台のみ使用

【機能】
  1. D9ピンからのハードウェア・テンポクロック出力
     - 起動時は DEFAULT_BPM (この曲は190BPM)
     - PCのシリアルモニタ（115200bps）から数値入力でBPM変更
  2. 歌唱 (SING_CH、既定 CH1 = Q0。SING_CH=0 で歌わない＝インスト版)
     - ゲート立ち下がり : VD[5:0] を音階として、歌詞を1つ進めて発声
     - ゲート立ち上がり : 発声停止 (Break)
  3. CH8 (Q7) のゲート立ち下がり時、VD[5:0] (CV) をコマンド番号として実行
     CV=0      : 何もしない
     CV=1      : BPM=0 (テンポクロック停止)
     CV=2      : 歌詞リセット (歌詞インデックスを先頭に戻す)
     CV=3〜60  : BPM = CV x 4 (12〜240BPM)
     CV=61     : テンポ直接指定。続けて2つの値を送る
                   CV=61 → CV=上の桁(0〜63) → CV=1の位(0〜9)
                   BPM = 上の桁 x 10 + 1の位  (0〜639BPM、1BPM刻み)
                   例: 135BPM → 61, 13, 5    96BPM → 61, 9, 6
                 ・CV=61 の後の2つは「数値」として受け取る(2や63でもコマンドにならない)
                 ・1の位が10以上なら、その指定は取り消す
                 ・値が BPM_ARG_TIMEOUT_MS 以上来なければ、その指定は取り消す
     CV=62     : 何もしない (予約)
     CV=63     : 長文(セリフ)を順番に発声 (歌唱中なら止めてから話す)
  ※ CH8 コマンドと歌唱は同じイベントキューで順番に処理するので、
     「歌詞リセット」と「発声」の前後関係は、MZ側で送った順番どおりになる。
============================================================
*/

#include <AquesTalk.h>
#include <Wire.h>
#include <string.h>
#include <avr/pgmspace.h>

// ============================================================
//  曲ごとの設定 (別の曲を作るときは、ここと歌詞データを書き換える)
// ============================================================
// 起動時のテンポ。楽曲データでテンポ指定を省略できる
#define DEFAULT_BPM 190.0   // この曲(SEISYUN)は 190BPM

// 歌わせるCHを 1〜7 で指定 (CH8はコマンド用)
//   0 = 歌わない(インスト版)。CH1〜CH7 をすべて楽器パートに使える
//       CV=63 のセリフ、テンポ、CH8コマンドは今までどおり動く
#define SING_CH 1
// 歌詞データ (string_table) は、ファイルの中ほど「歌詞データ登録」にある
// ============================================================

// AquesTalk (atp1) インスタンス
AquesTalk atp1(AQTK_I2C_ADDR); // デフォルトI2Cアドレス(0x2E)

// ------------------------------------------------------------
// MIDI NoteNo から Aquestalk のピッチに変換
// ------------------------------------------------------------
const uint16_t m2t[127] PROGMEM = {
230, //NOTE_C3,No_48
216, //NOTE_CS3,No_49
203, //NOTE_D3,No_50
190, //NOTE_DS3,No_51
179, //NOTE_E3,No_52
168, //NOTE_F3,No_53
157, //NOTE_FS3,No_54
147, //NOTE_G3,No_55
138, //NOTE_GS3,No_56
129, //NOTE_A3,No_57
121, //NOTE_AS3,No_58
113, //NOTE_B3,No_59
230, //NOTE_C3,No_48
216, //NOTE_CS3,No_49
203, //NOTE_D3,No_50
190, //NOTE_DS3,No_51
179, //NOTE_E3,No_52
168, //NOTE_F3,No_53
157, //NOTE_FS3,No_54
147, //NOTE_G3,No_55
138, //NOTE_GS3,No_56
129, //NOTE_A3,No_57
121, //NOTE_AS3,No_58
113, //NOTE_B3,No_59
230, //NOTE_C3,No_48
216, //NOTE_CS3,No_49
203, //NOTE_D3,No_50
190, //NOTE_DS3,No_51
179, //NOTE_E3,No_52
168, //NOTE_F3,No_53
157, //NOTE_FS3,No_54
147, //NOTE_G3,No_55
138, //NOTE_GS3,No_56
129, //NOTE_A3,No_57
121, //NOTE_AS3,No_58
113, //NOTE_B3,No_59
230, //NOTE_C3,No_48
216, //NOTE_CS3,No_49
203, //NOTE_D3,No_50
190, //NOTE_DS3,No_51
179, //NOTE_E3,No_52
168, //NOTE_F3,No_53
157, //NOTE_FS3,No_54
147, //NOTE_G3,No_55
138, //NOTE_GS3,No_56
129, //NOTE_A3,No_57
121, //NOTE_AS3,No_58
113, //NOTE_B3,No_59
230, //NOTE_C3,No_48
216, //NOTE_CS3,No_49
203, //NOTE_D3,No_50
190, //NOTE_DS3,No_51
179, //NOTE_E3,No_52
168, //NOTE_F3,No_53
157, //NOTE_FS3,No_54
147, //NOTE_G3,No_55
138, //NOTE_GS3,No_56
129, //NOTE_A3,No_57
121, //NOTE_AS3,No_58
113, //NOTE_B3,No_59
106, //NOTE_C4,No_60
98, //NOTE_CS4,No_61
92, //NOTE_D4,No_62
86, //NOTE_DS4,No_63
81, //NOTE_E4,No_64
75, //NOTE_F4,No_65
69, //NOTE_FS4,No_66
65, //NOTE_G4,No_67
60, //NOTE_GS4,No_68
55, //NOTE_A4,No_69
51, //NOTE_AS4,No_70
47, //NOTE_B4,No_71
44, //NOTE_C5,No_72
40, //NOTE_CS5,No_73
37, //NOTE_D5,No_74
34, //NOTE_DS5,No_75
31, //NOTE_E5,No_76
28, //NOTE_F5,No_77
25, //NOTE_FS5,No_78
23, //NOTE_G5,No_79
21, //NOTE_GS5,No_80
18, //NOTE_A5,No_81
16, //NOTE_AS5,No_82
14, //NOTE_B5,No_83
13, //NOTE_C6,No_84
11, //NOTE_CS6,No_85
9, //NOTE_D6,No_86
8, //NOTE_DS6,No_87
6, //NOTE_E6,No_88
5, //NOTE_F6,No_89
3, //NOTE_FS6,No_90
2, //NOTE_G6,No_91
1, //NOTE_GS6,No_92
0, //NOTE_A6,No_93
16, //NOTE_AS6,No_94
14, //NOTE_B6,No_95
13, //NOTE_C7,No_96
11, //NOTE_CS7,No_97
9, //NOTE_D7,No_98
8, //NOTE_DS7,No_99
6, //NOTE_E7,No_100
5, //NOTE_F7,No_101
3, //NOTE_FS7,No_102
2, //NOTE_G7,No_103
1, //NOTE_GS7,No_104
0, //NOTE_A7,No_105
16, //NOTE_AS7,No_106
14, //NOTE_B7,No_107
13, //NOTE_C8,No_108
11, //NOTE_CS8,No_109
9, //NOTE_D8,No_110
8, //NOTE_DS8,No_111
};

// ------------------------------------------------------------
// 発声データ登録
// 送信可能データは32byte(30文字)
// ------------------------------------------------------------
//                                 10        20        30
//                        123456789012345678901234567890
const char a[] PROGMEM = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char i[] PROGMEM = "iiiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char u[] PROGMEM = "uuuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char e[] PROGMEM = "eeeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char o[] PROGMEM = "ooooooooooooooooooooooooooooo";
const char ka[] PROGMEM = "kaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char ki[] PROGMEM = "kiiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char ku[] PROGMEM = "kuuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char ke[] PROGMEM = "keeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char ko[] PROGMEM = "koooooooooooooooooooooooooooo";
const char ga[] PROGMEM = "gaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char gi[] PROGMEM = "giiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char gu[] PROGMEM = "guuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char ge[] PROGMEM = "geeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char go[] PROGMEM = "goooooooooooooooooooooooooooo";
const char sa[] PROGMEM = "saaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char si[] PROGMEM = "siiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char su[] PROGMEM = "suuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char se[] PROGMEM = "seeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char so[] PROGMEM = "soooooooooooooooooooooooooooo";
const char za[] PROGMEM = "zaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char zi[] PROGMEM = "ziiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char zu[] PROGMEM = "zuuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char ze[] PROGMEM = "zeeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char zo[] PROGMEM = "zoooooooooooooooooooooooooooo";
const char ta[] PROGMEM = "taaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char ti[] PROGMEM = "tiiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char tu[] PROGMEM = "tuuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char te[] PROGMEM = "teeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char to[] PROGMEM = "toooooooooooooooooooooooooooo";
const char da[] PROGMEM = "daaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char di[] PROGMEM = "diiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char du[] PROGMEM = "duuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char de[] PROGMEM = "deeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char doo[] PROGMEM = "doooooooooooooooooooooooooooo";
const char na[] PROGMEM = "naaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char ni[] PROGMEM = "niiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char nu[] PROGMEM = "nuuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char ne[] PROGMEM = "neeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char no[] PROGMEM = "noooooooooooooooooooooooooooo";
const char ha[] PROGMEM = "haaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char hi[] PROGMEM = "hiiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char hu[] PROGMEM = "huuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char fu[] PROGMEM = "fuuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char he[] PROGMEM = "heeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char ho[] PROGMEM = "hoooooooooooooooooooooooooooo";
const char ba[] PROGMEM = "baaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char bi[] PROGMEM = "biiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char bu[] PROGMEM = "buuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char be[] PROGMEM = "beeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char bo[] PROGMEM = "boooooooooooooooooooooooooooo";
const char pa[] PROGMEM = "paaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char pi[] PROGMEM = "piiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char pu[] PROGMEM = "puuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char pe[] PROGMEM = "peeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char po[] PROGMEM = "poooooooooooooooooooooooooooo";
const char ma[] PROGMEM = "maaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char mi[] PROGMEM = "miiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char mu[] PROGMEM = "muuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char me[] PROGMEM = "meeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char mo[] PROGMEM = "moooooooooooooooooooooooooooo";
const char mya[] PROGMEM = "myaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char myu[] PROGMEM = "myuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char mye[] PROGMEM = "myeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char myo[] PROGMEM = "myooooooooooooooooooooooooooo";
const char ya[] PROGMEM = "yaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char yi[] PROGMEM = "yiiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char yu[] PROGMEM = "yuuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char ye[] PROGMEM = "yeeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char yo[] PROGMEM = "yoooooooooooooooooooooooooooo";
const char ra[] PROGMEM = "raaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char ri[] PROGMEM = "riiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char ru[] PROGMEM = "ruuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char re[] PROGMEM = "reeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char ro[] PROGMEM = "roooooooooooooooooooooooooooo";
const char wa[] PROGMEM = "waaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char wo[] PROGMEM = "woooooooooooooooooooooooooooo";
const char n[] PROGMEM =  "n----------------------------";
const char kya[] PROGMEM = "kyaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char kyu[] PROGMEM = "kyuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char kyo[] PROGMEM = "kyooooooooooooooooooooooooooo";
const char gya[] PROGMEM = "gyaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char gyu[] PROGMEM = "gyuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char gyo[] PROGMEM = "gyooooooooooooooooooooooooooo";
const char sya[] PROGMEM = "syaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char syu[] PROGMEM = "syuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char sye[] PROGMEM = "syeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char syo[] PROGMEM = "syooooooooooooooooooooooooooo";
const char ja[] PROGMEM =  "jaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char ji[] PROGMEM =  "jiiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char ju[] PROGMEM =  "juuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char je[] PROGMEM =  "jeeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char jo[] PROGMEM =  "joooooooooooooooooooooooooooo";
const char cha[] PROGMEM = "chaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char tya[] PROGMEM = "tyaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char chu[] PROGMEM = "chuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char tyu[] PROGMEM = "tyuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char che[] PROGMEM = "cheeeeeeeeeeeeeeeeeeeeeeeeeee";
const char cho[] PROGMEM = "chooooooooooooooooooooooooooo";
const char tyo[] PROGMEM = "tyooooooooooooooooooooooooooo";
const char thi[] PROGMEM = "thiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char dhi[] PROGMEM = "dhiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char nya[] PROGMEM = "nyaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char nyu[] PROGMEM = "nyuuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char nyo[] PROGMEM = "nyooooooooooooooooooooooooooo";
const char bya[] PROGMEM = "byaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char byu[] PROGMEM = "byuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char byo[] PROGMEM = "byoooooooooooooooooooooooooo";
const char pya[] PROGMEM = "pyaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char pyu[] PROGMEM = "pyuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char pyo[] PROGMEM = "pyoooooooooooooooooooooooooo";
const char rya[] PROGMEM = "ryaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char ryu[] PROGMEM = "ryuuuuuuuuuuuuuuuuuuuuuuuuuu";
const char ryo[] PROGMEM = "ryoooooooooooooooooooooooooo";
const char twu[] PROGMEM = "twuuuuuuuuuuuuuuuuuuuu";
const char fa[] PROGMEM = "faaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const char fi[] PROGMEM = "fiiiiiiiiiiiiiiiiiiiiiiiiiiii";
const char fe[] PROGMEM = "feeeeeeeeeeeeeeeeeeeeeeeeeeee";
const char fo[] PROGMEM = "foooooooooooooooooooooooooooo";
const char pai[] PROGMEM = "pai";
const char lets[] PROGMEM = "rextu_tu";
const char goi[] PROGMEM = "goiiiiiiiiiiiiiiiiiiiii";
const char en[] PROGMEM = "ennnnnnnnnnnnnnnnnnnnn";
const char joy[] PROGMEM = "jooiiiiiiiiiiiiii";
const char desu[] PROGMEM = "deeesu";
const char deesu[] PROGMEM = "deeeeeesu";
const char deeesu[] PROGMEM = "deeeeeeeeeesu";
const char hen[] PROGMEM = "heeeeeeeeennnnnnnnnnnnn";
const char zen[] PROGMEM = "zennnnnnnnnnnnnnnnnnnnn";
const char kai[] PROGMEM = "kaaiiiiiiiiiiiiii";
const char man[] PROGMEM = "maannnnnnnnnnnnnnnnnnnnn";
const char rin[] PROGMEM = "riinnnnnnnnnnnnnnnnnnnnn";
const char masu[] PROGMEM = "maaaaaaa_su";
const char gen[] PROGMEM = "geennnnnnnnnnnnnnnnnnnnn";
const char zin[] PROGMEM = "ziinnnnnnnnnnnnnnnnnnnnn";
const char komo[] PROGMEM = "komoo";
const char teen[] PROGMEM = "teeeennnn";
const char kara[] PROGMEM = "kaaaaraa";
const char mawa[] PROGMEM = "maawaa";
const char zutto[] PROGMEM = "zuutto";
const char kin[] PROGMEM = "kiiinnnn";
const char sinn[] PROGMEM = "siinnn";

const char ken[] PROGMEM = "keennnnnnnnnnnnnnnnnnnnn";
const char tai[] PROGMEM = "taaiiiiiiiiiiiiii";
const char hon[] PROGMEM = "honnnnnnnnnnnnnnnnnnnnn";
const char nin[] PROGMEM = "ninnnnnnnnnnnnnnnnnnnnn";
const char nen[] PROGMEM = "neennnn";
const char mae[] PROGMEM = "maaee";
const char naaai[] PROGMEM = "na--------------------i----";
const char siiku[] PROGMEM = "siiikuu";
const char geeki[] PROGMEM = "geeekii";

const char gan[] PROGMEM = "gaaann";
const char dan[] PROGMEM = "daann";
const char rai[] PROGMEM = "raaii";
const char runn[] PROGMEM = "ruunn";
const char nai[] PROGMEM = "naiiii";
const char naai[] PROGMEM = "naaaaaaiiii";
const char naaa[] PROGMEM = "naaaaaaaaaaaii";
const char un[] PROGMEM = "uuunnn";
const char fun[] PROGMEM = "funn";
const char ren[] PROGMEM = "rennn";
const char tann[] PROGMEM = "tann";
const char ten[] PROGMEM = "tenn";
const char jan[] PROGMEM = "jann";
const char son[] PROGMEM = "sonn";
const char yes[] PROGMEM = "ie_su";
const char hai[] PROGMEM = "hai";
const char kan[] PROGMEM = "kannnn";
const char jin[] PROGMEM = "jiiinn";
const char gin[] PROGMEM = "ginn";
const char aasu[] PROGMEM = "aaaaaa_su";
const char dai[] PROGMEM = "dai";
const char ran[] PROGMEM = "rannnnn";
const char raku[] PROGMEM = "raku";
const char tei[] PROGMEM = "tei";
const char tain[] PROGMEM = "tain";
const char sen[] PROGMEM = "sen";
const char mei[] PROGMEM = "mei";
const char teki[] PROGMEM = "teki";

// ------------------------------------------------------------
// 歌詞データ登録
// ハイフンは使っちゃダメ。エラーにならないが動作しない。
// その他エラーになるもの：do→doo,sin→sinn,run→runn,tan→tann
// ------------------------------------------------------------
const char * const string_table[] PROGMEM = {
//11小節
ku,ra,ku,se,ma,i,no,ga,su,ki,da,ta,
fu,ka,ku,ka,bu,ru,fu,u,doo,no,na,ka,
mu,jo,na,se,ka,i,wo,u,ran,da,me,wa,
doo,o,si,yo,mo,na,ku,a,i,wo,ho,si,te,ta,

//23小節
a,me,ni,nu,re,ru,no,ga,su,ki,da,ta,
ku,mo,ta,ka,o,ga,ni,a,u,ka,ra,
a,ra,si,ni,o,bi,e,te,ru,fu,ri,wo,si,te,
so,ra,ga,wa,re,ru,no,wo,ma,a,tei,tann,da,

//33小節
ka,ki,na,ra,se,
hi,ka,ri,no,fa,zu,de,
rai,me,wo,
to,doo,ro,ka,se,tain,da,a,

//41小節
u,ti,na,ra,se,
i,ta,mi,no,sa,ki,e,
doo,o,si,yo,
dai,bo,so,doo,mo,na,ko,doo,wo,

//56小節
ka,na,si,u,ta,ho,doo,su,ki,da,ta,
ya,sa,si,i,ki,mo,ti,ni,na,re,ru,ka,ra,

a,ka,ru,i,ba,syo,wo,mo,to,me,te,i,ta,
da,ke,doo,fu,re,ru,no,wa,ko,wa,ka,ta,

fu,ka,ku,mo,gu,ru,no,ga,su,ki,da,ta,
u,mi,no,so,ko,ni,mo,tu,ki,ga,a,ta,

da,re,ni,mo,i,wa,na,i,ha,zu,da,ta,
ga,
i,bi,tu,na,sen,ga,ya,mi,yo,wo,ha,si,ta,

//73小節
ka,ki,na,ra,se,
ma,zi,wa,ru,ka,ru,te,
ka,ku,mei,wo,
na,si,to,ge,te,mi,tai,na,a,

u,ti,na,ra,se,
na,ge,ki,no,fo,ru,te,
doo,o,si,yo,
tyo,hon,po,kyo,bo,na,hon,syo,wo,

//105小節
wa,ta,si,
u,tu,mu,i,te,ba,ka,ri,da,

so,re,de,i,
ne,ko,ze,no,ma,ma,
to,ra,ni,na,ri,ta,i,ka,ra,

//118小節
ka,ki,na,ra,se,
hi,ka,ri,no,fa,zu,de,
rai,me,wo,
to,doo,ro,ka,se,tain,da,a,

u,ti,na,ra,se,
i,ta,mi,no,sa,ki,e,
sa,a,i,ko,

dai,bo,so,doo,mo,na,ko,doo,wo,

syo,doo,teki,kan,jo,
ho,e,te,mi,

ka,ki,na,ra,se,
ra,i,me,i,wo,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
n,n,n,n,n,n,n,n,n,
};

// ------------------------------------------------------------
// CV=63 用の長文メッセージ(セリフ)テーブル (PROGMEM)
//   CV=63 が来るたびに、上から順番に1つずつ話す。最後まで行ったら先頭に戻る
//   曲に合わせて long_text_1, long_text_2 ... を追加して、テーブルに並べる
// ------------------------------------------------------------
const char long_text_0[] PROGMEM = "yosen/suta'-todesu.";

const char * const long_text_table[] PROGMEM = {
  long_text_0,
};

const int LONG_TEXT_COUNT = (int)(sizeof(long_text_table) / sizeof(long_text_table[0]));
int longTextIndex = 0; // 長文メッセージのカウンタ

const int LYRIC_COUNT =(int)(sizeof(string_table) / sizeof(string_table[0]));

char buffer[32];       // 発声文字列 (最大30文字 + 終端)
int x = 0;             // 歌詞インデックス

// ---------- Pins ----------
#define CLK_PIN 9      // TEMPO CLOCK 出力ピン (Timer1 OC1A)

const int PIN_S0   = A0;   // CHA
const int PIN_S1   = A1;   // CHB
const int PIN_S2   = A2;   // CHC
const int PIN_G    = A3;   // CHD = /G
const int PIN_D    = 8;    // GATE = D
const int PIN_ATP_RST = 13; // *ATP_RST

// SING_Q : 歌うCHの Q番号 (SING_CH=0 の時は、どのCHとも一致しない値にして歌わない)
const uint8_t SING_Q  = (SING_CH == 0) ? 0xFF : (uint8_t)(SING_CH - 1);

// コマンド用CH
const uint8_t CMD_CH = 8;
const uint8_t CMD_Q  = CMD_CH - 1;   // CH8 (Q7)

// CH8 コマンド番号
#define CMD_NOP         0
#define CMD_STOP        1
#define CMD_LYRIC_RESET 2
#define CMD_BPM_MIN     3
#define CMD_BPM_MAX     60
#define CMD_BPM_DIRECT  61
#define CMD_SPEAK       63

// ---------- テンポ直接指定 (CV=61) の受け取り状態 ----------
#define BPM_ARG_TIMEOUT_MS 500  // 続きの値がこの時間来なければ取り消す
uint8_t bpmArgStep = 0;         // 0:通常 1:上の桁待ち 2:1の位待ち
uint8_t bpmArgHi = 0;           // 受け取った上の桁
unsigned long bpmArgTime = 0;   // 最後に CV=61 か値を受け取った時刻

// ---------- VD input ----------
const int PIN_VD0 = 2;
const int PIN_VD1 = 3;
const int PIN_VD2 = 4;
const int PIN_VD3 = 5;
const int PIN_VD4 = 6;
const int PIN_VD5 = 7;

// ---------- Event queue ----------
enum EventType : uint8_t {
  EVENT_Q_FALL = 0,
  EVENT_Q_RISE = 1
};

struct QEvent {
  uint8_t type;
  uint8_t q;
  uint8_t vd;
};

const uint8_t EVENT_QUEUE_SIZE = 32;
volatile QEvent eventQueue[EVENT_QUEUE_SIZE];
volatile uint8_t eventHead = 0;
volatile uint8_t eventTail = 0;

// ---------- LS259 state ----------
volatile uint8_t qLatch = 0;

// ---------- Voice state ----------
bool voiceActive = false;

// ---------- Clock Variables ----------
float bpm = DEFAULT_BPM;

// ------------------------------------------------------------
// LS259 / VD 処理関数
// ------------------------------------------------------------
static inline uint8_t readVD() {
  return (uint8_t)((PIND >> 2) & 0x3F);
}

static inline uint8_t calculateQ(uint8_t s0, uint8_t s1, uint8_t s2, uint8_t g, uint8_t d) {
  uint8_t q = qLatch;
  if (!g) {
    uint8_t address = s0 | (s1 << 1) | (s2 << 2);
    if (d) q |= (uint8_t)(1u << address);
    else   q &= (uint8_t)~(1u << address);
  }
  return q;
}

static inline void pushEventFromISR(uint8_t type, uint8_t q, uint8_t vd) {
  uint8_t next = (uint8_t)((eventHead + 1) % EVENT_QUEUE_SIZE);
  if (next == eventTail) return;    // キュー満杯: 捨てる
  eventQueue[eventHead].type = type;
  eventQueue[eventHead].q = q;
  eventQueue[eventHead].vd = vd;
  eventHead = next;
}

// I2C はここでは絶対に実行しない (キューに入れるだけ)
static inline void ls259ISR_fast() {
  uint8_t pc = PINC;
  uint8_t pb = PINB;
  uint8_t s0 = (pc >> 0) & 1;
  uint8_t s1 = (pc >> 1) & 1;
  uint8_t s2 = (pc >> 2) & 1;
  uint8_t g  = (pc >> 3) & 1;
  uint8_t d  = (pb >> 0) & 1;

  uint8_t oldQ = qLatch;
  uint8_t newQ = calculateQ(s0, s1, s2, g, d);
  if (newQ == oldQ) return;

  qLatch = newQ;
  uint8_t falling = oldQ & (uint8_t)~newQ;
  uint8_t rising  = (uint8_t)~oldQ & newQ;

  if (falling) {
    uint8_t vd = readVD();
    for (uint8_t q = 0; q < 8; q++) {
      if (falling & (uint8_t)(1u << q)) pushEventFromISR(EVENT_Q_FALL, q, vd);
    }
  }

  if (rising) {
    for (uint8_t q = 0; q < 8; q++) {
      if (rising & (uint8_t)(1u << q)) pushEventFromISR(EVENT_Q_RISE, q, 0);
    }
  }
}

ISR(PCINT1_vect) { ls259ISR_fast(); }
ISR(PCINT0_vect) { ls259ISR_fast(); }

bool popEvent(QEvent &ev) {
  noInterrupts();
  if (eventTail == eventHead) {
    interrupts();
    return false;
  }
  ev.type = eventQueue[eventTail].type;
  ev.q    = eventQueue[eventTail].q;
  ev.vd   = eventQueue[eventTail].vd;
  eventTail = (uint8_t)((eventTail + 1) % EVENT_QUEUE_SIZE);
  interrupts();
  return true;
}

// ------------------------------------------------------------
// BPM設定 & Timer1 更新処理
// ------------------------------------------------------------
void applyBPM(float newBpm){
  if(newBpm < 0.0) newBpm = 0.0;
  if(newBpm > 999.0) newBpm = 999.0;

  bpm = newBpm;

  if(bpm == 0.0){
    TCCR1B &= ~((1 << CS12) | (1 << CS11) | (1 << CS10));
    digitalWrite(CLK_PIN, LOW);
    Serial.println("BPM = 0 -> Clock STOP");
    return;
  }

  float freq = bpm / 2.5;

  const float F_CPU_F = 16000000.0;
  const float N = 64.0;

  float ocr_f = (F_CPU_F / (2.0 * N * freq)) - 1.0;
  if(ocr_f < 0) ocr_f = 0;
  if(ocr_f > 65535) ocr_f = 65535;

  uint16_t ocr = (uint16_t)(ocr_f + 0.5);

  // OCR1Aを書き換える。TCNT1が新しいOCR1A以上だと、カウンタが65535まで
  // 数えて一周してしまい最大約262ms欠落するので、その場合は0に戻す。
  noInterrupts();
  OCR1A = ocr;
  if (TCNT1 >= ocr) TCNT1 = 0;
  interrupts();

  TCCR1B &= ~((1 << CS12) | (1 << CS11) | (1 << CS10));
  TCCR1B |= (1 << CS11) | (1 << CS10);

  Serial.print("BPM updated: ");
  Serial.print(bpm, 1);
  Serial.print("  Tempo Clock Freq: ");
  Serial.print(freq, 2);
  Serial.println(" Hz");
}

// ------------------------------------------------------------
// 歌詞リセット (CV=2)
// ------------------------------------------------------------
void resetLyric() {
  x = 0;
  Serial.println("Lyric RESET");
}

// ------------------------------------------------------------
// 発声データを string_table から取得
// ------------------------------------------------------------
static inline void loadSpeechString(int index) {
  if (index < 0 || index >= LYRIC_COUNT) index = 0;
  const char *p = (const char *)pgm_read_word(&string_table[index]);
  strncpy_P(buffer, p, sizeof(buffer) - 1);
  buffer[sizeof(buffer) - 1] = '\0';
}

// ------------------------------------------------------------
// 発声開始 (SING_CH の立ち下がり)
//   VD + 36 を NoteNo として、m2t テーブルでピッチに変換
// ------------------------------------------------------------
void startSing(uint8_t vd) {
  if (vd > 63) return;

  uint8_t noteNo = (uint8_t)(vd + 36);

  loadSpeechString(x);

  atp1.SetPitch(pgm_read_word(&m2t[noteNo]));
  atp1.Synthe(buffer);
  voiceActive = true;

  x++;
  if (x >= LYRIC_COUNT) x = 0;
}

// ------------------------------------------------------------
// 発声停止 (SING_CH の立ち上がり)
// ------------------------------------------------------------
void stopSing() {
  if (voiceActive) {
    atp1.Break();
    voiceActive = false;
  }
}

// ------------------------------------------------------------
// 長文発声処理 (CV=63)
//   歌唱と同じ atp1 を使うので、歌っていれば止めてから話す
// ------------------------------------------------------------
void speakLongText() {
  atp1.Break(); // 発音中ならBreak
  voiceActive = false;

  // PROGMEMから長文文字列のポインタを取得
  const char *ptr = (const char *)pgm_read_word(&long_text_table[longTextIndex]);

  atp1.SetPitch(0x0);
  atp1.SetAccent(0xff);
  atp1.SetSpeed(130);
  Serial.println("speak begin");
  atp1.SyntheP(ptr); // PROGMEM上の文字列を直接送信
  Serial.println("speak end");
  atp1.SetAccent(0x00);
  atp1.SetSpeed(190); // 歌唱用の速度に戻す (ピッチは次の発声で設定される)

  // インデックスを進める
  longTextIndex++;
  if (longTextIndex >= LONG_TEXT_COUNT) longTextIndex = 0;
}

// ------------------------------------------------------------
// CH8 (Q7) コマンド処理
//   CV=0      : 何もしない
//   CV=1      : BPM=0 (停止)
//   CV=2      : 歌詞リセット
//   CV=3〜60  : BPM = CV x 4
//   CV=61     : テンポ直接指定 (続く2つの値: 上の桁, 1の位)
//   CV=62     : 何もしない (予約)
//   CV=63     : 長文(セリフ)発声
// ------------------------------------------------------------
void handleCommand(uint8_t cv) {
  // CV=61 の続き: コマンドではなく数値として受け取る
  if (bpmArgStep == 1) {
    bpmArgHi = cv;
    bpmArgStep = 2;
    bpmArgTime = millis();
    return;
  }
  if (bpmArgStep == 2) {
    bpmArgStep = 0;
    if (cv > 9) {
      Serial.print("BPM direct: 1の位が不正 (");
      Serial.print(cv);
      Serial.println(") -> 取り消し");
      return;
    }
    applyBPM((float)((uint16_t)bpmArgHi * 10 + cv));
    return;
  }

  if (cv == CMD_NOP) {
    return;
  } else if (cv == CMD_STOP) {
    applyBPM(0.0);
  } else if (cv == CMD_LYRIC_RESET) {
    resetLyric();
  } else if (cv >= CMD_BPM_MIN && cv <= CMD_BPM_MAX) {
    applyBPM((float)cv * 4.0);
  } else if (cv == CMD_BPM_DIRECT) {
    bpmArgStep = 1;              // 次の2つの値を待つ
    bpmArgTime = millis();
  } else if (cv == CMD_SPEAK) {
    speakLongText();
  }
  // 62 : 予約
}

// ------------------------------------------------------------
// setup()
// ------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  Serial.setTimeout(20);   // 改行なしの入力で loop が長く止まらないようにする
  delay(100);

  // ピン設定
  pinMode(CLK_PIN, OUTPUT);
  digitalWrite(CLK_PIN, LOW);

  pinMode(PIN_ATP_RST, OUTPUT);
  digitalWrite(PIN_ATP_RST, HIGH);

  pinMode(PIN_S0, INPUT);
  pinMode(PIN_S1, INPUT);
  pinMode(PIN_S2, INPUT);
  pinMode(PIN_G,  INPUT_PULLUP);
  pinMode(PIN_D,  INPUT_PULLUP);

  pinMode(PIN_VD0, INPUT);
  pinMode(PIN_VD1, INPUT);
  pinMode(PIN_VD2, INPUT);
  pinMode(PIN_VD3, INPUT);
  pinMode(PIN_VD4, INPUT);
  pinMode(PIN_VD5, INPUT);

  // I2C設定
  Wire.begin();
  Wire.setClock(100000L);

  atp1.SetAccent(0x00);
  atp1.SetSpeed(190);

  // Timer1 設定 (16MHz / プリスケーラ64 / CTC / OC1Aトグル)
  TCCR1A = 0;
  TCCR1B = 0;
  TCCR1B |= (1 << WGM12);
  TCCR1A |= (1 << COM1A0);

  // 初期BPM (DEFAULT_BPM) 適用
  applyBPM(bpm);

  // ピン割り込み初期化 (現在の入力状態から LS259 の初期状態を作る)
  uint8_t pc = PINC;
  uint8_t pb = PINB;
  uint8_t s0 = (pc >> 0) & 1;
  uint8_t s1 = (pc >> 1) & 1;
  uint8_t s2 = (pc >> 2) & 1;
  uint8_t g  = (pc >> 3) & 1;
  uint8_t d  = (pb >> 0) & 1;

  qLatch = calculateQ(s0, s1, s2, g, d);

  PCICR |= _BV(PCIE1);   // PCINT8〜11 = A0〜A3
  PCMSK1 |= _BV(PCINT8) | _BV(PCINT9) | _BV(PCINT10) | _BV(PCINT11);

  PCICR |= _BV(PCIE0);   // PCINT0 = D8
  PCMSK0 |= _BV(PCINT0);

  (void)PINC;
  (void)PINB;

  Serial.print("--- VOCALUINO4CMU Ready (V4C-SEISYUN)  SING_CH=");
  if (SING_CH == 0) Serial.print("0 (歌わない)");
  else              Serial.print(SING_CH);
  Serial.print("  Lyrics=");
  Serial.print(LYRIC_COUNT);
  Serial.println(" ---");
}

// ------------------------------------------------------------
// loop()
// ------------------------------------------------------------
void loop() {
  // 1. USBシリアルからの入力
  //    数値   : BPM変更
  //    R      : 歌詞リセット (CH8 CV=2 と同じ)
  if (Serial.available() > 0) {
    String input = Serial.readStringUntil('\n');
    input.trim();
    if (input.length() > 0) {
      String u = input; u.toUpperCase();
      if (u == "R" || u == "RESET") {
        resetLyric();
      } else {
        applyBPM(input.toFloat());
      }
    }
  }

  // 2. LS259イベントキューの処理 (届いた順に処理する)
  QEvent ev;
  while (popEvent(ev)) {
    if (ev.q == CMD_Q) {
      if (ev.type == EVENT_Q_FALL) handleCommand(ev.vd);
    } else if (ev.q == SING_Q) {
      if (ev.type == EVENT_Q_FALL) startSing(ev.vd);
      else                         stopSing();
    }
  }

  // 3. テンポ直接指定の取り消し (キューが空の時だけ判定する)
  //    キューに値が残っているうちは、処理が遅れているだけなので取り消さない
  if (bpmArgStep != 0 && (millis() - bpmArgTime) >= BPM_ARG_TIMEOUT_MS) {
    bpmArgStep = 0;
    Serial.println("BPM direct: 値が来ないため取り消し");
  }
}
