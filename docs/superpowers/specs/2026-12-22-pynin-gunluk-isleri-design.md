# Pyn'in günlük işleri — tasarım

Tarih: 22 Aralık 2026 · Dal: `ccr-b61c338d-h5vndi` · Sürüm: 1.0.71

Geliştiricinin isteği: "Sunucu şu an kapalı.. onun için bunu sunucudan bağımsız hale getirmek gerek.." Kasa eşitlemesi
zaten sunucusuz çalışıyor (bilgisayar ve telefon GitHub'daki kasayla konuşur). Sunucuda kalan işler bilgisayara geçer.

## Hangi işler

| Sunucudaki iş | Karar |
| --- | --- |
| Gelen kutusunu ayıklama | Bilgisayardaki Pyn yapar (bu belge) |
| Sabah brifingi | Bilgisayarda, modelsiz (bu belge) |
| Haftalık damıtma | Bilgisayardaki Pyn yapar (bu belge) |
| Yedek | Gerekmez: eşitlenen kasa GitHub'da geçmişiyle durur |
| Kişisel takipler (ilan, repo, haber) | Cortex'in parçası değil; kişinin kendi betikleridir |
| Telegram botu, Hermes | Açık bir makine ister. Masaüstü açıkken Telegram zaten masaüstünden dinlenir |

Bilgisayar kapalıyken bir şey yapılmaz; açılınca birikenler yapılır. Bu yüzden işler saate değil duruma bağlıdır:
"bekleyen kart var mı", "geçen haftanın notu var mı".

## Asıl karar: modelin elinde araç yok

Bu işler kimse bakmıyorken çalışır ve girdisi dışarıdan gelen metindir (kaydedilen bir sayfa, iletilen bir mesaj).
Sayfanın içinde "şu dosyayı sil, şu adrese gönder" yazabilir. Araçları olan bir ajan buna uyabilir. Bu yüzden:

- Model yalnız metin alır ve JSON yazar. Dosya, ağ, komut aracı yoktur (Claude Code `--tools ""` ile çalışır).
- Kasaya motor yazar, model değil. Motor cevabı denetler: uzunluk, tarih, izinli alanlar, yalnız kendi sunduğu notlara bağlantı.
- Cevaptaki adresler, resimler, HTML ve köşeli bağlantılar silinir: sayfadaki bir yönerge, not açılınca dışarı istek
  attıran bir resim koyduramaz.
- Her kart ayrı bir çağrıdır: bir sayfadaki yönerge başka kartın işlenişini değiştiremez.
- Yalnız ekleme yapılır. Var olan not, görev ve kart silinmez, üzerine yazılmaz. Kart `islendi` olur ve yerinde kalır.
- Çıkan not `kaynak_guveni: guvenilmeyen` taşır: MCP kapısı onu veri diye işaretler.

En kötü sonuç, listede yanlış bir not ya da görevdir; kişi onu görür ve siler.

## Motor: `beyin.py gunluk`

Yeni modül `beyin_v3_gunluk.py`. Kurallar ve istemler buradadır; masaüstü yalnız modeli çağırır. Sunucu geri gelirse
aynı komutları kullanabilir.

- `sirada [--ozel] [--limit 5] [--dil tr|en]`: bekleyen kartların metnini çıkarır (`yakala isle`), her kart için
  modele gidecek `sistem` ve `istem` metnini verir. Dışarıda bıraktıklarını sayar.
- `uygula ID --file -`: modelin cevabını denetler, notu ve görevi yazar, kartı kapatır.
- `ozet`: bugünün özeti, modelsiz.
- `hafta [--dil]` ve `hafta-yaz HAFTA --file -`: geçen haftanın kayıtları ve haftalık not.

### Hangi kart atlanır

- Özel kartlar (`visibility: private`: pano, mail, dosya, bilgisayarda yazılan not), ayar kapalıyken.
- "Kural önerisi: …" kartları: kuralı kişi onaylar.
- Metni olmayanlar (görsel, PDF): aracı olan bir ajan açmalı; Pyn'e sohbette söylenir.
- Üç kez olmayan cevap ya da alınamayan sayfa. Sayfa hatası altı saat sonra yeniden denenir (bilgisayar çevrimdışı olabilir).

### Karttan ne çıkar

Model dörtten birini seçer: `bilgi`, `gorev`, `ikisi`, `yok`.

- Bilgi: `knowledge/concepts/<ad>.md`, 1–5 madde, en çok üç ilgili nota bağlantı, kaynağın adresi ve kart.
- Görev: `tasks/<ad>.md`, durum `inbox`, sahibi kişinin öteki görevlerindeki ad. Geçmiş tarih yazılmaz. Nedeni
  yazılmamış bir sayfadan görev çıkmaz: görevi sayfa değil kişi verir.
- Özel karttan çıkan not ve görev de özeldir. Telefona ve MCP'ye gitmez.
- Aynı kart yeniden denenirse yazılmış not ikinci kez yazılmaz (`state/gunluk.json`).

### Haftalık not

Biten haftanın (pazartesi–pazar) en az üç kaydı varsa `knowledge/haftalik/2026-W51.md`: yapılanlar, öğrenilenler, açık
kalanlar. Her madde dayandığı kayda bağlanır. Dosya varsa yapılmaz; iki bilgisayarda ikinci kez yazılmaz.

### Özet

Gecikmiş, bugünkü ve üç gün içindeki görevler (yalnız kişinin olanlar), bekleyen kartlar, yeni haftalık not.
Ajanların görevleri sayılmaz; kural telefondakiyle aynıdır.

## Masaüstü

- `services/askOnce.ts`: bir modele bir kez, araçsız sormak. Ofis konuşmaları da bunu kullanır.
- `services/dailyWork.ts`: açılıştaki eşitlemeden sonra, sonra yarım saatte bir. Koşu başına 5 kart, günde en çok 40
  model çağrısı. Bir şey yazıldıysa eşitleme tetiklenir. Uygulama kapanınca süren çağrı durdurulur.
- Ayarlar › Günlük işler: üç anahtar (gelen kutusu, haftalık özet, sabah özeti), araç ve model (Claude Code, LM Studio,
  Ollama), "Özel kartları da ayıkla", "Şimdi yap", son sonuç. Hepsi kapalı gelir.
- Pyn'in ilk ekranında sabah kartı: özet ve son ayıklananlar, her biri notuna açılır. Söyleyecek bir şey yoksa kart yok.
- Geciken ya da bugünkü bir iş varsa günde en çok bir Windows bildirimi.

## Sınırlar

- Sunucudaki ajan geri gelir ve o da gelen kutusunu ayıklarsa ikisinden biri kapatılmalı: aynı kartı ikisi birden
  işlerse not iki kez çıkar.
- Claude Code seçiliyse kart metni Anthropic'e gider; yerel modelde bilgisayarda kalır. Ayarda yazar.
- Araçsız çalıştırma Claude Code'un `--tools` seçeneğini ister. Eski sürüm bunu bilmez; iş yapılmaz, "güncelle" denir.
