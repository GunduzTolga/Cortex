# Toplantı notu: tasarım

Tarih: 23 Aralık 2026 · Durum: yazıldı; Windows'ta gerçek bir görüşmeyle denenmeyi bekliyor

Amaç: Teams, Zoom, Meet ya da masada geçen bir toplantı bitince kasada kısa bir not olsun: ne konuşuldu, ne karar
verildi, kim ne yapacak. Ses bilgisayardan çıkmaz.

## Karar

- **İki ses, iki sütun.** Mikrofon "Ben", bilgisayarın çaldığı ses "Karşı taraf" olarak ayrı ayrı yazıya dökülür. Kimin
  söylediği böylece en azından ikiye ayrılır. Karşı taraftaki kişiler birbirinden ayrılmaz; not "karşı taraf" der, isim
  uydurmaz.
- **Ses diske hiç yazılmaz.** Konuşma parça parça bellekte tutulur, yazıya dökülünce atılır. Silinecek bir kayıt
  dosyası olmadığı için unutulan bir kayıt da olmaz.
- **Duymak yerel Whisper**, sesle yazmanın kurduğu. Yeni indirme yok.
- **Özet, eklenmiş modele sorulur.** Geliştiricinin isteği: "hangi model ekliyse o yazsın.. birden fazla model varsa o
  zaman seçilir". Tek araç hazırsa soru yok, adı yazılır. Yerel modelde hiçbir şey bilgisayardan çıkmaz; ötekilerde
  dökümün yazısı o şirkete gider ve pencere hangisi olduğunu yazar.
- **Kişinin kendi notları özeti yönlendirir.** Fikir Granola ve Anarlog'dan (fastrepl/anarlog, MIT); kod alınmadı.
- **Önce yalnız Windows.** Electron bilgisayarın sesini Windows'ta kendiliğinden veriyor (`audio: 'loopback'`); macOS 14.2
  ve sonrası ayrı bir izin anahtarı istiyor, Linux desteklenmiyor. Sesle yazma da şu an yalnız Windows'ta.

## Kişi ne görür

1. Pyn ekranının sağ üstünde **Toplantı**. Küçük bir pencere açılır: toplantının adı (boş bırakılabilir), bilgisayarın
   sesi de alınsın mı (açık gelir), özeti kimin yazacağı.
2. Aynı pencerede uyarı ve hazır cümle: "Toplantıyı not almak için yazıya döküyorum, sakıncası var mı?" **Kopyala**
   düğmesiyle toplantının sohbetine yapıştırılır. **Katılanlara haber verdim** işaretlenmeden **Başlat** açılmaz.
3. Toplantı sürerken üstte ince bir şerit: süre, iki sesin seviyesi, **Duraklat**, **Bitir**. Şerit her ekranda durur.
   Çıkarken toplantı sürüyorsa sorulur; not hazır olunca, pencere önde değilse bildirim gelir.
4. **Bitir** deyince kalan parçalar yazıya dökülür, not hazırlanır ve gösterilir. Kişi kaydetmeden kasaya bir şey
   yazılmaz. Bulunan işler onay kutularıyla gelir; yalnız işaretlenenler görev olur.

### Neden haber verme şartı

Türk Ceza Kanunu'nun 133. maddesi, kişinin katıldığı aleni olmayan bir söyleşiyi diğerlerinin rızası olmadan ses alma
cihazıyla kaydetmesini suç sayıyor. Ses dosyası tutmuyoruz ama dinleyip yazıya dökmek de aynı güveni ister; iş
yerinde KVKK ve şirket kuralları da devreye girer. Uygulama rızayı doğrulayamaz, yalnız hatırlatır ve sorar. Bu metin
hukuki görüş değildir; şirketinde kullanmadan önce oradaki kurala bakılmalı.

## Akış

```
mikrofon ──────────┐                                ┌─► "ben"          ┐
                   ├─► gizli kayıt penceresi ─► ses yardımcısı         ├─► taslak (userData) ─► özet ─► onay ─► kasa
bilgisayarın sesi ─┘        (iki kanal)             └─► "karşı taraf"  ┘
```

- **Kayıt penceresi** (`desktop/mic/preload.ts`, `micWindow.ts`): bugün tek kaynak kaydediyor. İkinci bir kaynak eklenir:
  `getDisplayMedia` ile bilgisayarın sesi. İzin yalnız bu pencerenin oturumunda, yalnız toplantı sürerken ve yalnız ses
  için verilir (`setDisplayMediaRequestHandler`); görüntü hiç istenmez.
- **Ses yardımcısı** (`beyin.py ses toplanti`, yardımcıda `--toplanti`): sesli sohbetin stdin/stdout düzeni, parçaya kanal
  adı eklenir: `{"ses": …, "kim": "ben" | "karsi"}`. Her kanal kendi duraklamalarına göre bölünür (en çok 30 saniye), tek
  modelle sırayla yazıya dökülür: `{"olay": "metin", "kim": …, "bas": sn, "son": sn, "metin": …}`. Sessizlik modele hiç
  gitmez.
- **Yetişemezse:** bekleyen parçalar bellekte 16 bit tutulur (dakikası 1,9 MB). Şerit "yazıya dökme 3 dk geride" der, iş
  toplantı bitince tamamlanır. Bekleyen ses 60 dakikayı aşarsa kişiye söylenir ve en eski parça atılmaz, kayıt durur.
- **Taslak:** her satır geldiği anda `userData/toplanti/<kimlik>.jsonl` dosyasına eklenir. Uygulama kapanırsa o ana kadarki
  yazı durur; yeniden açılınca "yarım kalan toplantı" diye sorulur. Not kaydedilince ya da atılınca silinir.
- **Uyandırma:** toplantı sürerken "Hey Pyn" dinlenmez, sesli sohbetteki gibi (`masaustu.json` `dinle: false`).

## Aynı söz iki kez duyulursa

Kulaklık yoksa hoparlörden çıkan ses mikrofona da girer ve karşı tarafın sözü "Ben" sütununda ikinci kez yazılır.
Chromium'un yankı gidermesi yalnız uygulamanın kendi çaldığını çıkarır, Teams'in sesini çıkarmaz.

İki parça zamanca örtüşüyorsa ve yazıları büyük ölçüde aynıysa "Ben" kopyası atılır. Kişinin karşı tarafla aynı anda
söylediği farklı söz kalır. Karşılaştırma cümle cümle yapılır, çünkü tek satırda onun sözünün sonu ile kişinin cevabı yan
yana gelebilir (`beyin_v3_toplanti.without_echo`). Pencere ilk seferde kulaklık önerir.

**Ölçüm (23 Aralık, 49 saniyelik yapay toplantı, iki yapay ses, gerçek Whisper large-v3-turbo).** Kulaklıkla: 8 sözün 8'i
doğru tarafta, tarih ve tutarlar doğru. Hoparlör sızarken: 13 satır yazıldı, ayıklamadan sonra gerçek 8 söz kaldı,
kaybolan yok. Gerçek insan sesi, aksan ve kötü mikrofonla henüz denenmedi.

**Hız.** Ekran kartı olmayan 4 çekirdekte aynı kayıt 45 saniyede, sızıntılı hâli 67 saniyede yazıldı. Yani işlemciyle
çalışan bilgisayarda not toplantının bitiminden sonra tamamlanabilir; kulaklık bu yükü de azaltır.

## Özet

- Model `askOnce` ile sorulur: araçsız, dosyasız, ağsız. Dökümde karşı tarafın sözleri var ve "şunu sil" gibi bir cümle
  modele verilmiş bir emir gibi durabilir; elinde araç olmadığı için sonucu yalnız yazı olur.
- Uzun toplantı parçalara bölünür: her parçadan maddeler çıkarılır, sonra birleştirilir. Küçük bağlamlı yerel model için
  parça 5.000, büyükler için 12.000 karakter (`dailyWork.ts` ile aynı).
- İstenen: 3-5 cümle özet, **Kararlar**, **Kim ne yapacak** (kişi, iş, varsa tarih), **Açık kalanlar**. Her karar ve iş
  dökümdeki dakikasıyla gelir. Dakikası dökümde bulunmayan madde nota alınmaz.
- Model cevap vermezse ya da kapalıysa döküm yine kaydedilebilir; özet sonra istenir.

## Kasada

- Not: `notes/toplantilar/2026-12-23 <ad>.md`, `kind: meeting`. İngilizce kullananda `notes/meetings/`.
- Döküm ayrı bir notta, `trust: untrusted` ile. Böylece laf arasında geçen bir söz Pyn'in hafızasına
  kanıt olarak girmez, ama kişi açıp okuyabilir. Kaydederken **Dökümü de sakla** kapatılabilir.
- Görevler motorun kendi görev yazma yolundan geçer.
- `private` seçilirse iki not da `visibility: private` olur: aramada, MCP'de ve telefonda görünmez.

## Araçsız sormak

- **OpenCode, Gemini, Qwen:** saklanan anahtarla aracın kendi OpenAI uyumlu adresine gidilir. Program başlamaz; yönlendirme
  hata sayılır, anahtar başka yere gitmez.
- **Codex:** `codex exec`, salt okunur korumalı alanda, kişinin ayarları ve kancaları okunmadan. Kabuk, tarayıcı, eklenti
  gibi özellikler Codex'in kendi listesindeki adlarla kapatılır. 23 Aralık'ta Codex 0.180 ile sahte bir sunucuya karşı
  ölçüldü: istekte kabuk yoktu; yamayla dosya yazması istendi, reddedildi, dosya oluşmadı.

**Gerçek modelle not (Qwen3 4B, Q4, ekran kartsız 4 çekirdek).** 82-91 saniye. Karar, Deniz'in işi ve açık konu doğru.
Karşı tarafın işi iki denemede de atlandı; bir denemede "Kerem ile konuşmadan karar vermeyelim" ters yazıldı. Kişi
"bütçe kaça çıktı?" yazınca tutar özete girdi. Büyük modellerle ölçülmedi.

## Yapılmayacaklar

- Toplantıya bot olarak katılmak, takvimden kendiliğinden başlamak, arka planda sürekli dinlemek.
- Ses tanıyarak kişi ayırmak: biyometrik veri sayılabilir, ilk sürümde yok.
- Ekran görüntüsü ya da video.

## Sıra

1. Motor: `--toplanti` kipi, iki kanal, yinelenen sözün atılması; sentetik iki kişilik toplantıyla ölçüm.
2. Uygulama: ikinci ses kaynağı, izin, şerit, taslak ve yarım kalan toplantı.
3. Özet, onay penceresi, kasaya yazma, görevler.
4. Belgeler, ekran testi, Windows'ta gerçek bir Teams görüşmesiyle deneme.

**Uçtan uca deneme (23 Aralık, Linux, sanal mikrofon ve hoparlör, ses mikrofona sızarken).** Gerçek uygulama ve gerçek
Whisper ile 6 sözün 6'sı doğru tarafta, dakikasıyla yazıldı; not, döküm ve işaretlenen tek görev kasaya düştü. Notu yazan
modelin cevabı bu denemede hazırdı; gerçek modelle notun kalitesi ölçülmedi.

Bilinmeyen: Windows'un kendi ses yolu burada denenemez. İkinci adım bitince Windows'ta bir deneme sürümüyle doğrulanmadan
yayına alınmayacak.
