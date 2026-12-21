## 20261221追記<br>SLOT2を示すシルクの位置が約2mmずれていました…<br>MZ-2000_DEBUG2をカットする場合は2mm大きめにカットしてください。<br>修正版の3版を公開しました。  

20260322:シルクとピンアサインを修正済。  
タイミングが厳しいカードは動かないかもしれません。  

### 接続・使用方法  
1. **F1**にPTCまたはジャンパー線をはんだ付けします。(過去にDEBUG中に電源-GNDをショートしたことがあるため)
2. 各機種用 CMU-800 インタフェースボードと `VOCALUINO4CMU-ADP` の間を **50pin フラットケーブル** で接続します。

<img src="https://github.com/mkomakonkon/MZ-2000/blob/master/PCB/MZ-2000_DEBUG/Images/IF-SIDE.png" width="300"><img src="https://github.com/mkomakonkon/MZ-2000/blob/master/PCB/MZ-2000_DEBUG/Images/DEBUG-SIDE.png" width="300"><br>
<img src="https://github.com/mkomakonkon/MZ-2000/blob/master/PCB/VOCALUINO4CMU/Images/50pinフラットケーブル.jpg" width="300"><br>
カードエッジ用のコネクタはアリエクなどで入手可能です。<br>
https://ja.aliexpress.com/item/33056457025.html?spm=a2g0o.order_list.order_list_main.116.79cf585aADnaRj&gatewayAdapt=glo2jpn<br>
ケーブルは 1 ピン同士が導通するようにストレート接続してください。<br>
ケーブルは長すぎると動作が不安定になります。80cmではNG,70cmでは今のところ問題なしです。  

<img src="https://github.com/mkomakonkon/MZ-2000/blob/master/PCB/MZ-2000_DEBUG/Images/picture.png" width="300">  
こちらのコネクタもアリエクなどで入手可能です。<br>
[44ピンライトアングル](https://ja.aliexpress.com/item/4001146953252.html?spm=a2g0o.order_list.order_list_main.118.771a585aDmi7cl&gatewayAdapt=glo2jpn)<br>
[44ピンストレート](https://ja.aliexpress.com/item/4000490392119.html?spm=a2g0o.order_list.order_list_main.133.771a585aDmi7cl&gatewayAdapt=glo2jpn)<br>
