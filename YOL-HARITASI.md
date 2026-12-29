# Yol haritası: Cortex

<!-- Tek plan dosyası. Biten iş denenince işaretlenir: - [x] … (YYYY-AA-GG). "Sonra" yüzdeye girmez.
     Birini bekleyen: (bekliyor: kim). Kapanan sorunun sonuna: → önlem: test ya da kural. -->

Hedef: Bütün yapay zeka asistanlarının paylaştığı, notları kişinin kendi bilgisayarında kalan, sesle de kullanılan ikinci beyin.
Durum: sürüyor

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
- [x] Yeni arama, 1.0.88: gereksiz not getirme %49'dan %17'ye, doğru not ilk sırada %48'den %61'e, aynı sınavla ölçülerek (2026-12-29)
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

## Sonra
- [ ] Uyarısız kurulum: Microsoft Store paketi (ilk deneme çalıştı, 2026-12-29; ayrıntısı desktop/README.md, İmza)
- [ ] tolgagunduz.com'da Cortex sayfası ve indirme düğmesi
- [ ] Toplantı başlayınca kendiliğinden önermek
- [ ] Sesle yazmada kasadaki özel adları tanımak
- [ ] "Pyn, not al" sözünü de kendi sesinle öğretmek

## Bulunan sorunlar
- [x] Dinleme, uygulama açılınca çalışmıyor; Windows mikrofonu "Python" gösteriyor (hata, 2026-12-23) → önlem: açılış yarışını kuran test
- [x] "Hey Pyn" ölçümünde aynı sesler iki kez sayıldı, oran yüksek çıktı (mantık, 2026-12-23) → önlem: daha geniş bir sınavla yeniden ölçüldü, sayılar belgede
- [x] Sesi dene testi Windows'ta kapanmakta olan yardımcının klasörünü siliyor (hata, 2026-12-26) → önlem: testler yardımcıyı silinecek klasörün içinde başlatmıyor
- [x] Not bulucuda Enter, yazılan not yerine duran farenin altındakini açıyor (hata, 2026-12-26) → önlem: ekran testinde duran ve oynatılan fare denetimi
- [x] Mac işi durdurulunca GitHub bütün testleri kırık gösteriyor (mantık, 2026-12-26) → önlem: Projeler işlerin kendi sonucuna bakıyor, testi var
- [x] `özel: true` gibi yazımlar notu gizlemiyor (hata, 2026-12-26) → önlem: her okuyucuyu aynı yazımlarla sınayan testler
- [x] Kurulum sürerken basılan ses seçimi sessizce kayboluyor (hata, 2026-12-26) → önlem: düğme iş bitene kadar basılamıyor, ekran testi seçimi deniyor
- [x] Uygulama kendi ağ isteklerini engelliyor, "GitHub'a ulaşılamadı" diyor (hata, 2026-12-26) → önlem: ekran testi gerçek uygulamadan gerçekten istek atıyor
- [x] Sesli sohbette kişinin sözü yerine uygulamanın eklediği not kasada aranıyor (hata, 2026-12-26) → önlem: uygulamanın notlarını kaynağından okuyup motorla sınayan test
- [x] Hız karşılaştırmasında iki kopya da aynı motoru çalıştırdı, fark yok göründü (mantık, 2026-12-26) → önlem: ölçümden önce her kopyanın kendi motorunu çalıştırdığına bakıldı
- [x] "Hey Pyn" konuşurken kendiliğinden açılıyor, sesini öğretende 5-10 dakikada bir (hata, 2026-12-26) → önlem: sınav artık saatlerce gerçek karşılıklı konuşma; öğretmenin sınırını deneyen test
- [x] Sağ alttaki simgeye çift tıklayınca uygulama açılmıyor: ilk tıkta açılan menü ikincisini yutuyor (hata, 2026-12-26) → önlem: simgenin tıklarını deneyen test
- [x] Tarayıcı açılınca sohbet daralıyor, gönder ve mikrofon düğmesi pencerenin dışında kalıyor (hata, 2026-12-26) → önlem: ekran testi en dar pencerede taşan düğme arıyor
- [x] Tarayıcı araçları OpenCode'a verilmemişti ve uygulama bunu söylemiyordu (mantık, 2026-12-26) → önlem: OpenCode'a verildi; testi eklentiyi gerçekten yükleyip adım attırıyor
- [x] Pyn "açtım" diyor ama tarayıcı görünmüyor: pencere, tarayıcı bir kez elle açılmadan dinlemiyordu (hata, 2026-12-26) → önlem: ekran testi tarayıcıyı Pyn'in açtığı anı deniyor
- [x] 1.0.82'de OpenCode, Cortex'e girilen anahtar yerine kendi sakladığı eskisini kullanıyor: tarayıcı eklentisinin ayarı anahtarınkinin üstüne yazılıyordu (hata, 2026-12-27) → önlem: OpenCode'un başladığı ayarda anahtar, eklenti ve tarayıcıyı birlikte arayan test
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

- [x] Avenox'un araması kendi sınavında çok iyi, bizim Türkçe sınavımızda eskisinden kötü: doğru not %71'den %41'e iniyordu (mantık, 2026-12-29) → önlem: eski arama arkasında duruyor; motor testi bizim sınavın sonucunu tutuyor
- [x] Yeni aramada uzun bir anahtar yapıştırılınca soru dakikalarca sürebilirdi (hata, 2026-12-29) → önlem: 300 bin harflik soruyu süreyle sınayan test

## Yapmayacaklarımız
- Jira gibi pano, sprint ve Gantt: tek kişi için doldurması yük olur.
- Ayrı bir hata günlüğü: kimsenin okumadığı uzun bir liste olur. Sorun burada tek satır, önlemi testte.
