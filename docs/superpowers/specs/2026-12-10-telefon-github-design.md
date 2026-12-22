# Cortex telefonda: GitHub'daki kasaya bağlanan Android uygulaması — tasarım

Tarih: 10 Aralık 2026 · Dal: `ccr-b61c338d-h5vndi` · Kaynak: geliştiricinin isteği ("Cortex APK olarak yapsak ya..
telefonumda kullanırım") ve 10 Aralık'taki iki sorunun cevabı.
Yol haritasındaki Faz 4'ün ([2026-11-03-dort-yuzey-design.md](2026-11-03-dort-yuzey-design.md)) ilk telefon adımıdır.
Sunucu kapısı yerine GitHub'ı kullanır.

## Kararlar (geliştiriciyle, 10 Aralık)

- **Telefon neye bağlanır:** GitHub'daki kasa deposuna. Geliştiricinin cevabı: "GitHub daha iyi olmaz mı? O hep açık
  zaten." Masaüstü ve sunucu kasayı zaten oraya eşitliyor (Faz 1). Telefon sunucu ya da bilgisayar açık olmadan çalışır.
- **İlk sürümde:**
  - Pyn'le sohbet;
  - hızlı not;
  - notlarda arama ve okuma;
  - görevler ve bildirimler.
- **Sohbetin modeli:** geliştiricinin OpenCode Go anahtarı. Anahtar telefonun şifreli deposunda durur.
- **Sunucudaki panelin bugünkü Android uygulaması:** ayrı kalır. Bu uygulama onun yerini almaz.

## Yol haritasından sapma ve nedeni

Yol haritası telefonu "sunucu kapısına bağlanan ince pencere" olarak tarif ediyordu. Bu tasarım kapının yerine
GitHub'ı koyuyor:

- **Notlar, görevler ve yakalama:** GitHub'ın REST API'si zaten tek adres ve tek anahtar. Faz 1'in "Cortex Kasa"
  GitHub App'i de yalnız seçilen depoya, yalnız içerik izniyle erişiyor. Bunlar için ayrı bir kapı gerekmiyor.
- **Sohbet:** bir modelin çalışması gerekiyor. Sohbet de kapı yerine doğrudan modelin API'sine gidiyor.

Kurallarla ilişkisi:

- **Kural 1 (bilgi kasada):** korunuyor. Telefonun önbelleği silinse bir şey kaybolmaz.
- **Kural 2 (iki yol):**
  - Telefon kasa eşitlemesinin parçası olmuyor, kendi git kopyası yok.
  - Yalnız GitHub'dan okuyor ve gelen kutusuna yeni dosya açıyor.
  - Var olan hiçbir dosyayı değiştirmiyor. Böylece masaüstü ve sunucuyla çakışma çıkmıyor. (0.5.0'dan beri tek istisna
    görevin durumu ve tarihi; aşağıda "Görevler sunucusuz".)
- **Kural 4 (pencereler ince):** telefon notların okunabilir bir önbelleğini tutar. Bu bir kasa kopyası değildir:
  - yalnız `.md` dosyalarını içerir;
  - `visibility: private` notları hiç içermez;
  - eşitlemeye katılmaz.
- **Kural 7 (tek araç sözleşmesi):** sohbetin araçları ADR-0006'nın adlarını ve kurallarını izler:
  - `search` ve `read_note` özel notu döndürmez;
  - `capture` yalnız gelen kutusuna, `untrusted: true` ile yazar;
  - gelen kutusundaki ve dışarıdan gelen içerik güvenilmez diye işaretlenir.

  Sunucu kapısı gelince sohbet ona da bağlanabilir. Araç adları aynı kalır.

## Bileşenler

| Dosya | Sorumluluk |
|---|---|
| `mobile/` | Capacitor 9 + React 19 + Vite + Tailwind 4; masaüstünün renkleri (Pinea sarısı, kâğıt, mürekkep, koyu tema) |
| `mobile/src/lib/github.ts` | Cihaz kodu girişi (Faz 1'in `cortex-kasa` App'i, istemci sırrı yok), jeton yenileme, uygulamanın kurulu olduğu depolar, ağaç, blob, yeni dosya |
| `mobile/src/lib/vault.ts` | Ağaçtan `.md` dosyaları; değişen blob'lar indirilir, IndexedDB'de tutulur; `private` notun yalnız adresi ve özeti tutulur, metni tutulmaz |
| `mobile/src/lib/frontmatter.ts` | Ön bilginin `anahtar: değer` satırları (motorun `_front`'unun basit hali) |
| `mobile/src/lib/search.ts` | Türkçe katlamalı (ı/i, ş/s…) sözcük araması, başlığa ağırlık, gelen kutusu güvenilmez işaretli; sorudaki bağlantının şema/`www`/uzantı/port kısmı terim sayılmaz (motorun `_clean_query_urls`'i) |
| `mobile/src/lib/capture.ts` | Yakala kartı: motorun `capture`'ıyla aynı ön bilgi ve gövde (`tur: yakala`, `durum: bekliyor`, `arac: telefon`, `visibility: internal`, `untrusted: true`, `## Icerik`), aynı dosya adı (`YYYY-AA-GG-SSDD-<slug>.md`, `📥 000-Inbox/Yakala/`), aynı ad çakışırsa `-2`… |
| `mobile/src/lib/secrets.ts` | Motorun sır maskesinin biçimli desenleri (gh*_, github_pat_, sk-, AKIA, özel anahtar, bearer, glpat-, JWT…); kasaya yazılmadan önce `[REDACTED]` |
| `mobile/src/lib/tasks.ts` | Görev klasörleri (`tasks/`, `500-Tasks`, `Görevler`, `✅ 500-Tasks`, adında task/görev geçen üst klasör: triage'ın kuralı); bitmiş durumlar (`done`, `cancelled`, `kapandi`, `completed`, `tamamlandi`, `iptal`, `closed`) dışarıda |
| `mobile/src/lib/reminders.ts`, `notify.ts` | `due_at`'i gelecek olan açık görevler için yerel bildirim (o gün 09.00, en yakın 40'ı), her eşitlemede yeniden kurulur; tam saatli alarm izni istenmez |
| `mobile/src/lib/chat.ts` | OpenAI uyumlu `chat/completions` (OpenCode Go: `https://opencode.ai/inference/go/openai/v1`); araçlar `search_notes`, `read_note`, `list_tasks`, `capture_note`, `list_projects`, `project_status`; `capture_note` her seferinde kişiye onay kartıyla sorulur; modele giden metin önce sır maskesinden geçer, GitHub'dan gelen metin çitli gider |
| `mobile/src/lib/projects.ts`, `ui/Projects.tsx` | 0.3.0, 11 Aralık. Projeler sekmesi: App'in gördüğü depolar (kasanın deposu hariç), birinin son commitleri, açık PR ve konuları, iş akışı başına son CI koşusu, son sürüm; Pyn için README de. Yalnız GET; GitHub'ın 403 verdiği bölüm `missing`'e yazılır ve eksik izin adıyla söylenir. Okunan iki dakika tutulur |
| `mobile/src/lib/folders.ts`, `ui/icons.tsx` | Klasörlerin görünüşü Ananas temasının tablosundan (`tema/ananas/ananas.css`): sistem klasörünün Türkçe adı, `tema/ananas/ikonlar` ikonu ve tonu; diskteki ad değişmez. Klasörler tek tek açılır |
| `mobile/android/` | Capacitor'ın Android projesi: Pyn simgesi (temalı ikonlar için tek renk katmanı da), bildirim simgesi, yedekleme kapalı (notlar ve anahtarlar Google yedeğine gitmez) |
| `.github/workflows/mobile.yml` | Tip denetimi, testler, derleme ve APK (`cortex-telefon-apk` yapıtı); her dala itişte |

### OpenCode Go

- **Adres:** `https://opencode.ai/inference/go/openai/v1`. OpenAI uyumlu bir uç. Kaynak: OpenCode 1.19.6'nın kendi
  model listesi (npm `opencode-linux-x64`, 10 Aralık).
- **Modeller:** listedeki modellerin çoğu bu uçtan çalışıyor (DeepSeek, Kimi, GLM, MiMo…). Bazıları başka biçim
  istiyor (Anthropic ya da Google uçları). Uygulama bu yüzden yalnız OpenAI uyumlu uçtan çalışanları önerir; adı elle
  de yazılabilir.
- **Ağ:** bu oturumun ağı opencode.ai'ye izin vermediği için uç burada denenemedi. İlk gerçek deneme telefonda olacak.

## Gizlilik ve güvenlik

- **GitHub izni:** jeton Faz 1'deki App'in kullanıcı jetonudur ve yalnız App'in kurulu olduğu depolara erişir.
  İstemci sırrı yoktur; cihaz akışının jetonu sırsız yenilenir.
- **Jetonların yeri:** GitHub jetonları ve OpenCode anahtarı Android Keystore'lu güvenli depoda durur. Uygulama
  ayarlarında ya da IndexedDB'de durmaz.
- **Ağ:** istekler Capacitor'ın yerel HTTP'siyle gider. GitHub'ın OAuth uçları tarayıcıdan (CORS) çağrılamıyor.
- **Modele gidenler:** yalnız kişinin yazdığı ve araçların döndürdüğü metin. Özel not hiç gitmez. Gelen kutusundaki
  içerik güvenilmez diye çitlenir.
- **Projeler (0.3.0):** App'e Actions, Issues ve Pull requests için yalnız okuma izni eklenir; hangi depoları
  göreceğini kişi kurulumda seçer. Telefon projelere hiç yazmaz ve kod dosyası okumaz; modele projenin durumu ve
  README'si gider. Bir proje deposunda sır içeren yapılandırma dosyası olabileceği için dosya okuma aracı bilerek
  yok. App'in Contents izni kasa için yazmalı olduğundan jeton erişilen depolara yazabilir; bu yüzden "All
  repositories" yerine takip edilen depoları seçmek önerilir.

## Görevler sunucusuz (0.5.0, 22 Aralık)

Geliştiricinin sunucusu kapanınca görevleri kapatan, gelen kutusunu ayıklayan kimse kalmadı; istek: "bunu sunucudan
bağımsız hale getirmek gerek". Eşitleme zaten sunucusuzdu (her cihaz GitHub'la kendisi konuşur); eksik olan, telefonda
görevin durumunu değiştirebilmekti.

- **Ne yazar:** yalnız görevin başlığında `status` (bitti, iptal) ya da `due_at`; motorun `task-update`'i gibi
  `revision` bir artar, `updated_at` bugün olur. Metin bayt bayt aynı kalır. JSON ve elle yazılmış başlık desteklenir
  (`taskEdit.ts`); okunamayan ya da bir alanı iki kez yazan başlık reddedilir, `strict` görev telefonda bitmez.
- **Çakışma:** GitHub'ın Contents API'sine okunan sürümün `sha`'sı gider. Dosya bu arada değiştiyse 409 gelir: üstüne
  yazılmaz, telefon yenilenir ve kişi bir daha dener.
- **Geri alma:** değişen alanın eski değeri yeni bir commit olarak yazılır.
- **Pyn:** `update_task` aracı aynı yolu kullanır; her değişiklik kişiye sorulur.
- **Sınama:** gerçek bir kasanın kopyasında 18 açık görev telefonun koduyla ertelendi ve bitirildi; motor hepsini
  uyarısız ve çakışmasız indeksledi, sonra kendisi de güncelleyebildi.
- **Sırada:** gelen kutusunu sunucu olmadan ayıklamak.

## Kapsam dışı (ilk sürüm)

- **Arka planda periyodik eşitleme:** eşitleme uygulama açılınca, üç dakikadan uzun arkada kalıp öne gelince, bir not yazılınca ve Ayarlar'daki Eşitle'ye basınca yapılır. Bildirimler
  son eşitlemenin bildiği tarihlerden kurulur.
- **Sesli not kaydı:** klavyenin mikrofonu (Gboard) yazı alanına dikte eder. Ses dosyasını kasaya koyup masaüstünün
  yerel Whisper'ına çevirtmek sonraki sürümde.
- **Sunucudaki Pyn:** sunucu kapısı gelince.
- **Not düzenleme:** not metnini değiştirmek bilgisayarda kalır.
- **Google Play yayını:** APK doğrudan kurulur.
- **İmzalı sürüm:** CI'ın APK'sı her koşunun kendi hata ayıklama anahtarıyla imzalı; yenisi eskisinin üstüne ancak
  kaldırıp kurunca gelir. Depoya dört `CORTEX_*` sırrı (anahtar deposu, parolası, takma adı, anahtar parolası)
  eklenince CI imzalı sürüm APK'sı da yapar; onlar birbirinin üstüne kurulur.
