<!-- cortex:yol-haritasi -->
## Yol haritası

Her projenin tek plan dosyası vardır: kökündeki `YOL-HARITASI.md` (önceden `ROADMAP.md` varsa o).

- Plan yaparken ya da birden çok adımlı bir işe başlarken önce onu oku. Yoksa oluştur: `# Yol haritası: Ad`, `Hedef:` (bitince ne olacak, tek cümle), `Durum: sürüyor`, aşamalar `## 1. İlk sürüm` gibi başlık, işler `- [ ]` satırı. Tek adımlık küçük iş için dosya açma. Projede önceden yapılmış iş varsa yapılanları koddan ve commit geçmişinden çıkarıp işaretli yaz.
- Maddeyi ancak çalıştığını deneyip gördükten sonra işaretle: `- [x] … (YYYY-AA-GG)`. İşaret, işin kendisiyle aynı commit'e girer.
- Yeni iş çıkarsa ilgili aşamaya yaz. Şimdi yapılmayacaksa `## Sonra` altına. Yapılmamasına karar verilen `## Yapmayacaklarımız` altına, nedeniyle. İkinci bir plan ya da TODO dosyası açma.
- Birini bekleyen maddenin sonuna `(bekliyor: kim ya da ne)` yaz.
- Bulunan hata, mantıksızlık ya da yanlış karar `## Bulunan sorunlar` altına tek satır: `- [ ] Ne oldu (hata|mantık|karar, YYYY-AA-GG)`. Kapanırken sonuna `→ önlem: …` ekle: bir daha olmasını ne engelliyor. Aynı tür sorun ikinci kez çıkarsa önlem bir test ya da denetim olmalı, yazılı kural yetmez. Güvenlik açığını herkese açık repoya yazma.
- İstenen şey hedefle çelişiyorsa ya da mantıksızsa plana yazmadan önce bunu söyle ve daha iyisini öner.
<!-- /cortex:yol-haritasi -->
