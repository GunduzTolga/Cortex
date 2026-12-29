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
- [ ] Özel repolar için yalnız okuyan GitHub izni (şimdiki izin yazmayı da kapsıyor)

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
- [x] Yeni arama, 1.0.89: doğru not ilk sırada %48'den %61'e, gereksiz not %49'dan %17'ye, aynı sınavla (2026-12-29)
- [ ] Yeni aramayı kullanıcının kendi sorularıyla deneme (bekliyor: Windows'ta deneme)
- [x] Telefonda `şifre: …` satırlarının da maskelenmesi, 1.0.90 (2026-12-29)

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

## 13. Her projede uygulama içi güncelleme, 1.0.91
- [x] Projeler'de Güncelle: exe ve APK indirilir, özeti doğrulanır, kurulumu açılır; gizli repolar girişle okunur (2026-12-29)
- [x] Kural: exe ya da APK çıkan projede güncelleme ilk sürümden itibaren uygulamanın içinde (2026-12-29)
- [ ] Gerçek bir projeyle Windows'ta ve telefonda deneme (bekliyor: deneme)

## Sürümler
- 1.0.91 (2026-12-29): diğer projelerin exe ve APK'ları da Cortex'ten güncelleniyor
- 1.0.90 (2026-12-29): GitHub'a giden notlarda daha çok parola yakalanıyor, telefonda oturum kendiliğinden kapanmıyor
- 1.0.89 (2026-12-29): hafıza doğru notu daha sık buluyor, gereksiz not çok daha az geliyor
- 1.0.88 (2026-12-29): yol haritası her sürümde yenileniyor, projenin son hâli ve sürümleri ekranda
- 1.0.87 (2026-12-28): yol haritası kuralı projenin kendi dosyasında, eski projeninkini yapay zeka çıkarıyor

## Kararlar
- Eski arama yeninin arkasında duruyor (2026-12-29): Avenox'unki tek başına kendi sınavında iyi, bizim Türkçe sınavımızda doğru notu %71'den %41'e indiriyordu.
- Kod imzası, Microsoft Store ve tolgagunduz.com sayfası ertelendi, önce Cortex'in sorunları (2026-12-29). Store denemesi çalıştı: `desktop/README.md`, İmza.

## Sonra
- [ ] Uyarısız kurulum: Microsoft Store paketi
- [ ] tolgagunduz.com'da Cortex sayfası ve indirme düğmesi
- [ ] Toplantı başlayınca kendiliğinden önermek
- [ ] Sesle yazmada kasadaki özel adları tanımak
- [ ] "Pyn, not al" sözünü de kendi sesinle öğretmek

## Bulunan sorunlar
- [x] 1.0.85 birleşti ama yayınlanmadı: Windows'ta testler 50 dakikalık süreyi aştı, bir test de dakika değişirken koştu (hata, 2026-12-28) → önlem: Windows ve Mac'te testler iki koldan koşuyor, notun saati testte sabit
- [x] Yeni aramada uzun bir anahtar yapıştırılınca soru dakikalarca sürebilirdi (hata, 2026-12-29) → önlem: 300 bin harflik soruyu süreyle sınayan test
- [x] Eşitlemenin sır denetimi motorun süzgecinin gerisinde kalmıştı, kod örneklerinde ise boşuna duruyordu (hata, 2026-12-29) → önlem: motor, eşitleme ve telefon aynı örnek satırlarla sınanıyor
- [x] Telefonda iki ekran aynı anda GitHub girişini yenileyince oturum siliniyordu (hata, 2026-12-29) → önlem: üç eşzamanlı isteği deneyen test
- [x] README'deki sürüm 1.0.81'de kalmıştı (hata, 2026-12-29) → önlem: rozet yayından okunuyor, eksik sürüm satırında test kırılıyor
- [x] İki oturum aynı sürüm numarasını kullandı, 1.0.88 (mantık, 2026-12-29) → önlem: PR açmadan önce ana dal alınıyor, çakışma orada görülüyor
- [x] 1.0.91 birleşti ama ilk seferde yayınlanmadı: yavaş bir Windows makinesinde PowerShell 20 saniyede açılmadı, test vazgeçti (hata, 2026-12-29) → önlem: testlerin başlattığı programlar en az 120 saniye bekleniyor, kısasını yakalayan test

## Yapmayacaklarımız
- Jira gibi pano, sprint ve Gantt: tek kişi için doldurması yük olur.
- Ayrı bir hata günlüğü: kimsenin okumadığı uzun bir liste olur. Sorun burada tek satır, önlemi testte.
