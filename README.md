# apollo-pose

**Türkçe** | [English](README.en.md)

**Tek bir Apollo 15 veya 17 fotoğrafından, kameranın Ay yörüngesinde tam olarak nerede olduğunu bulur.**

*Recovers the 3D position and orientation of the Apollo 15 and 17 Metric Cameras from a single photo, by matching it against LRO/Kaguya terrain rendered under the Sun direction at capture time. No position prior, no trained model.*

Program fotoğrafı ve çekim saatini alır, 60° güney ile 60° kuzey arasındaki **bütün Ay yüzeyini** arar ve enlem, boylam, irtifa ile bakış yönünü verir. GPU yoksa 1350 × 900 km'lik bir bölgeyi işlemciyle de arayabilir.

**[Canlı 3B demo →](https://emirhansaral1903.github.io/apollo-pose/?lang=tr)** Apollo 15'i yakın yüzde, [Apollo 17'yi arka yüzde](https://emirhansaral1903.github.io/apollo-pose/?lang=tr#17) görün; fotoğrafların araziye nasıl oturduğunu ya da [tüm Ay'da aramanın](https://emirhansaral1903.github.io/apollo-pose/?lang=tr#ay) doğru yeri nasıl bulduğunu izleyin. Bulunamayan iki kare de orada.

![Fotoğraf, bulunan konumdan render ve dama tahtası karşılaştırması](docs/overlay.jpg)

*Solda 1971 fotoğrafı, ortada bulunan konumdan render edilen arazi, sağda ikisi dama tahtası gibi iç içe. Son satırda 40° eğik bir kare: Ay ufku ve uzay aracının bir parçası da görünüyor.*

## Sonuçlar

### Tüm Ay'da arama: kör test

Ay'ın dört bir yanından, daha önce hiç kullanılmamış bölgelerde çekilmiş 20 dik kare. Program hangi bölgeye bakacağını bilmeden 60° G - 60° K arasını (Ay yüzeyinin %87'si) aradı:

| | Apollo 15 | Apollo 17 | Toplam |
|---|---|---|---|
| Doğru bulunan | 10 / 10 | 9 / 10 | **19 / 20** |
| Yanlış yeri "bulundu" diye bildirme | 0 | 0 | **0** |
| Doğru yerin 30 aday içindeki sırası | hep 1. | hep 1. | |
| Uyuşan nokta sayısı (eşik 60) | 69-845 | 62-514 | |
| NASA yörünge kaydıyla fark | 1,2-4,8 km | 2,1-3,1 km | |
| Eşleşmelerin iki yarısından çıkan konumların farkı (medyan / en kötü) | | | 167 / 649 m |

Kare başına süre dizüstü RTX 4060 ile 36-309 saniye, medyan 89 saniye.

- **Kurallar önceden sabitlendi.** Yöntem `e4c92a7`'de donduruldu. Seçim kuralı ve kareler, fotoğraflar indirilmeden `eb50dfd`'de kaydedildi. Kareler sabit tohumla, her görevde boylama göre 10 gruptan birer tane çekildi.
- **Bulunamayan kare:** AS17-M-1479, Krizler Denizi'nin neredeyse dümdüz tabanında çekilmiş. Doğru yer 30 adayın arasına giremedi ve program "bulunamadı" dedi. Sonradan yapılan bir incelemede, NASA'nın verdiği yerden başlatıldığında 62 eşleşmeyle doğru konuma ulaştı; yani kareyi kaçıran, arama aşaması. Bu inceleme sonucu değiştirmez, kare bulunamadı sayılır.
- **Sınıra yakın kareler:** Dört karede (1098, 1614, 0136 ve 2034) eşleşme sayısı 62-74, yani eşiğin hemen üstünde. Hepsinde Güneş 64° ve üzerinde; gölgeler kaybolunca arazi zor tanınıyor. Bu sonuçlar kırılgan: 2034 kendi bulunan konumundan yeniden çözülünce 57 eşleşmede kalıyor.
- **En büyük fark:** AS15-M-0136 NASA kaydından 4,8 km uzakta, neredeyse tamamen kuzey yönünde. Eşleşmelerin iki yarısı ise birbirinden yalnızca 193 m farklı konum veriyor. Bu yüzden farkın çoğu muhtemelen 1971 kaydından geliyor, ama bağımsız bir ölçümle doğrulanmadı.

### Tüm Ay'da arama: önceki kareler

Bölge içi aramada daha önce çözülmüş 35 kare, bu kez bölge ipucu olmadan. Yeni bir kör test değildir.

| | Apollo 15 geliştirme | Apollo 15 test | Apollo 17 test (arka yüz) |
|---|---|---|---|
| Doğru bulunan, dik kareler | 12 / 12 | 7 / 7 | 7 / 7 |
| Doğru bulunan, eğik kareler (7-40°) | 3 / 3 | 2 / 3 | 3 / 3 |
| Uyuşan nokta sayısı (eşik 60) | 65-487 | 100-296 | 348-838 |
| NASA yörünge kaydıyla fark | 0,7-2,0 km | 1,1-2,7 km | 1,2-2,9 km |

Bulunamayan eğik kare yine AS15-M-2570: program doğru yere ulaştı, ama 54 eşleşmeyle eşiğin altında kaldığı için sonucu reddetti. Eğik karelerde daha sık bir arama ızgarası kullanılıyor ve kare başına süre 9-18 dakikaya çıkıyor.

İki testin 55 karesinde toplam 1650 aday denendi; yanlış yerdeki adayların hiçbiri tutarlı bir çözüm üretmedi. Arama ızgarası yalnızca Apollo 15 geliştirme karelerine bakılarak seçildi. Yanlış adaylar yalnızca küresel haritayla (237 m/piksel) elenir; bölgenin ayrıntılı haritası varsa kazanan konum onunla inceltilir. Kör testte ayrıntılı harita kullanılmadı.

### Bölge içinde arama

| | Apollo 15 geliştirme | Apollo 15 kör test | Apollo 17 kör test |
|---|---|---|---|
| Bölge | yakın yüz, düz denizler | aynı bölge | **arka yüz, kraterli yüksek arazi** |
| Güneş yüksekliği | 19-71° | 57-80° | 2-42° |
| Konum ipucu olmadan bulunan | 15 / 15 | 9 / 10 | **10 / 10** |
| Eşleşmelerin iki yarısından çıkan konumların farkı (medyan / en kötü) | 28 / 470 m | 93 / 369 m | 29 / 219 m |
| Lazer altimetreyle fark, 10°'den az eğik kareler (medyan / en kötü) | 61 / 84 m (4 kare) | ölçüm yok | 144 / 465 m (8 kare) |
| NASA yörünge kaydıyla fark | 0,9-2,0 km | 1,3-2,7 km | 1,7-2,9 km |

Hiçbir testte yanlış bir konum güvenilir diye raporlanmadı. Cevabı bilinen 24 sentetik fotoğrafta konum hatası medyan **11 m**, en kötü 37 m.

**Kör testler nasıl yapıldı?** Kareler, algoritma dondurulduktan sonra (`3c74b4f` ve `5e78c68`) kullanılmamış adaylar arasından sabit tohumla rastgele çekildi. Apollo 17'de yalnızca göreve ait kamera kalibrasyonu ve irtifa aralığı değişti. Bu testten önce, sonuçlara bakılmadan, arama ızgarasındaki bir yön hatası da düzeltildi. Apollo 15 kareleri düzeltmeden sonra yeniden çözüldü: aynı 15 ve 9 kare bulundu, dik geliştirme karelerinde konum en fazla 27 m değişti. Bulunamayan tek kare (AS15-M-2570) 40° eğik, soluk ve düşük kontrastlı; program 60 olan eşleşme eşiğine ulaşamadığı (42) için sonucu reddetti. Reddedilen konum aslında doğru yerdeydi (1971 kaydına 1,2 km), ama eşik sonuca bakılarak değiştirilmedi.

**Güneş yönü neden önemli?** Arazi çekim anındaki Güneş yerine alışılmış sabit harita ışığıyla aydınlatılınca 12 dik kareden yalnızca 4'ü bulunuyor; doğru Güneş ile 12'si de.

Kare kare tablo: [results/README.md](results/README.md)

### NASA yörünge kaydı neden "doğru cevap" değil?

O dönemki Apollo 15 tablosu kendi belirsizliğini yaklaşık 2 km olarak veriyor. Farklar da bu düzeyde ve çoğunlukla aynı yönde: Apollo 15'te ortalama 1,1-1,3 km, Apollo 17'de 2,2 km batı. Bu, eski ve yeni Ay koordinat sistemleri arasında sistematik bir kayma olduğunu düşündürüyor. Doğruluk bu yüzden ayrıca lazer altimetre, yarı-yarıya tutarlılık ve sentetik fotoğraflarla ölçüldü.

### NASA tablolarında bulunan hatalar

Tablolar mikrofilmden OCR ile aktarılmış ve yanlış rakamlar içeriyor. İkisi, fotoğraftan bulunan konum tabloya uymayınca ortaya çıktı:

- **AS15-M-0560:** Y koordinatı `1027.05` yerine `107.05`; konum 919 km kayıyor.
- **AS17-M-0354:** nadir enlemi `-11.856` yerine `-11.656`; konum 6 km kayıyor.

Her satır konumu iki ayrı biçimde veriyor. Bunlar Apollo 15'te 2072 satırın 81'inde, Apollo 17'de 1838 satırın 429'unda birbirini tutmuyor. `apollo_pose/ephemeris.py` bu satırlarda komşu karelerin yörüngesine uyan değeri seçiyor.

## Nasıl çalışıyor?

1. **Güneş yönü.** Çekim saatinden hesaplanır. Aynı krater farklı ışıkta bambaşka göründüğü için arazi, fotoğrafın çekildiği andaki Güneş ile aydınlatılır.
2. **Render.** Gölgeleme ve düşen gölgelere ek olarak dik yamaçlar daha parlak çizilir. Güneş yükselince gölgeler kaybolur ve geriye asıl bu parlaklık kalır.
3. **Arama.** Binlerce yön ve irtifa kombinasyonunun her biri, Ay'ın eğriliği hesaba katılarak haritaya izdüşürülür ve FFT ile bölgede ya da gündüz tarafındaki bütün Ay'da aranır.
4. **İnce ayar.** Bulunan konumdan perspektif görüntü üretilir, krater gibi belirgin noktalar fotoğrafla eşleştirilir ve poz PnP + RANSAC + en küçük karelerle çözülür. Bu, artan çözünürlükte dört kez tekrarlanır.

Odak uzaklığı, görüş açısı ve radyal bozulma her görevin kendi cihaz çekirdeğinden gelir (`apollo_pose/missions.py`).

## Kurulum ve kullanım

```
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -e ".[test]"
python scripts/download_data.py                # Apollo 15, yaklaşık 530 MB
python scripts/download_data.py --mission 17   # Apollo 17, yaklaşık 310 MB

# Tüm Ay'da arama için (NVIDIA GPU önerilir)
pip install torch --index-url https://download.pytorch.org/whl/cu126
python scripts/download_data.py --moon         # küresel harita, 495 MB
```

```
python -m apollo_pose data/raw/AS15-M-0410_MED.png --time 1971-07-31T02:11:11
python -m apollo_pose data/raw/AS17-M-0694_MED.png --time 1972-12-12T16:53:20 --mission 17
python -m apollo_pose data/raw/AS17-M-0694_MED.png --time 1972-12-12T16:53:20 --mission 17 --moon
```

Eğik karelerde yaklaşık eğimi verin (yönü gerekmez): `--tilt 25`

| Komut | Ne yapar |
|---|---|
| `python scripts/evaluate.py` | Geliştirme karelerini çözer, bağımsız ölçümlerle karşılaştırır |
| `python scripts/evaluate.py --blind --out results/blind.json` | Apollo 15 kör testi |
| `python scripts/evaluate.py --mission 17 --blind --out results/apollo17.json` | Apollo 17 kör testi |
| `python scripts/evaluate.py --sun fixed` | Aynısını sabit harita ışığıyla yapar |
| `python scripts/evaluate_moon.py --all` | Önceki kareleri bölge ipucu olmadan tüm Ay'da arar |
| `python scripts/evaluate_moon.py --blind --all --out results/moon_blind.json` | Tüm Ay kör testi (önce `download_data.py --moon-blind`, 285 MB) |
| `python scripts/synthetic.py` | Cevabı bilinen sentetik fotoğraflarda hatayı ölçer |
| `python scripts/report.py` | `results/README.md` dosyasını üretir |
| `python scripts/build_demo.py` | 3B görüntüleyicinin verisini üretir |
| `pytest` | Testler; indirilen veriye ihtiyaç duymaz |

**3B görüntüleyici:** [canlı sürüm](https://emirhansaral1903.github.io/apollo-pose/?lang=tr) ya da yerelde `docs/index.html` dosyasını tarayıcıda açın (Three.js internetten yüklenir).

## Sınırlar

- Denenen fotoğraflar yalnızca iki görevden. Apollo yörüngeleri ekvatora yakın olduğu için kareler 28° K ile 21° G arasında; daha yüksek enlemler aransa da oralarda çekilmiş kare denenmedi.
- Düz ve kabartısız denizlerde kare bulunamayabilir. Güneş 60°'nin üzerindeyken eşleşme sayısı eşiğe yaklaşıyor.
- Kutuplar desteklenmiyor, arazi modeli 60° enlemde bitiyor.
- Çekim saati, görevin irtifa aralığı ve eğik karelerde yaklaşık kamera eğimi girdi olarak veriliyor.
- Eğik karelerde belirsizlik daha yüksek. AS15-M-1415'te eşleşmelerin iki yarısı 470 m farklı konum veriyor; 0845'te menzil lazer ölçümünden 1,3 km farklı.
- Engebeli arazide lazerle fark yüzlerce metreye çıkıyor. Olası neden lazerin kamera ekseninden 1-1,5° farklı bir noktaya bakması; ancak bu, kareler tek tek dışarıda bırakılarak sınandığında doğrulanamadı.
- Hasselblad gibi elde çekilmiş fotoğraflar desteklenmiyor.

## Veri kaynakları

- Fotoğraflar: NASA/JSC/Arizona State University, [Apollo Image Archive](https://apollo.im-ldi.com/). Bu depodaki küçük kopyalar [kullanım koşulları](https://apollo.im-ldi.com/ABOUT_SCANS/index.html#AcceptableUse) uyarınca eğitim ve araştırma amaçlıdır; MIT lisansı yalnızca kodu kapsar.
- Arazi: [SLDEM2015](https://pgda.gsfc.nasa.gov/products/54), LOLA ve Kaguya ekipleri (Barker ve ark., 2016).
- Yörünge: [Apollo 15](https://doi.org/10.17189/1518445) ve Apollo 17 Photographic Ephemeris Support Data, NASA PDS.
