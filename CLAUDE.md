<!-- cortex:yol-haritasi -->
## Yol haritası

Her projenin tek bilgi ve plan dosyası vardır: kökündeki `YOL-HARITASI.md` (önceden `ROADMAP.md` varsa o). Projeyi hiç görmemiş biri yalnız onu okuyunca nerede kalındığını anlar.

- Projeye başlarken bütün depoyu değil önce onu oku, koda oradan git. Yoksa oluştur: `# Yol haritası: Ad`, `Hedef:` (bitince ne olacak, tek cümle), `Durum: sürüyor`, aşamalar `## 1. İlk sürüm` gibi başlık, işler `- [ ]` satırı. Tek adımlık küçük iş için dosya açma. Projede önceden yapılmış iş varsa yapılanları koddan ve commit geçmişinden çıkarıp işaretli yaz.
- Üstte `## Şu an` (en çok 6 cümle: nerede çalışıyor, güncel kod hangi dalda, ne denenmedi; eskisinin üstüne yazılır) ve `## Nerede ne var` (hangi klasör ne işe yarar, test ve yayın komutu) durur. Altta `## Kararlar` (karar, nedeni, tarihi) ve `## Dersler` (yalnız bir sonraki oturumun kararını değiştirecek bilgi).
- **Sürüm çıkarken** dosya sürümün kendi commit'inde yenilenir; yenilenmeden sürüm çıkmış sayılmaz. `## Sürümler`in başına `- 1.4 (YYYY-AA-GG): kullanan için ne değişti, nereden alınır` yazılır, son 5 sürüm kalır; `Şu an` yenilenir, biten maddeler işaretlenir. Ana dal o sürümün gerisinde kalmaz: birleştirme onay istiyorsa sor, çünkü başka bir oturum ve Cortex yalnız ana dalı görür.
- Dosya harita olarak kalır, arşiv değil: 8.000 karakteri geçerse önce kapanmış sorunları, eskiyen karar ve dersleri sil, uzun maddeleri kısalt (geçmişi git tutar). Zamanlı ya da yalnız dosya için iş yapma; yenileme, işin commit'iyle olur. Dosya kodla çelişirse kod doğrudur, dosyayı düzelt. Parola, anahtar, kişi ve müşteri bilgisi yazma.
- **Kurulan uygulamada (exe, APK) güncelleme ilk sürümden itibaren uygulamanın içinde olur**, kullanan her sürümde indirip kurmaz: uygulama yeni sürümü GitHub'dan görür, indirir, doğrular, kurar (Electron'da electron-updater, Tauri'de kendi güncelleyicisi, Android'de sabit imza anahtarı ve uygulama içi kurulum). Kurulum dosyası GitHub sürümüne eklenir. Gizli repoda uygulamaya anahtar gömme; Cortex'in Projeler ekranındaki **Güncelle** oradan kurar. Var olan uygulamada yoksa sıradaki aşamaya yaz.
- Maddeyi ancak çalıştığını deneyip gördükten sonra işaretle: `- [x] … (YYYY-AA-GG)`. İşaret, işin kendisiyle aynı commit'e girer.
- Yeni iş çıkarsa ilgili aşamaya yaz. Şimdi yapılmayacaksa `## Sonra` altına. Yapılmamasına karar verilen `## Yapmayacaklarımız` altına, nedeniyle. İkinci bir plan, durum, devir ya da TODO dosyası açma.
- Birini bekleyen maddenin sonuna `(bekliyor: kim ya da ne)` yaz.
- Bulunan hata, mantıksızlık ya da yanlış karar `## Bulunan sorunlar` altına tek satır: `- [ ] Ne oldu (hata|mantık|karar, YYYY-AA-GG)`. Kapanırken sonuna `→ önlem: …` ekle: bir daha olmasını ne engelliyor. Aynı tür sorun ikinci kez çıkarsa önlem bir test ya da denetim olmalı, yazılı kural yetmez. Güvenlik açığını herkese açık repoya yazma.
- İstenen şey hedefle çelişiyorsa ya da mantıksızsa plana yazmadan önce bunu söyle ve daha iyisini öner.
<!-- /cortex:yol-haritasi -->
