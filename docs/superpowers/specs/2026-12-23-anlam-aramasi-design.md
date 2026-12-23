# Anlam araması

## Sorun

Motor notları kelimelerle buluyor. "Araba bakımı" notu, "otomobil servise en son ne zaman girdi" sorusunda gelmiyor.
45 soruluk ölçümde (15 not, yaklaşık 870 başka not arasında) not kendiliğinden şu kadar geldi: nottaki kelimelerle
14/15, günlük dille 8/15, başka kelimelerle 0/15. Eşiği gevşetmek çözmüyor, ilgisiz iletilere de not ekliyor.

## Karar

İsteğe bağlı kurulan, bilgisayarda çalışan küçük bir gömme modeli. Kurulmayan bilgisayarda hiçbir şey değişmez.

**Model:** EmbeddingGemma 2, yalnız metin, 4 bit (`onnx-community/embeddinggemma-2-ONNX`, Apache-2.0), 174 MB + sözlük
32 MB. Aynı sorularda doğru notu ilk sıraya koyma (günlük dil / başka kelimeler, 15'er soru): EmbeddingGemma 2 15 / 10,
multilingual-e5-small 11 / 2, potion-multilingual (statik) 12 / 4. Ayrı bir "ilgili mi" yargıcı (gte-multilingual-reranker,
mMARCO MiniLM) denendi, Türkçede daha kötüydü, alınmadı.

## Puan

Ham benzerlik soruyu sohbet iletisinden ayırmıyor: bazı notlar her şeye yakın. Puan iki şeyi düşer:

    z = (benzerlik(soru, parça) - parçanın 50 genel iletiye ortalama yakınlığı) - bunun bütün parçalardaki ortalaması

Genel iletiler ("teşekkür ederim", "bu kodu düzelt") yardımcının içinde yazılı. Eşikler 10 nottan 1.000 nota kadar
aynı davrandı:

- `z >= 0,12`: parça tam olarak bağlama girer.
- `0,09 <= z < 0,12`: en çok üç kısa ipucu. Kararı sohbetteki model verir; elindeki en iyi yargıç o.
- Kelimeyle gelen bir parça `z < 0,08` ise bağlama girmez. Bugünkü yanlışların çoğu böyle eleniyor. Kod, sürüm
  ya da tutar gibi rakamlı bir sözcükle eşleşen parça bundan muaftır: model bunları birbirinden ayırmaz.

Elle aramada (`beyin.py context`, MCP `search` / `context`) iki sıralama birleştirilir (RRF; anlam daha ağır).
Soruda rakamlı bir ad geçiyorsa onu taşıyan notlar önde kalır.

## Ölçüm

Yaklaşık 1.000 notluk kasa (130 kişisel ve iş notu, gerisi bu deponun belgeleri), gerçek motor ve gerçek yardımcı.
İlk iki set ayarda kullanıldı. Üçüncüsü eşikler ve kod bittikten sonra yazıldı ve bir kez koşuldu:

| Üçüncü set, 30 not | Kelimelerle | Anlam aramasıyla |
| --- | --- | --- |
| Günlük dille soru, not kendiliğinden geldi | 27 | 30 |
| Başka kelimelerle soru, not kendiliğinden geldi | 0 | 19 |
| Başka kelimelerle, elle aramada ilk üçte | 2 | 22 |
| 30 ilgisiz iletiden not eklenen | 6 | 15 |
| İlgisiz iletiye eklenen ortalama yazı | 189 harf | 206 harf |

Soru başına yaklaşık 0,1 saniye ekliyor. Dizin, 4 çekirdekli bir makinede saniyede yaklaşık 4 parça.

## Parçalar

- `beyin_v3_anlam.py`: motorun yarısı. Yalnız standart kütüphane. Kurar, kaldırır, yardımcıya sorar, dizini ister.
- Yardımcı (`anlam.py`, kaynağı aynı dosyada): kendi sanal ortamında (onnxruntime, numpy, tokenizers) çalışan ayrı
  süreç. Modeli bir kez yükler, 15 dakika soru gelmezse kapanır. İletişim yerel boru / soket, rastgele anahtarla
  (`multiprocessing.connection`), JSON; ağ portu açılmaz.
- Kişinin klasörü `beyin-v3/anlam`: ortam ve model, bütün kasalar için bir tane. Dosyalar sürüme ve sha256'ya bağlı.
- Kasanın durum klasörü `anlam.sqlite3`: parçaların vektörleri (int8, 768 bayt). Metin yazılmaz.

## Kurallar

- Yalnız motorun kendiliğinden verebileceği notlar vektöre çevrilir: gizli, güvenilmeyen, hassas klasördeki notlar
  hiçbir zaman. Gizli yapılan notun vektörü bir sonraki dizinde silinir; ayrıca sonuçlar her seferinde motorun kendi
  uygunluk süzgecinden geçer.
- Metin bilgisayardan çıkmaz. Kurulumdan sonra ağ kullanılmaz.
- Soru yardımcıyı beklemez: hazır değilse (ilk ileti) o tur kelime araması çalışır, yardımcı arkada açılır. Oturum
  açılışı onu önceden uyandırır. Bir hata hiçbir zaman turu bozmaz.
- Dizin arkada, düşük öncelikle, yarım kalırsa kaldığı yerden.

## Sınırlar

- Yardımcı açıkken yaklaşık 0,5 GB bellek kullanır.
- 1.000 notluk kasanın ilk dizini 4 çekirdekte yaklaşık 6 dakika sürer.
- Başka kelimelerle sorulan her üç sorudan biri hâlâ kendiliğinden gelmiyor.
- Kurulum yaklaşık 250 MB indirir.
- Kasada cevabı olmayan ama konusu yakın bir soru yine ipucu getirebilir.
