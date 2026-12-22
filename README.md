# apollo-pose

**Tek bir Apollo 15 fotoğrafından, kameranın Ay yörüngesinde tam olarak nerede olduğunu bulur.**

*Recovers the 3D position and orientation of the Apollo 15 Metric Camera from a single photo, by matching it against LRO/Kaguya terrain rendered under the Sun direction at capture time. No position prior, no trained model.*

Program fotoğrafı ve çekim saatini alır, 1350 × 900 km'lik bir bölgenin tamamını arar ve enlem, boylam, irtifa ile bakış yönünü verir.

**[Canlı 3B demo →](https://emirhansaral1903.github.io/apollo-pose/)** Kameraları Ay üzerinde görün, fotoğrafların araziye nasıl oturduğunu izleyin.

![Fotoğraf, bulunan konumdan render ve dama tahtası karşılaştırması](docs/overlay.jpg)

*Solda 1971 fotoğrafı, ortada bulunan konumdan render edilen arazi, sağda ikisi dama tahtası gibi iç içe. Son satırda 40° eğik bir kare: Ay ufku ve uzay aracının bir parçası da görünüyor.*

## Sonuçlar

| Ölçüm | Sonuç |
|---|---|
| **Kör test:** yöntem dondurulduktan sonra rastgele seçilen kareler | **9 / 10** bulundu, yanlış konum yok (7 dik, 3 eğik; Güneş 57-80°) |
| Geliştirme kareleri, konum ipucu olmadan | 15 / 15 (12 dik, 3 eğik; Güneş 19-71°) |
| Sentetik fotoğraflarda konum hatası (24 deneme) | medyan **11 m**, en kötü 37 m |
| Gerçek dik karelerde lazer altimetreyle fark (4 kare) | medyan 61 m, en kötü 84 m |
| Eşleşmelerin iki ayrı yarısından çıkan konumların farkı | geliştirme: medyan 28 m, en kötü 470 m; kör: medyan 93 m, en kötü 369 m |
| 1971 yörünge kaydıyla fark | geliştirme: 0,9-2,0 km; kör: 1,3-2,7 km |

**Kör test nasıl yapıldı?** `3c74b4f` sürümünden sonra algoritmaya dokunulmadı. Karoya düşen, daha önce kullanılmamış 16 aday kareden 10'u sabit tohumla rastgele çekildi. Bulunamayan tek kare (AS15-M-2570) 40° eğik, soluk ve düşük kontrastlı; program 60 olan eşleşme eşiğine ulaşamadığı (42) için sonucu reddetti. Reddedilen konum aslında doğru yerdeydi (1971 kaydına 1,2 km), ama eşik sonuca bakılarak değiştirilmedi.

**Güneş yönü neden önemli?** Arazi çekim anındaki Güneş yerine alışılmış sabit harita ışığıyla aydınlatılınca 12 dik kareden yalnızca 4'ü bulunuyor; doğru Güneş ile 12'si de.

Kare kare tablo: [results/README.md](results/README.md)

### 1971 yörünge kaydı neden "doğru cevap" değil?

NASA'nın o dönemki yörünge tablosu kendi belirsizliğini yaklaşık 2 km olarak veriyor. Aradaki fark da bu düzeyde ve çoğunlukla aynı yönde: geliştirme karelerinde ortalama 1,1 km batı ve 0,8 km kuzey, kör testte 1,3 km batı ve 0,5 km kuzey. Bu, eski ve yeni Ay koordinat sistemleri arasında sistematik bir kayma olduğunu düşündürüyor. Bu yüzden doğruluk ayrıca lazer altimetre, yarı-yarıya tutarlılık ve sentetik fotoğraflarla ölçüldü.

### NASA tablosunda bulunan hata

AS15-M-0560 karesinde program, tablodan 919 km uzakta bir konum buldu. Hatalı olan tabloydu: mikrofilmden OCR ile aktarılırken Y koordinatı `1027.05` yerine `107.05` olmuş. Aynı satırdaki nadir noktası bunu doğruluyor. Aynı tutarlılık kontrolü tablodaki 2072 satırın 81'ini işaretliyor; `apollo_pose/ephemeris.py` bu satırlarda nadir noktasını kullanıyor.

## Nasıl çalışıyor?

1. **Güneş yönü.** Çekim saatinden hesaplanır. Aynı krater farklı ışıkta bambaşka göründüğü için arazi, fotoğrafın çekildiği andaki Güneş ile aydınlatılır.
2. **Render.** Gölgeleme ve düşen gölgelere ek olarak dik yamaçlar daha parlak çizilir. Güneş yükselince gölgeler kaybolur ve geriye asıl bu parlaklık kalır.
3. **Bölgesel arama.** Yaklaşık 3800 yön ve irtifa kombinasyonunun her biri, Ay'ın eğriliği hesaba katılarak haritaya izdüşürülür ve FFT ile tüm bölgede aranır.
4. **İnce ayar.** Bulunan konumdan perspektif görüntü üretilir, krater gibi belirgin noktalar fotoğrafla eşleştirilir ve poz PnP + RANSAC + en küçük karelerle çözülür. Bu, artan çözünürlükte dört kez tekrarlanır.

Kamera modeli Apollo 15 cihaz çekirdeğinden gelir: 76,054 mm odak uzaklığı, 73,774° görüş açısı ve radyal bozulma katsayıları.

## Kurulum ve kullanım

```
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -e ".[test]"
python scripts/download_data.py   # yaklaşık 530 MB
```

```
python -m apollo_pose data/raw/AS15-M-0410_MED.png --time 1971-07-31T02:11:11
```

Eğik karelerde yaklaşık eğimi verin (yönü gerekmez): `--tilt 25`

| Komut | Ne yapar |
|---|---|
| `python scripts/evaluate.py` | Tüm kareleri çözer, bağımsız ölçümlerle karşılaştırır |
| `python scripts/evaluate.py --sun fixed` | Aynısını sabit harita ışığıyla yapar |
| `python scripts/synthetic.py` | Cevabı bilinen sentetik fotoğraflarda hatayı ölçer |
| `python scripts/report.py` | `results/README.md` dosyasını üretir |
| `python scripts/build_demo.py` | 3B görüntüleyicinin verisini üretir |
| `pytest` | Testler; indirilen veriye ihtiyaç duymaz |

**3B görüntüleyici:** [canlı sürüm](https://emirhansaral1903.github.io/apollo-pose/) ya da yerelde `docs/index.html` dosyasını tarayıcıda açın (Three.js internetten yüklenir).

## Sınırlar

- Yalnızca 0-30° K, 0-45° D karosu ve bu karoya düşen 25 Apollo 15 karesi denendi. Kör test de aynı bölgeden; başka bölgeler ve görevler denenmedi.
- Kör test karelerinde geçerli lazer ölçümü olmadığı için konumları yalnızca 1971 kaydı ve iç tutarlılıkla doğrulandı.
- Çekim saati ve eğik karelerde yaklaşık kamera eğimi girdi olarak veriliyor.
- Eğik karelerde belirsizlik daha yüksek. AS15-M-1415'te eşleşmelerin iki yarısı 470 m farklı konum veriyor; 0845'te menzil lazer ölçümünden 1,3 km farklı ve nedeni araştırılmadı.
- Hasselblad gibi elde çekilmiş fotoğraflar desteklenmiyor.

## Veri kaynakları

- Fotoğraflar: NASA/JSC/Arizona State University, [Apollo Image Archive](https://apollo.im-ldi.com/). Bu depodaki küçük kopyalar [kullanım koşulları](https://apollo.im-ldi.com/ABOUT_SCANS/index.html#AcceptableUse) uyarınca eğitim ve araştırma amaçlıdır; MIT lisansı yalnızca kodu kapsar.
- Arazi: [SLDEM2015](https://pgda.gsfc.nasa.gov/products/54), LOLA ve Kaguya ekipleri (Barker ve ark., 2016).
- Yörünge: [Apollo 15 Photographic Ephemeris Support Data](https://doi.org/10.17189/1518445), NASA PDS.
