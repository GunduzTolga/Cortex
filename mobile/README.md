# Cortex Telefon

Cortex'in Android uygulaması. Kasanın GitHub deposuna bağlanır; bilgisayar ya da sunucu açık olmadan çalışır.
Tasarım: [docs/superpowers/specs/2026-12-10-telefon-github-design.md](../docs/superpowers/specs/2026-12-10-telefon-github-design.md).

## Ne yapar

- **Pyn:** OpenCode Go anahtarınla sohbet. Pyn notlarında arayabilir, bir notu okuyabilir, açık görevlerine bakabilir.
  Masaüstündeki ajan gibi açılış hafızasıyla başlar: çekirdek not, kuralların (sabitlenenler önce, tek projeye ait
  olanlar hariç), son oturum kartları ve açık konular. Gelen kutusuna not bırakmak isterse önce sana sorar. Onu
  düzelttiğinde gelen kutusuna bir "Kural önerisi" notu önerir; masaüstündeki ajan onu `Kurallar.md`'ye işler.
- **Notlar:** kasanın klasörleri, Obsidian'daki Ananas temasının ikonları ve sade adlarıyla (Gelen Kutusu, Projeler,
  Bilgi…); klasörler tek tek açılır. Telefondaki notlarda Türkçe arama (ı/i, ş/s… aynı sayılır, ek almış sözcük de
  bulunur; motorun eşanlam gruplarıyla "ne kadar para istemiştik" fiyat geçen notu bulur). Not masaüstündeki gibi okunur: özellikler kutusu, etiketler, onay kutuları, callout'lar; `[[bağlantı]]`lar
  dokununca açılır.
- **Görevler:** görev klasörlerindeki açık görevler: gecikmiş, bugün, yakında, tarihsiz. Tarihi olan görev için o gün
  saat 09.00'da bildirim gelir.
- **Hızlı not (+):** gelen kutusuna (`📥 000-Inbox/Yakala/`) masaüstünün Yakala kartıyla aynı biçimde yeni bir not.
  Sesli not için klavyenin mikrofonu yazı alanına dikte eder.
- **Ana ekran (Pinea):** Ayarlar'dan açılırsa Cortex telefonun ana ekranı olabilir: saat, tek çubuk (bir sözcük
  yazıp Enter'a basınca o uygulama açılır, gerisi Pyn'e soru olarak gider), sık açtıkların ve bütün uygulamalar.
  Kurulunca kapalıdır; açınca da ana ekran seçimini Android'in kendi ayarlarında sen yaparsın. Ayarlar'dan
  kapatınca Cortex ana ekran listesinden çıkar. Yazdıkların yalnız Pyn'e gider; uygulama listesi telefonda kalır.

Görünüş masaüstününki: kâğıt ve mürekkep, Pinea sarısı, başlıklarda Fraunces, etiketlerde JetBrains Mono, Pyn'in
yüzü cevaplarının yanında. Telefon koyu temadaysa uygulama da koyu açılır. Uygulama ikonu Android'in temalı ikonlarında
tek renk görünür.

## Ne yapmaz

- **Özel notları almaz:** `visibility: private`, `gizli: evet` ya da `gizli`/`private` etiketli bir not telefona
  hiç gelmez: ne metni, ne başlığı. Pyn'e ve modele de gitmez. Tanınmayan ya da birbiriyle çelişen `visibility` değerleri de özel sayılır; kural motorunkiyle birebir aynı.
- **Anahtarı modele vermez:** Pyn'in araçlarından modele giden not metni, arama parçası ve görev alanlarındaki
  tanınan anahtar biçimleri (GitHub, OpenAI, AWS, özel anahtar…) önce `[REDACTED]` olur; motorun MCP'de yaptığı gibi.
- **Not değiştirmez, silmez:** telefon yalnız gelen kutusuna yeni dosya açar. Masaüstüyle ya da sunucuyla çakışma
  çıkmaz.
- **Yedeğe vermez:** Android yedeği kapalı. Telefondaki notlar ve anahtarlar Google'ın yedeğine gitmez.

## Kurulum

1. GitHub'da depo sayfasının **Actions › mobile** bölümünden son başarılı koşuyu aç. **cortex-telefon-apk**
   yapıtını indir, içindeki `.apk`'yı telefona at ve aç. Android "bilinmeyen kaynak" izni ister.
2. Uygulamada **GitHub ile bağlan**'a bas. Giriş kodun ekranda görünür. **Kodu kopyala ve GitHub'ı aç**'a bas:
   kod kopyalanır, GitHub açılır. GitHub'da ilk kutuya uzun basıp **Yapıştır**, sonra **Continue** ve **Authorize**.
   Cortex'e geri dön; giriş kendiliğinden tamamlanır. Masaüstündeki "GitHub ile bağlan"ın kullandığı uygulama
   aynısıdır. Tarayıcıdayken telefon uygulamanın internetini kesse ya da uygulamayı kapatsa da giriş kaybolmaz:
   uygulamaya dönünce kaldığı yerden sürer.
3. Kasanın deposunu seç: Cortex kasası olan depo yeşil kalkanla en üstte durur, boş depolar seçilemez.
   Depo listede yoksa **GitHub'da hangi depoları görsün**'e bas, açılan sayfada **Only select repositories**
   altında kasanın deposunu ekle, **Save**'e bas, sonra uygulamada **Yenile**. Yanlış depo seçildiyse
   **Ayarlar › Depoyu değiştir** listeye geri götürür.
4. İlk eşitleme notları indirir. Sonra Pyn için **Ayarlar › Pyn: OpenCode Go**'ya anahtarını gir. Model,
   **Pyn'in modeli**'ne dokununca açılan listeden seçilir; listede olmayan bir ad da yazılabilir.

### Güncelleme

CI'ın APK'sı her koşunun kendi hata ayıklama anahtarıyla imzalanır. Bu yüzden yeni APK eskisinin üstüne
kurulmaz: önce uygulamayı kaldır, sonra yenisini kur. Giriş ve ilk eşitleme yeniden yapılır; kasaya bir şey olmaz.

Depoya şu dört sır eklenirse CI imzalı bir sürüm APK'sı da yapar. Bunlar birbirinin üstüne kurulur:

| Sır | İçerik |
| --- | --- |
| `CORTEX_KEYSTORE_BASE64` | Anahtar deposu (`.jks`), base64 |
| `CORTEX_KEYSTORE_PASSWORD` | Anahtar deposunun parolası |
| `CORTEX_KEY_ALIAS` | Anahtarın takma adı |
| `CORTEX_KEY_PASSWORD` | Anahtarın parolası |

Anahtar deposu bir kez, kendi bilgisayarında yapılır:
`keytool -genkeypair -v -keystore cortex.jks -alias cortex -keyalg RSA -keysize 4096 -validity 10000`.
Depo herkese açık olduğu için anahtar hiçbir zaman depoya konmaz.

## Geliştirme

Node 24 (Capacitor'ın komut satırı aracı ister), APK için JDK 21 ve Android SDK.

| Komut | Ne yapar |
| --- | --- |
| `npm ci` | Bağımlılıklar |
| `npm run dev` | Tarayıcıda geliştirme. GitHub girişi tarayıcıda çalışmaz (GitHub'ın giriş uçları CORS vermez); telefonda Capacitor'ın yerel HTTP'si kullanılır |
| `npm run typecheck` | Tip denetimi |
| `npm test` | Birim testleri: ön bilgi ve özel not kuralı, Yakala kartı, arama, görevler, hatırlatmalar, sır maskesi, Markdown güvenliği, Pyn'in araçları (esbuild + `node:test`, masaüstündeki gibi) |
| `npm run build` | Web uygulaması (`dist/`) |
| `npm run android` | Derleyip Android projesine kopyalar (`npx cap sync android`); sonra `cd android && ./gradlew assembleDebug` |

CI: `.github/workflows/mobile.yml`. `mobile/` değişince her dalda çalışır; APK'yı iki hafta saklar.

### Klasörler

```
mobile/
├── src/lib/     GitHub, kasa önbelleği, ön bilgi, arama, klasörler, görevler, hatırlatmalar, Yakala kartı, sır maskesi, Pyn
├── src/ui/      Ekranlar: giriş, Pyn, notlar, not, görevler, hızlı not, ayarlar, model seçimi; temanın ikonları
├── tests/       Birim testleri
└── android/     Capacitor'ın Android projesi (simgeler Pyn logosundan)
```
