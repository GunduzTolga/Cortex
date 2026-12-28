# Yol haritası: Cortex

<!-- Tek plan dosyası. Biten iş denenince işaretlenir: - [x] … (YYYY-AA-GG). "Sonra" yüzdeye girmez.
     Birini bekleyen: (bekliyor: kim). Kapanan sorunun sonuna: → önlem: test ya da kural. -->

Hedef: Bütün yapay zeka asistanlarının paylaştığı, notları kişinin kendi bilgisayarında kalan, sesle de kullanılan ikinci beyin.
Durum: sürüyor

## Şu an
Güncel kod ana dalda, birleşen her sürüm kendiliğinden yayınlanır ve kurulu uygulamalara gider. Windows'ta kullanılıyor; "bekliyor: Windows'ta deneme" yazan maddeler gerçek Windows'ta denenmedi. Telefon uygulamasının kendini güncellemesi imza sırlarını bekliyor.

## Nerede ne var
- `template/.claude/scripts/`: motor (Python, yalnız standart kütüphane). `desktop/`: Windows, Mac ve Linux uygulaması (Electron). `mobile/`: Android uygulaması.
- Test: `python3 scripts/run_v3_tests.py --each`, `desktop` ve `mobile` içinde `npm test`; üç işletim sisteminde GitHub koşar.
- Yayın: `VERSION`, `desktop/package.json` ve kilidi, `docs/v3/releases/<sürüm>.md` birlikte değişir; ana dala birleşince `release.yml` yayınlar.

## 1. Pyn her gün işe yarasın
- [x] Sohbetin yanında tarayıcı ve sesli sohbet, 1.0.70
- [x] Günlük işler: gelen kutusu, haftalık not, sabah özeti, 1.0.71
- [x] Anlamıyla arama, 1.0.72
- [x] Pyn'in değişikliklerini geri alma ve örnek kasa, 1.0.73
- [x] Toplantı notu, 1.0.74
- [ ] Gerçek bir Teams ya da Meet görüşmesinde deneme (bekliyor: Windows'ta deneme)

## 2. Ses güvenilir olsun
- [x] "Hey Pyn" sesinden tanınıyor, dinleme açılışta kendiliğinden çalışıyor, 1.0.76
- [x] Sesi dene ve kendi sesinle öğret, 1.0.77 (2026-12-26)
- [ ] Gerçek mikrofonla deneme: 10 kez "Hey Pyn", 3 uzun cümle (bekliyor: Windows'ta deneme)

## 3. Projeler
- [x] AvenoxBeyin 3.31–3.38 düzeltmeleri, 1.0.78 (2026-12-26)
- [x] Yol haritası dosyası: biçimi, okuyucusu, ajanlara kuralı (2026-12-26)
- [x] Projeler ekranı: ilerleme, son exe ve APK, bekleyenler, 1.0.79 (2026-12-26)
- [ ] "Son exe nerede?" sorusunu gerçek bir modelle Pyn'e sorma (bekliyor: Windows'ta deneme)
- [ ] Özel repolar için yalnız okuyan GitHub izni

## 4. Yayın
- [x] 1.0.68'den sonraki sürümleri yayımla: 1.0.81 kendiliğinden çıktı (2026-12-26)
- [ ] Windows kurulum dosyasının imzası (bekliyor: sertifika kararı)
- [ ] Telefon uygulamasının imza sırları (bekliyor: GitHub'a eklenmesi)

## 5. Kurulum ve ses, 1.0.80
- [x] Başta bir kez sorup seçilenlerin hepsini kendisi kurması (2026-12-26)
- [ ] Uygulama açılınca "Hey Pyn" ve sesli sohbetin hazır olması (bekliyor: Windows'ta deneme)
- [x] Sesli sohbetin daha çabuk cevap vermesi: araç çağrıyla açılıyor, kasada kişinin sözü aranıyor (2026-12-26)
- [ ] Kalan beklemenin kullanıcının bilgisayarında ölçülmesi (bekliyor: Windows'ta deneme)
- [x] Sarı küre: konuşurken içinde duman, düşünürken renk değişimi (2026-12-26)

## 6. Kolay güncelleme, 1.0.81
- [x] Uygulamanın içinde güncelleme tuşu (2026-12-26)
- [x] Birleşen sürümün kendiliğinden yayınlanması (2026-12-26)
- [ ] Kurulu uygulamanın yayınlanan sürüme kendisinin geçmesi (bekliyor: Windows'ta deneme)

## 7. Tarayıcı her araçla, 1.0.82
- [x] Pyn'in tarayıcıyı OpenCode ile de kullanması, sesle istenince de (2026-12-26)
- [x] Tarayıcı açıkken sohbetin sığması (2026-12-26)
- [ ] Kullanıcının kendi modeliyle deneme: "tarayıcıyı aç, … ara" (bekliyor: Windows'ta deneme)

## 8. Avenox 3.39–3.42.2'den alınanlar
- [x] Gizlilik yazımları, parola süzgeci ve gömülü resimler, 1.0.84 (2026-12-28)
- [ ] Yeni arama: gereksiz not getirme %49'dan %10'un altına, aynı sınavla ölçülerek
- [ ] Telefonda `şifre: …` satırlarının da maskelenmesi

## 9. Giriş sorunları, 1.0.85
- [x] Bilgisayarda kalmış anahtar, eski Codex ve terminalde yapılmış girişler (2026-12-28)
- [ ] Temiz bir Windows'ta baştan sona kurulum denemesi (bekliyor: Windows'ta deneme)

## 10. Telefon 0.6, 1.0.86
- [x] Projeler kendi sekmesinde, yol haritasıyla (2026-12-28)
- [x] Uygulamanın içinden güncelleme: denetle, indir, doğrula, kurdur (2026-12-28)
- [ ] Gerçek telefonda ilk güncelleme (bekliyor: imza sırları)

## 11. Yol haritası her Claude'da, 1.0.87
- [x] Kural projenin kendi dosyasında: terminal, masaüstü, bulut ve telefon aynı kuralı okur (2026-12-28)
- [x] Var olan projede yapılanları ve kalanları modelin çıkarması, kaydetmeden önce göstererek (2026-12-28)
- [x] Commit atılıp yol haritası unutulunca oturum sonunda bir kez hatırlatma (2026-12-28)
- [ ] Çıkarılan yol haritasını gerçek bir projede ve gerçek modelle deneme (bekliyor: Windows'ta deneme)

## 12. Sürümle birlikte güncellenen dosya, 1.0.88
- [x] Kural: sürüm çıkarken yol haritası aynı commit'te yenilenir, son 5 sürüm yazılır, dosya 8.000 karakterde kalır (2026-12-29)
- [x] Bilgisayar ve telefon "Şu an" ile "Sürümler"i okuyor, Pyn'e de veriyor (2026-12-29)
- [ ] Telefonda ve Windows'ta gerçek bir projeyle deneme (bekliyor: deneme)

## Sürümler
- 1.0.88 (2026-12-29): yol haritası her sürümde yenileniyor, projenin son hâli ve sürümleri ekranda
- 1.0.87 (2026-12-28): yol haritası kuralı projenin kendi dosyasında, eski projeninkini yapay zeka çıkarıyor
- 1.0.86 (2026-12-28): telefonda Projeler kendi sekmesinde, uygulama kendini güncelliyor
- 1.0.85 (2026-12-28): son yapılan giriş geçerli, eski araçlar tanınıyor; 1.0.86 ile çıktı
- 1.0.84 (2026-12-28): gizli notlar ve parolalar daha iyi saklanıyor

## Sonra
- [ ] Toplantı başlayınca kendiliğinden önermek
- [ ] Sesle yazmada kasadaki özel adları tanımak
- [ ] "Pyn, not al" sözünü de kendi sesinle öğretmek

## Bulunan sorunlar
- [x] `etiketler: [özel]`, `tags:` altındaki `#özel` satırı ve iç içe `visibility: private` notu gizlemiyor (hata, 2026-12-28) → önlem: motor ve telefon aynı yazım listesiyle sınanıyor
- [x] `## Şifre` başlığının altındaki parola ve `DbPassword:` süzgeçten geçiyor (hata, 2026-12-28) → önlem: gizlenmesi ve kalması gerekenler testte yan yana
- [x] Avenox'un yeni süzgeci olduğu gibi alınsaydı tablodaki parolalar açığa çıkacaktı (mantık, 2026-12-28) → önlem: taşınan kod önce bizim testlerimizden geçiyor
- [x] Bilgisayarda kalmış ANTHROPIC_API_KEY, Claude hesabının yerine kullanılıyor; giriş yapmak düzeltmiyor (hata, 2026-12-28) → önlem: son yapılan girişin kazandığını deneyen test
- [x] PATH'teki çok eski Codex, Cortex'in kurduğunun önüne geçip anlamsız hatayla kapanıyor (hata, 2026-12-28) → önlem: en eski çalışan sürüm denenip yazıldı, testi var
- [x] OpenCode'a terminalden giriş yapılmışsa pencere "giriş yok" diyor (hata, 2026-12-28) → önlem: pencere kullanılan girişi söylüyor, testi var
- [x] Projeler telefonda Kasa sekmesinin içindeydi, kullanan bulamadı (mantık, 2026-12-28) → önlem: her ana ekran kendi sekmesinde
- [x] 1.0.85 birleşti ama yayınlanmadı: Windows'ta testler 50 dakikalık süreyi aştı, bir test de dakika değişirken koştu (hata, 2026-12-28) → önlem: Windows ve Mac'te testler iki koldan koşuyor, notun saati testte sabit
- [x] Yol haritası anahtarı kapalı geliyor ve göz önünde değil, kullanan bilmiyordu (mantık, 2026-12-28) → önlem: Projeler ilk açılışta soruyor
- [x] Meşgul Windows makinesinde kanca testleri rastgele kırılıyor: eşitleme 1,5 saniyede bitmiyor, dosyası açık kalıyor (hata, 2026-12-28) → önlem: testlerin ortak ortamı kancaya eşitlemeyi bekletiyor; kancayı kullanan 79 dosya beklemesiz kopyada denendi
- [x] Çıkarılan yol haritası Mac'te TODO satırlarını görmüyor: arama kalıbı her sistemin git'inde yok (hata, 2026-12-28) → önlem: git'in kendi tam kelime seçeneği; test Mac'te de koşuyor
- [x] Uçtan uca deneme arada bir "garbage collected" diye kırılıyor: Electron'un cevabı kayboluyor, bir kez yeniden sormak yetmiyor (hata, 2026-12-28) → önlem: her istek 15 saniye boyunca yeniden soruluyor; her üç cevabın ikisi kaybedilerek denendi

## Yapmayacaklarımız
- Jira gibi pano, sprint ve Gantt: tek kişi için doldurması yük olur.
- Ayrı bir hata günlüğü: kimsenin okumadığı uzun bir liste olur. Sorun burada tek satır, önlemi testte.
