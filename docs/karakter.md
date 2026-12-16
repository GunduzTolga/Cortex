# Karakter: Pyn'in yüzü (deneme)

Masaüstü uygulamasında **Karakter** sekmesi Pyn'e konuşan bir yüz verir. Bu bir ilk denemedir.

- **Hologram:** Hazır gelen, kodla çizilmiş "Jarvis" tarzı bir kafa. Dosya ya da lisans gerektirmez.
- **Kendi karakterin:** Bir `.glb` dosyası yüklersen onu gösterir. Model uygulamanın kendi deposunda (IndexedDB) saklanır, kasaya yazılmaz.
- **Konuşma:** Yazdığın metni ya da Pyn'in son cevabını Windows'un yüklü sesiyle okur. İstersen her cevabı kendiliğinden okur.
- **Dudak hareketi:** Türkçe yazıldığı gibi okunduğu için harfler ağız şekillerine (viseme) çevrilir. Seste kelime sınırları geldikçe ağız sesle yeniden eşlenir. Dile uygun ses yoksa ağız sessizce oynar.
- **Canlılık:** Göz kırpma, bakış kayması, hafif baş salınımı, konuşurken başı sallama.

Kod: `desktop/src/avatar/`. Testler: `desktop/tests/karakter.test.ts`.

## Model nasıl olmalı

- Tek bir **`.glb`** dosyası, dokular içinde gömülü olmalı.
- Yüzde **ARKit 52 blendshape** (`jawOpen`, `mouthFunnel`, `eyeBlinkLeft`...) ya da **Oculus viseme** (`viseme_aa`, `viseme_PP`...) morph hedefleri olmalı. Yoksa yalnızca çene kemiği varsa onu oynatır; o da yoksa model durur ama konuşmaz.
- **Draco, meshopt ya da KTX2 sıkıştırması olmamalı.** Uygulamanın güvenlik kuralları (CSP) bunların çözücüsünü çalıştırmaya izin vermiyor.
- En fazla 300 MB.

## Kendi yüzünden karakter yapmak

Bu adım senin, çünkü yüzün ve hesapların sende. Birkaç yol:

1. **MetaPerson (Avatar SDK):** Telefonla ya da web'de bir selfie'den gerçekçi kafa ve gövde çıkarır. İlk avatar ve dışa aktarım ücretsiz, Pro planı ayda 800 dolar. GLB dışa aktarırken blendshape'leri (viseme dahil) aç, sıkıştırma kullanma.
2. **Avaturn:** Selfie'den avatar. Pro planı ayda 800 dolar. ARKit blendshape'li GLB verir.
3. **Character Creator 4 + Headshot (Reallusion):** Fotoğraftan en gerçekçi sonucu verir ama ücretli bir masaüstü programıdır. ARKit ifadeleriyle GLB ya da FBX dışa aktarılır, gerekirse Blender'da GLB'ye çevrilir.
4. **MetaHuman:** Haziran 2025'ten beri Unreal dışında da kullanılabiliyor; yıllık gelir 1 milyon doların altındaysa ücretsiz. Fotoğraftan değil, tarama ya da hazır bir kafa modelinden çalışır. Dışa aktarım Blender üzerinden uğraştırır.

Videodaki yol (Daz 3D + FaceGen) da olur, ama Daz modellerini bir uygulamada kullanmak için her ürüne ayrı **Interactive License** gerekir.

Dosyayı aldıktan sonra: Karakter sekmesi › **Karakter yükle (.glb)**. Durum satırı kaç ağız şekli bulduğunu söyler.

## Notlar

- **Ready Player Me** 31 Ocak 2026'da kapandı. Ona bağlı örnekler (TalkingHead gibi) artık yeni avatar üretemiyor.
- Depoya gerçekçi bir örnek model konmadı: ücretsiz ve açık lisanslı, doğrudan kullanılabilen gerçekçi bir GLB bulunamadı. Hologram bu yüzden kodla çiziliyor.
- Fiyatlar ve lisanslar Aralık 2026'da sağlayıcıların kendi sayfalarından okundu; değişebilir.

## Sonraki adımlar

- Daha doğal bir Türkçe ses: yerel çalışan bir sinir ağı sesi (ör. Piper; ses modelinin lisansı ayrıca kontrol edilmeli).
- Sesten dudak eşleme: metin yerine sesin kendisinden ağız şekli çıkarmak.
- Mobil uygulamaya taşımak.
