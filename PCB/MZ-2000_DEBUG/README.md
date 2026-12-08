20260322:シルクとピンアサインを修正済。  
タイミングが厳しいカードは動かないかもしれません。  

### 接続・使用方法(工事中)
1. MZ-2000_VOCALUINO4CMU 上の **J2**（2×22 ピンヘッダ）に変換サブ基板 `VOCALUINO4CMU-ADP` をはんだ付け・実装します。
2. 各機種用 CMU-800 インタフェースボードと `VOCALUINO4CMU-ADP` の間を **50pin フラットケーブル** で接続します。

<img src="https://github.com/mkomakonkon/MZ-2000/blob/master/PCB/MZ-2000_DEBUG/Images/IF-SIDE.png" width="300"><img src="https://github.com/mkomakonkon/MZ-2000/blob/master/PCB/MZ-2000_DEBUG/Images/DEBUG-SIDE.png" width="300"><br>
<img src="https://github.com/mkomakonkon/MZ-2000/blob/master/PCB/VOCALUINO4CMU/Images/50pinフラットケーブル.jpg" width="300"><br>
カードエッジ用のコネクタはアリエクなどで入手可能です。<br>
https://ja.aliexpress.com/item/33056457025.html?spm=a2g0o.order_list.order_list_main.116.79cf585aADnaRj&gatewayAdapt=glo2jpn<br>
ケーブルは 1 ピン同士が導通するようにストレート接続してください。<br>
これにより、MZ-2000 以外の環境でも本ボードを「CMU-800 互換の音声合成・MIDI 機器」として使用できると思います。
