# Güvenlik

Cortex notlarını yerel tutar ve kendi başına hiçbir veri göndermez. Buna rağmen araç kasanızdaki
dosyalara dokunur, kanca kurar ve ağ isteği yapar; bu yüzden güvenlik açıklarını özel olarak
bildirebilmeniz gerekir.

## Bildirme

Deponun **Security** sekmesindeki **Report a vulnerability** düğmesiyle özel bir güvenlik danışması
açın. Ayrıntılar herkese açık olmaz.

Bu düğme görünmüyorsa, ayrıntıları (adımlar, ekran görüntüsü, sürüm) paylaşmadan bir issue açın ve
özel bir iletişim yolu isteyin. Açık bir issue'da çoğaltma adımları yazmayın.

## Neleri ekleyin

- Sürüm (`VERSION` ya da uygulamanın Hakkında ekranı), işletim sistemi ve Python sürümü.
- Açığın ne yaptığı ve neyi etkilediği (kasa dosyaları, sır maskesi, gizli notlar, ağ istekleri,
  güncelleme, kanca komutları).
- Çoğaltma adımları ve mümkünse en küçük örnek.

## Desteklenen sürümler

| Sürüm | Destek |
| --- | --- |
| 1.0.x | Evet |
| 1.0'dan eski (V2 / V3 öncül) | Hayır |

Düzeltme yalnız güncel sürüm satırına gelir.

## Kapsam dışı

- Kullanıcının kendi kasa içeriğinin modele gitmesi (asıl akışın parçası; [Gizlilik](docs/KULLANIM.md#gizlilik-ve-güvenlik)).
- İmzasız kurulum dosyasının SmartScreen uyarısı (bilinen durum, [README](README.md)).
- Üçüncü taraf yapay zeka araçlarının kendi davranışı.

Ödül programı yoktur.
