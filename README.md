<p align="center">
  <img src="tema/ananas/marka/pyn-muhur-200.png" width="120" alt="Pyn'in mührü: açılan başından ananas çıkan Pyn, krem dairede">
</p>

<h1 align="center">Cortex</h1>

<p align="center">
  <b>Yapay zeka asistanların için yerel, kalıcı bir ikinci beyin.</b><br>
  Notların kendi bilgisayarında, düz Markdown dosyalarında kalır.<br>
  Claude Code, Codex, OpenCode, Gemini CLI, Qwen Code, Kiro ve yerel modeller aynı hafızayı paylaşır.
</p>

<p align="center">
  <img alt="Sürüm 1.0.81" src="https://img.shields.io/badge/s%C3%BCr%C3%BCm-1.0.81-FEC104">
  <img alt="Windows uygulaması" src="https://img.shields.io/badge/uygulama-Windows-1B1712">
  <img alt="Motor: Windows, macOS, Linux" src="https://img.shields.io/badge/motor-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-1B1712">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-1B1712">
  <img alt="Lisans MIT" src="https://img.shields.io/badge/lisans-MIT-1B1712">
  <img alt="Telemetri yok" src="https://img.shields.io/badge/telemetri-yok-1B1712">
</p>

<p align="center">
  <a href="https://github.com/GunduzTolga/Cortex/releases/latest"><b>Windows için indir</b></a> ·
  <a href="#hızlı-başlangıç-windows">Hızlı başlangıç</a> ·
  <a href="docs/KULLANIM.md">Kullanım rehberi</a> ·
  <a href="#in-english">English</a>
</p>

<p align="center">
  <img src="docs/gorseller/pyn.png" width="880" alt="Cortex masaüstü uygulaması: Pyn'e lansman için bu hafta neler kaldığı soruluyor; cevap ilgili notlara bağlantı veriyor">
</p>

---

## Cortex nedir?

Yapay zeka asistanları oturum kapanınca unutur; bir araçta anlattığını öbürü bilmez. Cortex bu boşluğu kapatır. Notlarının durduğu bir klasöre (bir Obsidian kasasına ya da sıradan bir klasöre) kurulur ve kullandığın araçlara ortak bir hafıza bağlar.

- **Hatırlar.** Her oturum açılışında ve her mesajda konuyla ilgili notlar asistanın bağlamına eklenir; önceki oturumun devir kartı ve açık konular hep el altındadır.
- **Düzeltmeni unutmaz.** "Bunu böyle yapma" dediğinde asistan bunu kural olarak yazar; sonraki oturum o kuralı bilerek başlar.
- **Kaynak gösterir.** Biten işler kısa, kaynak bağlantılı makbuzlarla kaydedilir; neyin nereden geldiği izlenebilir.
- **Araçtan bağımsızdır.** Claude Code'da kaydettiğini Codex'te, OpenCode'da ya da LM Studio'daki yerel bir modelde bulursun.
- **Senin dosyalarındır.** Her şey düz Markdown'dır; Obsidian'la, Cortex'in kendi not ekranıyla ya da herhangi bir editörle açılır.
- **Yereldir.** Hafıza motoru hesap, API anahtarı ya da sürekli açık bir sunucu istemez; kendi başına hiçbir model çağırmaz, telemetri toplamaz.

Cortex'le birlikte bir düşünme ortağı gelir: ananas **Pyn**. Seni tanır, fikirlerine gerekçeli itiraz eder, işlerini takip eder ve öğrendiklerini düzenler. Kimliği ve hafızası kasandaki Markdown dosyalarındadır.

## Öne çıkanlar

| | |
| --- | --- |
| **Ortak hafıza** | Desteklenen her istemci aynı notları, kararları ve açık işleri görür; hafıza modele değil istemciye bağlıdır, yerel modeller de tam hafızayla çalışır. |
| **Masaüstü uygulaması** | Terminalsiz kurulum. Pyn'le kendi yapay zeka aracın üzerinden sohbet, Obsidian'sız not okuma ve yazma, not grafiği. |
| **Ofis** | Pyn'in ekibinin bir beynin içine çizilmiş piksel sanatı ofiste çalıştığı ekran; istersen ekip son notların hakkında konuşur. |
| **Not al ve sesle yazma** | Her uygulamanın üstünde `Ctrl+Alt+C` ile açılan pencere; Windows'ta "Pyn, not al" ya da "Hey Pyn" demek de açar. Ses yerel Whisper ile yazıya dökülür, bilgisayardan çıkmaz. |
| **Yakala** | Tarayıcıdaki sayfa, video, makale, ekran görüntüsü ya da dosya tek tuşla kasaya; asistan metni çıkarıp derslerini notlara bağlar. |
| **Telegram** | Telefondan kendi botuna gönderdiğin yazı, bağlantı, fotoğraf, dosya ya da sesli not gelen kutusuna düşer. |
| **Anlam araması** | İsteğe bağlı: "otomobil servise ne zaman girdi" sorusu "Araba bakımı" notunu bulur. Küçük bir model bilgisayarında çalışır, notların dışarı çıkmaz. |
| **Geri alma** | Pyn bir notu değiştirirse cevabın altında ne değiştiği görünür; tek düğmeyle eski hâline döner. |
| **Toplantı notu** | Teams, Zoom ya da Meet görüşmeni bilgisayarında yazıya döker; özet, kararlar ve yapılacaklar çıkar (Windows). |
| **Günlük işler** | Cortex gelen kutusunu nota ve göreve ayıklar, biten haftayı özetler, sabah geciken ve bugünkü işleri gösterir. Sunucu gerekmez; Ayarlar › Günlük işler'den açılır. |
| **Birden çok cihaz** | Kasa bağlı olduğu git deposuyla (örneğin GitHub) eşitlenir: bir bilgisayarda yazılan not telefona ve öbür cihazlara gider; sunucu gerekmez. Ayarlar › Eşitleme'de tek anahtar; sır taraması ve çakışmada üstüne yazmama. |
| **Gizlilik** | Notlar ve arama indeksi senin bilgisayarında. Özel işaretli notlar ve hassas adlı klasörler otomatik bağlama girmez. |

## Görüntüler

<table>
  <tr>
    <td width="50%"><img src="docs/gorseller/notlar.png" alt="Notlar: lansman planı notu, özellikler, görevler, uyarı kutusu ve geri bağlantılar"><br><sub><b>Notlar:</b> Obsidian'sız okuma ve yazma; wiki bağlantıları, görevler, uyarı kutuları, geri bağlantılar.</sub></td>
    <td width="50%"><img src="docs/gorseller/beyin.webp" alt="Ofis: bir beynin içine çizilmiş piksel sanatı ofis; akşam olurken ekip çalışıyor, tıklanan kişi cevap veriyor"><br><sub><b>Ofis:</b> Pyn'in ekibi beynin içindeki ofiste çalışır; ışık saate göre yavaşça değişir, tıkladığın kişi sana döner. Son notların hakkında konuşabilirler.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/gorseller/grafik.png" alt="Grafik: lansman notları ve aralarındaki bağlantılar"><br><sub><b>Grafik:</b> notların ve aralarındaki bağlantılar; yanındaki rehber bağlantı bekleyen ve yazılmayı bekleyen notları gösterir.</sub></td>
    <td width="50%"><img src="docs/gorseller/ayarlar-ses.png" alt="Ayarlar, Sesle yazma: sürekli dinleme açık, uyandırma sözü İkisi de, sesli komutlar"><br><sub><b>Sesle yazma:</b> "Pyn, not al" ya da "Hey Pyn"; sesli komutların sözleri Ayarlar'dan değişir.</sub></td>
  </tr>
</table>

<sub>Görüntüler uygulamanın kendisinden, örnek bir kasayla ve gizli bir pencerede alındı (`desktop/e2e/vitrin.mjs`). Sohbetteki cevabı ve Ofis'teki konuşmayı, LM Studio'nun yerine geçen bir test sunucusu yazdı.</sub>

## Hızlı başlangıç (Windows)

Terminal gerekmez; uygulama gerekeni kendisi kurar.

1. **İndir.** [Son sürüm sayfasından](https://github.com/GunduzTolga/Cortex/releases/latest) `Cortex-Setup-X.Y.Z.exe` dosyasını indir.
2. **Kur.** Yönetici izni istemez ve "kimin için" diye sormaz; yalnız senin kullanıcın için kurulur.
   > Kurulum dosyası henüz kodla imzalı değil. Windows **"Windows bilgisayarınızı korudu"** ekranını gösterirse **Ek bilgi** → **Yine de çalıştır**.
3. **İlk kurulum ekranını izle.** Pyn sırayla sorar ve kurar:
   - sana nasıl hitap edeceğini,
   - notlarının duracağı klasörü (kasa; mevcut bir Obsidian kasası da olur),
   - neleri kuracağını: Pyn'in hafızası, sesle yazma ve sesli sohbet, Pyn'in doğal sesi, "Hey Pyn", anlamına göre arama. Bir kez seçersin, hepsi arka planda sırayla kurulur,
   - yapay zeka aracını ve girişini (Claude Code kurulu değilse uygulamadan kurulur).

   > **Claude Code ücretli bir Claude planı ister** (Pro, Max vb.). Planın yoksa aynı ekrandan Codex, OpenCode, Gemini CLI ya da Qwen Code'u kurup onunla giriş yapabilirsin (ücretini ve varsa ücretsiz kullanım payını her aracın kendi sağlayıcısı belirler) ya da bilgisayarında çalışan yerel bir modeli seçebilirsin: LM Studio ya da Ollama'yı kendin kurarsın, Cortex onu bulur; ücretsizdir ve hiçbir şey bilgisayardan çıkmaz.

   İsteğe bağlı adımlar **Atla** ile geçilir ve sonra Ayarlar'dan yapılır.

   <img src="docs/gorseller/ilk-kurulum.png" width="640" alt="İlk kurulum ekranı: Memnun oldum, Tolga Bey. Notların nerede dursun?">
4. **Konuş.** Pyn sekmesinde aracını seç ve yaz. İlk mesaj için öneri: *"Beni tanımak için kısa sorular sor; cevapları notlarıma kaydet."*

macOS ve Linux'ta hafıza motoru terminalden kurulur: [Terminalden kurulum](docs/KULLANIM.md#terminalden-kurulum-macos-linux-geliştiriciler).

## Nasıl çalışır?

```mermaid
flowchart TB
  C["Yapay zeka istemcin<br/>Claude Code · Codex · OpenCode · …"]
  subgraph PC["Senin bilgisayarın"]
    direction TB
    M["Hafıza motoru<br/>beyin.py · yalnız Python standart kütüphanesi"]
    K[("Kasa<br/>düz Markdown notlar")]
    I[("Yerel arama indeksi")]
    A["Masaüstü uygulaması<br/>Windows"]
  end
  C -- "oturum ve mesaj olayları (hook)" --> M
  M -- "ilgili notlar, kurallar, açık işler" --> C
  M <--> K
  M <--> I
  A -- "kurar, günceller" --> M
  A <-- "notlar" --> K
```

Cortex iki parçadır:

1. **Hafıza motoru (kasada).** Kasaya kurulan küçük bir Python programı. Notlarını yerel bir arama indeksine alır; kullandığın istemciye kurulan hook'lar (oturum ve mesaj olaylarında çalışan küçük komutlar) sayesinde ilgili notları asistanın bağlamına ekler, iş bitince kaynak bağlantılı kayıt tutar. Windows, macOS ve Linux'ta çalışır.
2. **Masaüstü uygulaması (Windows).** Motoru ve gerekenleri terminalsiz kurar; sohbet, notlar, grafik, Ofis, sesle yazma ve Telegram'ı tek pencerede toplar. Uygulama olmadan da motor terminalden kurulup kullanılabilir.

<details>
<summary><b>Kasadaki klasörler</b></summary>

| Klasör | Ne durur |
| --- | --- |
| `📥 000-Inbox/` | Ham yakalamalar: `Dump/` hızlı notlar, `Yakala/` Not al, Yakala ve Telegram'dan gelenler |
| `🎯 100-Command-Center/` | Ana sayfa (`Dashboard.md`) |
| `🏰 300-Projects/` | Proje notları |
| `🧠 500-Knowledge/` | Senin yazdığın kalıcı bilgi |
| `🛠️ 600-Arsenal/` | Araçlar, kişiler, kaynaklar |
| `🔮 850-Companion/` | Pyn'in hafızası: kimliği (`Core.md`), son oturumlar, açık konular, kurallar, günlük |
| `📦 900-Archive/` | Biten ve park edilen işler |
| `📋 Templates/` | Not şablonları |
| `knowledge/`, `daily/` | Asistanın derlediği bilgi tabanı ve oturum kayıtları (makbuzlar) |

</details>

## Desteklenen istemciler

Hafızayı model değil istemci taşır; ücretsiz, uygun fiyatlı ya da yerel modellerin hepsi tam hafızalı bir istemcinin içinden kullanılabilir.

| İstemci | Hafıza | Kurulumun yazdığı |
| --- | --- | --- |
| **Claude Code** | Tam | `.claude/settings.local.json` |
| **Codex** | Tam | `.codex/hooks.json` (ilk açılışta `/hooks` ile onayla) |
| **OpenCode** | Tam | `.opencode/plugins/beyin-v3.js`; z.ai GLM, OpenRouter, LM Studio, Ollama ve diğerleri. [Ayrıntılar](docs/v3/OPENCODE.md) |
| **Gemini CLI** | Tam | `.gemini/settings.json` (API anahtarıyla) |
| **Qwen Code** | Tam | `.qwen/settings.json` |
| **Kiro** (IDE 1.x, CLI) | Tam | `.kiro/hooks/beyin-v3.json`, `.kiro/skills/`. [Ayrıntılar](docs/v3/KIRO.md) |
| **Oh My Pi (OMP)** | Tam | `.omp/hooks/pre/beyin-v3.ts`. [Ayrıntılar](docs/v3/OMP.md) |
| **Hermes Agent** | Tam | Kasaya yazılan eklenti. [Ayrıntılar](docs/v3/HERMES.md) |
| **Google Antigravity** | Oturum başında | `.agents/hooks.json` |
| **Cursor Agent** | Talimatla | `AGENTS.md`'yi okuyup hafıza dosyalarını kendisi yükler |

**Tam hafıza:** hook'lar hafızayı her oturum açılışında ve her mesajda bağlama ekler. Kurulum bu dosyalardaki diğer ayarlarına dokunmaz.

**MCP:** Hook'ların yanında asistan kasada kendisi de arayabilir: `claude mcp add cortex -- <python> <kasa>/beyin.py mcp` (Codex, OpenCode ve diğerleri aynı komutu kendi ayarlarına yazar). Masaüstü uygulamasında Ayarlar › Yapay zeka araçlarına bağla bu satırları kasanın kendi yoluyla hazır verir ve Claude Code'a tek düğmeyle ekler. Okur; sen onaylarsan gelen kutusuna ya da `notes/`, `knowledge/` altına yeni not da yazar, var olan notu değiştirmez. Gizli notlar hiç dönmez. Buluttaki Claude Code oturumları bu depodaki `.mcp.json` ile `cortex-bulut`'u alır: aynı dört araç, kasanın GitHub deposunun bir kopyası üzerinde; yeni not commit'lenip hemen depoya gönderilir. [Ayrıntılar](docs/v3/MCP.md)

## Gizlilik

Sen bir özelliği açmadıkça Cortex notlarını kendi başına hiçbir yere göndermez; telemetri toplamaz.

- **Kendiliğinden yapılan ağ istekleri yalnız güncelleme içindir;** not ya da hesap bilgisi taşımaz ve ikisi de kapatılır:
  - **Hafıza motoru** asistan oturumu açılırken GitHub'a "yeni sürüm var mı?" diye sorar (günde en çok bir kez); bir şey indirmez. `beyin.py preferences --update-notifications off` kapatır.
  - **Windows masaüstü uygulaması** açıldıktan yarım dakika sonra ve çalıştığı sürece 6 saatte bir GitHub'a sorar; yeni sürüm varsa kurulum dosyasını (yaklaşık 160 MB) sormadan arka planda indirir, hazır olunca haber verir. **Ayarlar › Hakkında › Güncellemeleri kendiliğinden indir** kapalıyken yalnız sen yanındaki **Güncellemeyi denetle**'ye basınca sorar ve indirir.

  Geri kalan her istek senin başlattığın ya da açtığın bir işten gelir (Yakala, sesle yazma kurulumu, terminalden güncelleme, Telegram, kasa eşitleme, günlük işler).
- **Asıl akış:** mesajınla eşleşen notlar asistanın bağlamına eklenir ve böylece kullandığın yapay zeka sağlayıcısına gider. Yerel bir model kullanırsan hiçbir şey bilgisayardan çıkmaz.
- **Neyin gitmeyeceğini sen seçersin:**
  - `visibility: private` işaretli notlar otomatik bağlama girmez.
  - Adında "Şifreler", "Özel", "Finans" gibi sözcükler geçen klasörler indekse hiç girmez.
  - İstersen sır süzgeci API anahtarı ve parola gibi sırları maskeler.
- **Ses** bilgisayardan çıkmaz ve diske yazılmaz. **API anahtarları** Windows'un şifreli deposunda durur, kasaya girmez.

Tam açıklama: [Gizlilik ve güvenlik](docs/KULLANIM.md#gizlilik-ve-güvenlik).

## Belgeler

| Belge | İçerik |
| --- | --- |
| [Kullanım rehberi](docs/KULLANIM.md) | Masaüstü uygulaması, Not al ve sesle yazma, Yakala, Telegram, komutlar, güncelleme, sorun giderme |
| [Yakala](docs/v3/YAKALA.md) · [Telegram](docs/v3/TELEGRAM.md) | Yakalama ve telefondan gelen kutusu, ayrıntılarıyla |
| [MCP](docs/v3/MCP.md) | Kasayı Claude Code, Codex, OpenCode gibi araçlara `beyin.py mcp` ile bağlamak; araçlar ve gizlilik |
| [Güncelleme ve geri alma](docs/v3/UPDATE.md) | Sürüm paketi, doğrulama, kurtarma |
| [Tercihler](docs/v3/PREFERENCES.md) · [Birden çok makine](docs/v3/MULTI-MACHINE.md) | Motorun ayarları; aynı kasayı birkaç bilgisayarda kullanmak |
| [Kaynak formatı](docs/v3/MARKDOWN.md) · [Runtime](docs/v3/RUNTIME.md) | Notların ve motorun iç yapısı |
| [Masaüstü uygulaması](desktop/README.md) | Uygulamayı derlemek ve geliştirmek |
| [Telefon uygulaması](mobile/README.md) | Android: GitHub'daki kasaya bağlanır; Pyn, arama, görevler, hızlı not |
| [Sürüm geçmişi](docs/v3/releases/README.md) | Her sürümün notu |

## Son sürümler

| Sürüm | Öne çıkan |
| --- | --- |
| [1.0.81](docs/v3/releases/1.0.81.md) | Uygulamanın içinde güncelleme tuşu; sağ alttaki simgeye tıklayınca Cortex açılıyor. |
| [1.0.80](docs/v3/releases/1.0.80.md) | Kurulum tek ekranda: bir kez seçiyorsun, hepsi arka planda kuruluyor. Sesli sohbet daha çabuk cevap veriyor, "Hey Pyn" yanında konuşulurken kendiliğinden açılmıyor. |
| [1.0.79](docs/v3/releases/1.0.79.md) | Projeler sekmesi: ne kadarı bitti, son exe ve APK nerede, seni ne bekliyor. Her projede aynı biçimde yol haritası; Claude onu işin içinde güncel tutuyor. |
| [1.0.78](docs/v3/releases/1.0.78.md) | Hafıza motorunda düzeltmeler: `özel: true` yazılan not da gizli, kalın ya da tabloda yazılan şifre de maskeleniyor, "kiranın", "18500" gibi sorular notunu buluyor, büyük kasada cevap daha çabuk başlıyor. |
| [1.0.77](docs/v3/releases/1.0.77.md) | Ayarlar'da "Sesi dene": mikrofonun duyuluyor mu, "Hey Pyn" tutuyor mu, söylediğin nasıl yazılıyor, hepsi görünüyor; "Hey Pyn"i kendi sesinle öğretebiliyorsun. |
| [1.0.76](docs/v3/releases/1.0.76.md) | "Hey Pyn" artık yazılışından değil sesinden tanınıyor ve pencere hemen açılıyor; sesle yazmada fan açıkken ya da mikrofon uzaktayken cümlenin sonu kesilmiyor. |
| [1.0.75](docs/v3/releases/1.0.75.md) | Hafıza motorunda düzeltmeler: gizli notlar listelerde görünmüyor, daha çok anahtar gizleniyor, bozuk YouTube altyazısında ses yazıya dökülüyor, aynı anda yazılan notun üzerine yazılmıyor. |
| [1.0.74](docs/v3/releases/1.0.74.md) | Toplantı notu: Cortex toplantıyı bilgisayarında yazıya döküyor, özetini, kararları ve kimin ne yapacağını çıkarıyor. Ses hiçbir dosyaya yazılmıyor; kaydetmeden kasaya bir şey girmiyor (Windows). |
| [1.0.73](docs/v3/releases/1.0.73.md) | Pyn'in notlarda değiştirdikleri cevabın altında satır satır görünüyor ve tek düğmeyle geri alınıyor. Ayarlar bölüm bölüm açılıyor, Hakkında'da Sorun bildir var. Örnek kasa: Cortex'i kendi notlarını göstermeden tanıtmak için. |
| [1.0.72](docs/v3/releases/1.0.72.md) | Anlam araması: Pyn notlarını kelimeleri tutmasa da anlattıklarıyla buluyor; isteğe bağlı, model bilgisayarda çalışıyor. Uygulama kendi yazı tipleriyle açılıyor, ₺ doğru görünüyor. |
| [1.0.71](docs/v3/releases/1.0.71.md) | Günlük işler sunucusuz: Cortex gelen kutusunu ayıklıyor, biten haftayı tek notta topluyor, geciken ve bugünkü işleri Pyn'in ilk ekranında gösteriyor. Hepsi kapalı geliyor; okuyan modeli sen seçiyorsun (LM Studio, Ollama ya da Claude Code) ve o modelin elinde araç yok. |
| [1.0.70](docs/v3/releases/1.0.70.md) | Sohbetin yanında tarayıcı: Pyn senin önünde açıyor, okuyor, tıklıyor, yazıyor; göndermeden önce soruyor. Pyn ile sesli sohbet ve yerel, doğal bir Türkçe ses (Windows). Ayarlar'daki Sunucu bölümü artık Eşitleme; telefonda görevler bitiriliyor ve erteleniyor. Öncülün 3.26 arama iyileştirmeleri; bir notu yanlış ya da eski diye işaretleyen `feedback` komutu; kurala yazılmamış düzeltmeler açılışta hatırlatılıyor. Piksel ofis ekranının adı Ofis. |
| [1.0.69](docs/v3/releases/1.0.69.md) | Öncülün 3.17–3.24 düzeltmeleri: gizli notlar her yazımla (`gizli: evet`, `private: true`, `#gizli`) gizli kalıyor; 50'yi aşkın yeni anahtar biçimi ve Türkçe parola adları maskeleniyor; okunamayan klasör, bozuk kanca kaydı ve Web Clipper veri kaybettirmiyor; BOM'lu dosyalar kurulumu durdurmuyor; sabitlenebilen kurallar, sıkıştırmadan sonra kendi devir kartı ve `context --compact-json`. Toplama sunucusu yalnız kendi bilgisayarının adıyla gelen isteklere yanıt veriyor (DNS rebinding reddediliyor); iş akışlarındaki eylemler işleme sabitlendi. |
| [1.0.68](docs/v3/releases/1.0.68.md) | Kesik yapıştırılmış bir özel anahtarın gövdesi, GitLab jetonu (`glpat-`) ve `Authorization: token` artık notlarda maskeleniyor; en yeni kurallarını sona yazan, açılışta bunların korunmasını isteğe bağlı bir işaretle seçebiliyor ve `doctor` hangi kuralların atlandığını numarasıyla söylüyor. |
| [1.0.67](docs/v3/releases/1.0.67.md) | Açılış, "Hey Pyn"den pencereye ve konuşmadan yazıya geçen süreler bilgisayardaki bir dosyaya yazılıyor (söylenen hiçbir şey yazılmadan); kasa eşitlemesi PHP kodundaki `Password::sendResetLink(...)` gibi statik çağrıları parola sanıp durmuyor; oturum bağlamındaki saat testlerde sabitlenebiliyor. |
| [1.0.66](docs/v3/releases/1.0.66.md) | Durum raporu kod örneğindeki `status: done` yüzünden açık görevi kapalı saymıyor, okuyamadığı klasörü "boş" göstermiyor; aynı adlı iki projenin görevleri karışmıyor; Windows'ta arka plan işleri konsol penceresi açmıyor; oturum kartının saati bilgisayarın saatinden geliyor. |
| [1.0.65](docs/v3/releases/1.0.65.md) | Sarı artık ürün ailesinin sarısı, Pyn logosundaki #FEC104: düğmeler, Not al mikrofonu, kurulum sihirbazı ve Pyn'in yüzü bu sarıda. Açık temada sarı yazılar ve ince işaretler aynı tonun koyu altınıyla okunuyor (kâğıtta 5,3:1). Pyn her yerde açılan kafalı maskot (Obsidian'da boş sekme, ofisteki patron). Cortex Browser'ın adı Cone Browser oldu. |
| [1.0.64](docs/v3/releases/1.0.64.md) | Gizli değer maskesi `OPENAI_API_KEY=…`, `os.environ["…"] =` ve `setx` gibi biçimleri de kapsıyor, tokenizer kodunu artık sır saymıyor; taşınmış kasa `--rebind-state` ile yeniden bağlanıyor; Windows'ta açılamayacak not adları ve bozuk karakterli girişler yazılmadan reddediliyor. Ön sürüm 1.0.63'ün Cortex Browser bağlantısı bu sürümle geliyor. |
| [1.0.62](docs/v3/releases/1.0.62.md) | İlk kez kuran için baştan sona gözden geçirildi: takılan girişte yeniden dene ve vazgeç var, araç açılmayınca ve internet yokken neden ve çare söyleniyor, "Hey Pyn" zayıf bilgisayarda daha çabuk ve duyduğunu belli ederek açılıyor, takılan indirmeler fark ediliyor, şirket ağının proxy'si kullanılıyor, güncelleme Ayarlar'dan kapatılabiliyor |
| [1.0.61](docs/v3/releases/1.0.61.md) | İnen güncelleme artık gerçekten kuruluyor: Cortex Windows'la açıldığında, pencere açılmadan önce, sessizce. Önceden yalnız "Yeniden başlat"a ya da "Çıkış"a basılınca kuruluyordu. Electron 43.8.7 (güvenlik yaması). |
| [1.0.60](docs/v3/releases/1.0.60.md) | Yakala bozuk karakterli sayfada takılmıyor, doktor bayat kuralları ayırt ediyor, Jev başlıksız kayıtta hata vermiyor |
| [1.0.59](docs/v3/releases/1.0.59.md) | Kasayı yapay zeka araçlarına masaüstünden bağlamak (Ayarlar hazır satırı veriyor, Claude Code'a tek düğmeyle ekliyor) ve sunucuya kodla bağlanmak: Ayarlar › Sunucu'ya tek kullanımlık kodu yapıştırınca Cortex kendi küçük bağlantı aracıyla tailnet'e katılıyor, Tailscale kurmak ya da adres yazmak gerekmiyor. 1.0.57 ve 1.0.58 bu sürümle geliyor. |
| [1.0.58](docs/v3/releases/1.0.58.md) | Asistan kasaya not yazabiliyor: MCP'de `capture` bir sayfayı ya da mesajı gelen kutusuna "güvenilmeyen" işaretiyle yakalıyor, `note_create` `notes/` ya da `knowledge/` altına yeni not açıyor; ikisi de var olan notu değiştirmiyor, adresi indirmiyor, sırları maskeliyor. |
| [1.0.57](docs/v3/releases/1.0.57.md) | Kasa yapay zeka araçlarına MCP ile bağlanıyor: `beyin.py mcp` ile Claude Code, Codex, OpenCode kasada kendisi arayabiliyor (`search`, `context`); yalnız okuyor, gizli notlar hiç dönmüyor, dışarıdan gelen içerik işaretli, sırlar maskeli. |
| [1.0.56](docs/v3/releases/1.0.56.md) | İlk kurulum daha sağlam: sesli yazmanın modelleri kopan bağlantıda kaldığı yerden iniyor, disk yetmiyorsa en başta söyleniyor, "Hey Pyn"in küçük doğrulayıcısı inmezse uyarı çıkıyor; yarım kalan giriş nedenini söylüyor; şirket ağında Windows proxy'si kullanılıyor; geçici bir GitHub hatası bağlantıyı silmiyor. |
| [1.0.55](docs/v3/releases/1.0.55.md) | Beyin'de alt yazılar ekrandakiyle uyuşuyor: Müdür ile Yazılımcı Tolga ayrı çiziliyor ve aynı adda rolleriyle yazılıyor, alt yazılar kesilmiyor, "yürüyor" yerine gidilen yer yazıyor. |
| [1.0.54](docs/v3/releases/1.0.54.md) | GitHub ile bağlan: kasa birkaç tıkla GitHub'daki özel bir repoya yedeklenir, ikinci bilgisayar aynı kasaya bağlanır; aynı adlı farklı notta ikisi de kalır, hiçbir şey silinmez. Windows'ta Git yoksa Cortex kendisi getirir. |
| [1.0.53](docs/v3/releases/1.0.53.md) | Koyu tema (Sistem / Açık / Koyu), sohbet listesinde oturumun maliyeti, sohbete resim ve dosya ekleme (Claude Code, Codex). Kasa eşitlemesi motorda (`beyin.py esitle`) ve masaüstü onu kullanıyor. Ofis'te sunucu rafı. |
| [1.0.52](docs/v3/releases/1.0.52.md) | Mikrofonu Cortex tutuyor: Windows'un mikrofon göstergesinde "Python" yerine Cortex görünüyor; uyandırma sözü ve yazıya çevirme değişmedi. Ayrıca yayımlanmadı, 1.0.53 ile geldi. |
| [1.0.51](docs/v3/releases/1.0.51.md) | Giriş yalnız tarayıcıda: Claude Code ve Codex'in girişi terminal penceresi göstermeden açılıyor, giriş bitince Cortex onu kendisi kapatıyor. Giriş yap'a yeniden basmak tarayıcıyı yeniden açıyor. |
| [1.0.50](docs/v3/releases/1.0.50.md) | OpenCode'a yalnız OpenCode Go API anahtarıyla bağlanılıyor; ilk açılışta anahtar soruluyor. Her araçta tek "Sil" aracı sıfırlıyor, "Ekle" yetkilendirmeyi yeniden açıyor ve giriş bitince pencere kendiliğinden "Giriş yapıldı" oluyor. |
| [1.0.49](docs/v3/releases/1.0.49.md) | OpenCode'un "Giriş yap" penceresi açık kalıyor: gerçek bir terminalde açılıyor, menüsü 0,1 saniyede kapanmıyor. opencode.ai'nin tanımadığı anahtar "bir şeyler ters gitti" yerine anahtarın reddi olarak, ne yapılacağıyla söyleniyor. |
| [1.0.48](docs/v3/releases/1.0.48.md) | Cortex'te OpenCode anahtarı kayıtlıyken sohbet Cortex'in kendi OpenCode'uyla çalışıyor: OpenCode 2'nin kendi kayıtlı girişi (süresi dolmuş anahtarıyla) girilen anahtarın önüne geçiyordu. OpenCode'un asıl ret sebebi iki saniyeye kadar bekleniyor. |
| [1.0.47](docs/v3/releases/1.0.47.md) | OpenCode'a API anahtarı Cortex'ten giriliyor ve OpenCode'un kendi kayıtlı girişinin önüne geçiyor. OpenCode bir mesajı reddedince asıl sebebi (örneğin "API anahtarının süresi dolmuş") kendi günlüğünden okunup sohbette gösteriliyor. Aynı araç için giriş penceresi açıkken ikincisi açılmıyor. |
| [1.0.46](docs/v3/releases/1.0.46.md) | Yapay zeka araçları penceresinde **Ekle** ve **Sil**: Sil aracın girişini bu bilgisayardan siler, sohbetten kaldırır ve Cortex'in indirdiği programı siler; Ekle sıfırdan kurar ve girişi açar. Yeni sohbette model ve mod ilk mesajdan önce seçiliyor. OpenCode 1.19'un giriş listesi okunuyor. |
| [1.0.45](docs/v3/releases/1.0.45.md) | OpenCode sohbeti giriş yaptığın sağlayıcının modeliyle başlıyor: OpenCode Go'ya giriş yapılmışken sohbet OpenCode Zen'in modeliyle açılıyor, her mesaj "provider authentication required" ile reddediliyordu. Böyle bir hata artık hangi sağlayıcıya giriş gerektiğini söylüyor. |
| [1.0.44](docs/v3/releases/1.0.44.md) | "Hey Pyn" AMD ekran kartlı dizüstülerde birkaç saniye daha erken duyuluyor: söz işlemcideki küçük modelle denetleniyor, sözün kendisi ayrıca yazıya çevrilmiyor; pilde Windows sesi yavaşlatmıyor; whisper.cpp kapanırsa yeniden başlıyor. Yapay zeka araçları penceresinde sohbetteki araç yeşil "Giriş yapıldı", sohbette olmayan "Cortex'te kullanılmıyor" diyor. "Her şeyiyle sil"den sonra hafıza yeni sürüme güncellenebiliyor. "Hepsini sil" Whisper "Hepsini sildim" yazsa da çalışıyor. |
| [1.0.43](docs/v3/releases/1.0.43.md) | Uygulama kendini güncelliyor: yeni sürüm yayımlanınca arka planda iniyor, "Yeniden başlat"la ya da Cortex kapanırken kuruluyor; kasadaki motor da kendiliğinden güncelleniyor. Silinip yeniden açılan kasada hafıza kuruluyor; OpenCode, Codex, Gemini CLI ve Qwen Code'u Cortex kendisi kuruyor, Node.js gerekmiyor; sohbette yalnız seçtiğin araçlar görünüyor; kaldırırken "her şeyiyle sil" seçeneği var. |
| [1.0.42](docs/v3/releases/1.0.42.md) | İlk açılış kolaylaştı: kasa Belgeler'de kendiliğinden açılıyor; OpenCode, Codex, Gemini CLI ve Qwen Code da uygulamadan kuruluyor; sesle yazma arka planda kuruluyor; kurulum sürerken yanlış "kurulamadı" uyarısı çıkmıyor. Sesli asistanda "Hey Pyn" varsayılan, cümle sonundaki "hepsini sil" çalışıyor, kapatılan kaydın yazısı sonraki pencereye düşmüyor. |
| [1.0.41](docs/v3/releases/1.0.41.md) | Grafiğin yanında bir rehber var: sayılar, klasör renkleri, bağlantı bekleyen ve yazılmayı bekleyen notlar, en çok bağlananlar. Sesin ekran kartı derlemesi kurulum dosyasıyla geliyor; "Mikrofondan ses gelmiyor" kısa bir duraksamada çıkmıyor; sunucudaki asistan araç listesinde "Sunucudaki Pyn". |
| [1.0.40](docs/v3/releases/1.0.40.md) | Kasa bağlı olduğu git deposuyla eşitlenebiliyor: bir bilgisayarda yazılan not sunucuya ve öbür cihazlara gidiyor; Ayarlar › Sunucu'da tek anahtar, sır taraması ve çakışmada üstüne yazmama. |
| [1.0.39](docs/v3/releases/1.0.39.md) | AMD / Intel ekran kartında ses yarı boyutlu modelle (yaklaşık 870 MB) yazıyor; daha çabuk hazır oluyor. |
| [1.0.38](docs/v3/releases/1.0.38.md) | 1.0.37'nin düzeltmeleri yeniden denendi: yeniden açılan sohbet gösterdiği izin moduyla çalışıyor, kilitli sohbet listesi silinmiyor, Windows satır sonlu notlarda başlıklar okunuyor. |
| [1.0.37](docs/v3/releases/1.0.37.md) | Uygulama baştan sona bir kullanıcı gibi denendi; 70'ten fazla sorun düzeltildi. |
| [1.0.36](docs/v3/releases/1.0.36.md) | Sohbette yeni Pyn; uygulama ekranı doldurarak açılıyor; ilk kurulumda giriş durumu görünüyor. |

[Bütün sürümler](docs/v3/releases/README.md)

## Geliştirme

```
Cortex/
├── desktop/    Masaüstü uygulaması: Electron, React, TypeScript
├── mobile/     Telefon uygulaması (Android): Capacitor, React, TypeScript
├── template/   Kasaya kurulan motor (template/.claude/scripts/), skill'ler ve başlangıç notları
├── scripts/    Kurucu, sürüm paketi ve test betikleri
├── tests/      Motorun testleri
├── tema/       Ananas teması ve Pyn'in marka dosyaları
└── docs/       Belgeler, sürüm notları, README görselleri
```

- **Motor:** yalnız Python standart kütüphanesiyle yazılır (3.11+). Testler: `python scripts/run_v3_tests.py`. Sesle yazma, kendi sanal ortamında çalışan ayrı bir yardımcıdır; motor onun paketlerini içe almaz.
- **Masaüstü uygulaması:** `desktop/` içinde `npm ci`, ardından `npm run dev` (geliştirme), `npm test` (birim testleri), `npm run e2e` (gizli pencerede uçtan uca testler), `npm run package` (Windows kurulum dosyası). Ayrıntılar: [desktop/README.md](desktop/README.md).
- **Telefon uygulaması:** `mobile/` içinde `npm ci`, ardından `npm test` ve `npm run build`; APK'yı CI derler (`cortex-telefon-apk`). Ayrıntılar: [mobile/README.md](mobile/README.md).
- **Testler:** motorun 2.000'i aşkın testi Windows, macOS ve Linux'ta Python 3.11 ve 3.13 için yazılmıştır; masaüstü uygulamasının birim testleri ve 150'yi aşkın uçtan uca kontrolü vardır.

Arama yerel kelime eşleştirmesi kullanır; anlam araması kurulursa notlar anlattıklarıyla da bulunur. Her soruda doğru hatırlama sözü vermez.

## In English

**Cortex is a local, persistent second brain for AI assistants.** Your notes stay on your computer as plain Markdown files, and Claude Code, Codex, OpenCode, Gemini CLI, Qwen Code, Kiro and local models (LM Studio, Ollama) share the same memory. Relevant notes are added to the assistant's context at session start and with each message, finished work is recorded as short source-linked receipts, and corrections you make become rules the next session already knows. The engine is a standard-library Python program that calls no model on its own, needs no account or server, and collects no telemetry.

- **Windows desktop app:** a no-terminal setup that brings Python if needed, chat with your own AI tool inside your notes, a note editor and graph, and *Ofis*, a living pixel-art office inside a brain.
- **Take a note anywhere:** `Ctrl+Alt+C` opens a small window over any app; on Windows, "Pyn, not al" or "Hey Pyn" opens it too. Speech is transcribed locally by Whisper (CUDA, Vulkan or CPU) and never leaves the computer.
- **Capture:** save the open browser page, a screenshot, a video, an article or a file with one key; your assistant extracts the text and links the lessons into your notes.
- **From your phone:** send a text, link, photo, file or voice note to your own Telegram bot and it lands in the vault's inbox.
- **Privacy:** notes marked `visibility: private` and folders named like "Private", "Secret" or "Passwords" never enter automatic context. The only automatic network requests are for updates, against GitHub: the engine asks whether a newer version exists (at most daily), and the Windows app asks half a minute after it starts and every 6 hours, then downloads a newer installer (about 160 MB) in the background. Both can be turned off: `beyin.py preferences --update-notifications off`, and Settings › About › "Download updates by itself".

The documentation is in Turkish; the desktop app also has an English interface. Download the Windows installer from the [latest release](https://github.com/GunduzTolga/Cortex/releases/latest). On macOS and Linux, install the engine with `python3 scripts/install_v3.py --vault <folder>` from the release package. The installer is not code-signed yet, so Windows SmartScreen may ask you to confirm (**More info → Run anyway**).

## Lisans ve marka

Kod açık kaynaktır: [MIT lisansı](LICENSE). Kullanabilir, değiştirebilir ve dağıtabilirsin. **Cortex** ve **Pyn** adları, Pyn'in mührü ve logo dosyaları lisansın dışındadır: değiştirilmiş bir sürümü kendi adınla ve kendi görsellerinle yayınla. Ayrıntılar: [MARKA.md](MARKA.md).

Bilgi derleme fikri için [Karpathy'nin bilgi tabanı desenine](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) teşekkürler.

---

<p align="center">
  <img src="tema/ananas/marka/pyn-muhur-56.png" width="28" alt=""><br>
  <b>Cortex</b>, <a href="https://solelunatech.com"><b>SoleLuna Tech</b></a> tarafından geliştirilir.
</p>
