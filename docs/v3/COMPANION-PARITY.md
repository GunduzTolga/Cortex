# Kişilik ve süreklilik incelemesi: eski 2.x ve öncül 3.0.2

İnceleme tarihi: 2026-09-17. Karşılaştırılan tabanlar: eski 2.x `2e074cc`, Cortex'ten önce
yayımlanmış öncül 3.0.2 `55cd4e8`. Kullanıcının aktardığı “kişilik/performans azaldı” geri bildirimi
bir kullanıcı gözlemidir. Aşağıdaki nedenler koddan doğrulanır; öznel kişilik puanı
veya tüm modeller için kalite artışı ölçülmüş değildir.

## Kayıp nerede oluştu?

| Davranış | Eski 2.x | Öncül 3.0.2 | Bu düzeltme |
| --- | --- | --- | --- |
| Kimlik kurulumu | Kişiselleştirilmiş CLAUDE ve Companion şablonları | ZIP installer yalnız teknik AGENTS/CLAUDE bloğunu kuruyordu; Core ve ilişki dosyaları oluşturulmuyordu | Ortak düşünme ortağı protokolü ve bir kez oluşturulan kullanıcıya ait başlangıç notları |
| Oturum açılışı | Core okuma talimatı ve deterministik ilişki köprüsü; üst sınır 16.000 karakter | Toplam 5.000 karakter; Core/Soul öncelikli sette yok; yinelenen JSON metadata bütçeyi tüketiyor | Core/Soul, düzeltmeler, son sonuç, aktif konu gövdeleri, son Journal ve bilgi haritası kısa kaynak bölümleriyle taşınıyor |
| “Beni tanıyor musun, nerede kalmıştık?” | İlişki kaynakları açılışta vardı | Sorgudaki kelimeler notla örtüşmüyorsa boş arama sonucu | İlişki sorularında deterministik companion bağlamı; genel arama sözleşmesi korunuyor |
| Journal ve Threads seçimi | Son Journal girişi; ancak Threads yalnız başlık/durum ve 12 satırdı | Journal dosya sonundan kırpılıyor; yeni kayıt en üstteyse kaybolabiliyor; kapalı konular bütçe tüketiyor | En yeni tarihli Journal, aktif Threads gövdesi; kırpma açık ve dosya yoluyla gösteriliyor |
| İlişkiden öğrenme | Core/Journal/Threads/Last-Session/Kurallar açıkça ajanın sorumluluğuydu | beyin skill'i ağırlıklı olarak görev/receipt işlemlerini anlatıyordu | Açık kullanıcı düzeltmesi, gerekçe, açık kalan adım ve anlamlı gözlem için somut yazım protokolü |
| Bilgi damıtma | Model compiler kavram, bağlantı ve bilgi indeksi üretiyordu | Compiler emekli edildi; receipt indeksi üretiliyor, sentez talimatı çok kısaydı | Aktif ajan için kavram/bağlantı/indeks güncelleme akışı; ayrı model çağrısı yok |

Kaynaklar: `scripts/install_v3.py`, `template/CLAUDE.md`,
`template/.claude/hooks/session-start.sh`, `template/.claude/scripts/compile.py`,
`template/.claude/scripts/beyin_v3_hook.py`, `template/.agents/skills/beyin/SKILL.md`.

Upstream #27 sorun kaydı boş SessionStart sorgusunda
ilişki kaynaklarının seçilmediğini doğrudan raporladı. Önceki #29 düzeltmesi dört dosyayı
önceliklendirdi ama Core/Soul ve eksik kurulum/öğrenme protokolünü tamamlamadı.
Upstream #21 sorun kaydı ise eski 2.x'in Threads gövdesini
kaybettiğini gösterir: eski 2.x'in hatalı satır filtresi geri getirilmedi. Windows hook
arızaları da algılanan unutkanlığa katkı yapmış olabilir; bunlar öncül 3.0.2'de ayrı olarak
düzeltildi. Yeni upstream #32 raporu öncül 3.0.1
kurulumunu anlatır; 3.0.2'de tekrar üretildiği varsayılmadı.

## Kurulum ve veri koruması

`beyin_v3_companion.py` pakete dahil edilir. Temiz installer eksik başlangıç notlarını
bir kez oluşturur. Eski 2.x kurulumundan veya önceki bir sürümden yönetilen güncellemede yeni worker ilk çalışmada aynı
kontrolü yapar. Önce mevcut Companion/Echo dizini, yoksa tek yerel Core/Soul dizini
kullanılır; birden fazla kimlik adayı varsa seçim uydurulmaz. Arşiv ve symlink dizinleri
kimlik olarak keşfedilmez. Kullanıcının Soul dosyası varsa rakip bir Core oluşturulmaz.

Başlangıç notları paket manifestinin yönetilen dosyalarına eklenmez. Kişisel değişiklikler,
güncelleme ve rollback/uninstall sonrasında kalır. Bir kez başlatıldıktan sonra kullanıcının
sildiği notlar yeniden yaratılmaz. Başlatma işareti yalnız dış yerel runtime state'indedir.
Öğrenme ve ilişki yazımları aktif ajan tarafından yapılır; worker kullanıcı geçmişi uydurmaz.

Normal 5.000, Ekonomik 2.000 karakter sınırı ve kayıtlı tercihler korunur. Daha az
bağlamda bütün dosyanın sığacağı iddia edilmez: kırpılan kaynağa okuma işareti eklenir.
Private/untrusted ve indekslendikten sonra değişmiş kayıtlar otomatik bağlamdan dışlanır.
`no_memory` olayları bağlam enjekte etmez ve kuyruğa yazılmaz.

Bütçe paylaşımı (upstream #45): `Kurallar.md`
ve `Last-Session.md` eşit paylaşımdan önce bir taban pay alır; kurallar dosyası sığmadığında
yalnız sonu değil, başı ve sonu birlikte gelir ve aradaki işaret kaç karakterin atlandığını
ve dosyayı okumak gerektiğini söyler. Kesme satır sınırındadır, yarım kural gelmez. Bilgi
haritası ve ilişkili kaynaklar payını aldıktan sonra artan bütçe kırpılmış companion
bölümlerine geri verilir; sınır hiçbir durumda aşılmaz.

Sıkıştırmadan sonra kendi devir kartı (upstream #906, #1409, #1420): açılış `Last-Session.md`
dosyasını baştan gösterir; paralel oturumların olduğu bir kasada en üstteki kart çoğu zaman başka
bir oturumundur ve bu oturumun açık adımı aşağıda kesilir. Claude Code bağlamı sıkıştırdıktan sonra
gelen `SessionStart` (`source: compact`), başlığı bu oturumun `· <session_id[:8]>` parçasıyla biten
tarihli kartı en üstte değilse açılışın önüne ayrıca ekler (`This session's own handoff card`,
en fazla 1.600 karakter, fazlası `read source` işaretiyle kesilir). Kart açılışın kullandığı aynı
kaynak doğrulamalı anlık görüntüden okunur: private, güvenilmeyen, dışlanmış ya da eşitlemeden
sonra değişmiş bir `Last-Session.md` burada da hiçbir şey vermez; kod bloğundaki örnek başlık kart
sayılmaz, CRLF satır sonlu dosya aynı okunur. Kopyanın yeri açılışın bütçesinden ayrılır, böylece
toplam metin istemci sınırını aşmaz. Açılış kartı zaten bütün olarak gösteriyorsa kopya eklenmez
ve açılış tam bütçesiyle yeniden çizilir; bu daha geniş çizim kartı göstermiyor, istemcinin kendi
ölçüsünü aşıyor ya da açılıştan önceki bildirimler yüzünden kartı sondan kesiyorsa ilk çizim ve
kopya korunur. Normal açılış, `resume` ve başka bir oturumun sıkıştırması değişmez.

Bu paylaşımdan önce companion dosyaları kaynak doğrulamalı anlık görüntüden 200.000
karakterlik bir üst sınırla okunur (upstream #374).
Payından kısa kalan dosya artanı uzun dosyalara bırakır; böylece kural kırpması ve
`rules X-Y (n of N)` işaretindeki numaralar dosyanın tam metni üzerinden hesaplanır.
Önceden pay eşit bölünüyordu ve yaklaşık 40.000 karakteri aşan bir `Kurallar.md` bu
katmanda başını kaybediyordu: dosyanın başındaki özet açılışa hiç ulaşmıyor, işaret de
kuralları kesik metinden sayıyordu. Üst sınırı aşan bir `Kurallar.md` artık bu katmanda da
başı ve sonuyla tutulur; `Journal.md` en yeni kayıtlar altta olduğu için sonuyla tutulmaya
devam eder.

Kapsamlı kurallar (#333, upstream #375): tek bir
projeye ya da alana ait düzeltme `projects/<proje>/Kurallar.md` dosyasına yazılır; global
`Kurallar.md` içinde en çok `[kapsam: <proje>]` etiketli tek satırlık işaretçi kalır. Etiket
`[kapsam: ...]` ya da `[scope: ...]` biçimindedir (köşeli parantezsiz `kapsam: ad` da tanınır),
virgülle birden çok ad alır; `genel`, `global`, `all` ve `herkes` etiketsiz kuralla aynıdır. Etiket, satır başında `-`, `*`, `+`,
`1.` ya da `1)` ile açılan liste maddesinin herhangi bir satırında durabilir; madde boş satıra
ya da başlığa kadar sürer. Ad karşılaştırması büyük/küçük harf ve Türkçe karakter farkını yok
sayar. Hook başka projelerin etiketli maddelerini yalnız kanca girdisinde etkin bir `project`
adı geldiğinde eler; o zaman vault kökündeki `projects/`, `Projeler/` ve `projeler/` altında
bu adı birebir taşıyan klasörden ilk bulunan `Kurallar.md` (yoksa `rules.md`) dosyasını da
ekler. Sembolik bağ ve vault dışına çıkan yol okunmaz; dosya indekslenmiş ve `private`
olmayan bir kaynak olmalıdır. Claude Code kanca girdisinde `project` alanı göndermez: orada
etiketli kurallar da açılışa girer ve proje dosyası otomatik gelmez. Bu yüzden işaretçi satırı
ajana dosyayı ne zaman açacağını söyler. Etkin projeyi `cwd` üzerinden bulma ayrı bir iştir
(upstream #288).

## Boyut sınırı ve arşivleme (#96)

Upstream #96 sorun kaydı beş haftalık bir kasada
`Last-Session.md` dosyasının yaklaşık 94.000, `Threads.md` dosyasının yaklaşık 57.000
karaktere büyüdüğünü raporladı. Bağlam bütçesi bu dosyaları kırpıyordu, fakat kırpma işareti
ajanı dosyanın tamamını okumaya yönlendiriyordu ve büyüme hiçbir çıktıda görünmüyordu. Kök
neden talimattaydı: "güncelle" deniyor, biçim ve sınır verilmiyordu. Her mesajı ayrı görev
sayan istemcilerde güncelleme her turda yeni tarihli paragraf olarak ekleniyordu.

Düzeltme dört parçadır:

- **Talimat.** `Last-Session.md` içinde oturum başına bir devir kartı açılır (`## YYYY-MM-DD HH:MM · <etiket> · <session_id[:8]>`)
  ve oturum yalnız kendi kartını yerinde günceller; başka oturumların kartları ezilmez. `Threads.md`
  içinde konu yerinde güncellenir. Süreklilik kontrolü her cevapta değil, anlamlı bir iş parçası
  bittiğinde yapılır. `## Previous`/`## Önceki` bölümüne ajan dokunmaz; eski kartları yalnız
  aşağıdaki komut taşır.
- **Ölçülebilir sınır.** Varsayılan sınır `Last-Session.md` için 3.000, `Threads.md` için
  8.000 karakterdir. Sayım Unicode karakteridir; bayt veya UTF-16 birimi değildir, bu yüzden
  Türkçe veya emoji yoğun bir dosya olduğundan büyük görünmez. `preferences
  --last-session-chars N --threads-chars N` sınırı 1.000 ile 200.000 arasında değiştirir,
  `0` kapatır. Ayar vault içindeki `.beyin-preferences.json` dosyasına değil, runtime
  klasöründeki `companion-limits.json` dosyasına yazılır. Eski sürümler bilinmeyen tercih
  alanını reddettiği için bu seçim rollback sonrasında hook'ları bozmaz; karşılığında ayar
  makineye özeldir. Bozuk bir sınır dosyası sessizce ezilmez, varsayılanlar kullanılır.
- **Görünürlük.** Sınır aşılırsa companion bağlamının ilk satırı tek bir `Memory hygiene:`
  uyarısıdır. Uyarı dosya adını, gerçek boyutu ve sınırı yazar, ajana dosyayı baştan sona
  okumamasını ve `companion-compact` çalıştırmasını söyler. Paralel oturum bildirimi
  açıkken `Last-Session.md` sınırı aşılırsa uyarı bunun yerine başka oturumların taze
  kartlarını sırf uyarıyı kaldırmak için arşivlememeyi söyler ve dosyayı sığdıran,
  1.000 karaktere yuvarlanmış `--last-session-chars` önerisini gösterir (en çok 200.000;
  daha büyük dosyada koordineli inceleme önerilir). Ayar kendiliğinden değişmez. Uyarı
  bağlam bütçesinin içindedir. `doctor` bütün companion dosyalarının boyutunu `companion_hygiene` altında
  raporlar; `--human` çıktısında sınırı aşan her dosya için bir satır görünür. Bu bir
  senkronizasyon arızası değildir, `doctor` durumunu değiştirmez. `Kurallar.md`,
  `Core.md`/`Soul.md` ve `Journal.md` bilerek birikir; boyutları yalnız bilgi olarak
  gösterilir, bunlara sınır uygulanmaz. Hook `Kurallar.md` dosyasını doğrudan okur ve
  sığmadığında başını ve sonunu atlanan kural aralığıyla birlikte verir (#45, #196).
  `doctor` ayrıca `companion_rules_opening` altında Claude Code açılışının kural metninin
  en fazla kaç karakterini tam gösterdiğini (`share`) hook'un kendi hesabıyla verir; sayı
  öbür companion dosyalarının o anki boyutuna ve receipt'e göre değişir. Kurallar
  kırpılıyorsa `--human` çıktısında tek satır görünür. Bilgi amaçlıdır, `doctor` durumunu
  değiştirmez ve hiçbir dosya yazmaz (#374).
- **Kayıpsız arşivleme.** `python3 beyin.py companion-compact` açık bir komuttur; hook,
  worker veya zamanlayıcı onu kendiliğinden çalıştırmaz. Yalnız sınırı aşan dosyada önce
  `## Previous`/`## Önceki` (Last-Session) veya `## Closed`/`## Kapanan`/`## Kapalı`
  (Threads) bölümünün gövdesini, sonra dosya sınıra inene kadar en eski tarihli kayıtları
  taşır. `Last-Session.md` sınırı aşınca sınırın yüzde 70'ine kadar küçültülür; yeni devir
  kartları dosyayı hemen yeniden sınırın üstüne çıkarmaz. Kartlar bölünmediği için sonuç bu
  hedefin üstünde kalabilir. Tarihli kayıt, ilk karakterlerinde ISO (`2026-10-12`) ya da yazıyla
  (`12 Ekim 2026`, `12 October 2026`; aralıkta son gün: `4→5 Ekim 2026`) tarih bulunan bir
  başlık, paragraf veya liste maddesidir ve bir sonraki kayda ya da tarihsiz başlığa kadar sürer. Tarihli bir
  başlık bir kart açar: aynı ya da daha üst seviyedeki bir sonraki başlığa kadar içindeki
  tarihli satırlar ve alt başlıklar o kartındır; kart bölünmeden ya kalır ya da bütün
  halde taşınır (#118). Devir kartının
  ve her konu başlığının en yeni kaydı yerinde kalır. Threads'te `## Active`/`## Aktif`/`## Açık`
  bölümünün doğrudan altındaki tarihli satırlar bir konunun kendisi olabileceği için taşınmaz.
  Taşınan satırlar kelimesi kelimesine ve sırasıyla companion klasöründeki
  `Arşiv/<Dosya>-YYYY-MM.md` dosyasına eklenir. Tek istisna: arşiv bir klasör derinde
  olduğu için düz bir paragraf satırındaki tek satırlık `[metin](../yol)` ve `![alt](../yol)`
  bağlantısının hedefine bir `../` daha eklenir; bağlantı arşivden aynı dosyaya gider, `#başlık`,
  başlık metni ve `<...>` biçimi korunur. Kapsam dışı kalıp olduğu gibi taşınanlar: kod blokları
  ve satır içi kod, HTML ve HTML yorumları, `%%` yorumları ve matematik, alıntı blokları,
  girintili ya da liste içi kod, referans tanımları (`[x]: ../yol`), tablolar, dipnotlar, wiki
  bağlantıları, URL'ler, `/` ve `#` ile başlayan hedefler, `../` ile başlamayan göreli hedefler
  (`not.md`, `./not.md`) ve kasanın dışına çıkan hedefler. Paragrafında ya da dosyada
  ayrıştırması belirsiz bir yapı varsa bağlantı da olduğu gibi kalır. Tam metin yedeği
  (`needs_rewrite`) hiç değiştirilmez. Arşiv `visibility: private` işaretlidir;
  otomatik bağlama ve olağan aramaya girmez, gerektiğinde doğrudan açılır. Canlı dosyada
  arşiv yolunu gösteren tek bir satır kalır. Frontmatter, kod blokları, CRLF satır sonları
  ve tarihsiz yapı korunur. Taşınacak tarihli kayıt yoksa ya da taşımadan sonra dosya
  hala sınırı aşıyorsa komut dosyanın kalan tam metnini aynı aylık arşive kelimesi
  kelimesine yedekler (`backup: written`; dosya değişmemişse yeniden kopyalamaz,
  `backup: exists`) ve `needs_rewrite` döner; ajan dosyayı ancak bundan sonra sınır içinde
  yeniden yazar, böylece özetleme hiçbir metnin tek kopyası olmaz (#168). Arşiv
  yazıldıktan sonra canlı dosya değişmişse arşiv eski baytlarına döner ve `conflict`
  raporlanır. `--dry-run` hiçbir şey yazmadan planı gösterir. Komut model çağırmaz ve
  bitince yeni boyutları indekslemek için `sync` çalıştırır.
- **Karar defteri.** Taşınan metindeki karar satırları (`**Karar:**`, `**Karar (Ad):**`,
  `**Karar 2 (Ad):**`, `**Decision:**`; liste maddesi olabilir, kod bloğu içindekiler sayılmaz)
  ayrıca companion klasöründeki `Kararlar.md` dosyasına, geldikleri kartın başlığı ve arşiv
  yoluyla kelimesi kelimesine eklenir. Aynı satır ikinci kez eklenmez; dosya yalnız eklenerek
  büyür. `Kararlar.md` `visibility: internal` bir nottur, arşivin aksine aramaya ve bağlama
  girer; böylece kartı arşive giden bir karar görünür kalır. Canlı kartta kalan karar
  kopyalanmaz. Rapor `decisions_added` (`--dry-run`'da `decisions_planned`) sayısını verir.

`tests/v3_companion_hygiene_test.py` sentetik verilerle #96'daki iki biçimi (en üste eklenen
tarihli paragraflar ve budanmamış `## Previous Sessions`; konu başına onlarca tarihli
güncelleme ve kapalı bölüm) kurar. Uyarının her bütçede tek satır geldiğini, sınırdaki
dosyada gelmediğini, tek ek kaydın bir sonraki oturumda yakalandığını, sayımın karakterle
yapıldığını, `doctor` raporunu, ayarın doğrulanmasını ve arşivlemenin satır satır kayıpsız,
sıralı, tekrarlanabilir ve eşzamanlı düzenlemeye karşı güvenli olduğunu sınar.

## Doğrulama

`tests/v3_companion_test.py` sentetik verilerle temiz ZIP kurulumu, üç istemcide aynı
bağlam, Normal/Ekonomik/alt sınır bütçeleri, ilişki sorusu, yanlış kimlik/arşiv ayrımı,
private/untrusted/değişmiş kaynaklar, büyük ve yeni-giriş-üstte Journal, bilgi haritası,
güncelleme/rollback koruması ve tek seferlik başlangıç davranışını sınar.

İlk sekiz regresyon senaryosu aynı dosyayla yayımlanmış `v3.0.2` üzerinde çalıştırıldı:
7 başarısız, 1 başarılı. Düzeltmede sekizi de geçti. Son genişletilmiş companion paketi
13/13 geçti. Eski sürümün başarısızlıkları özellikle eksik Core/kimlik, 2.000 karakterde
kaybolan bağlam, boş ilişki sorgusu ve no-memory ihlalini görünür kıldı.

Yerel tam suite 199/199, bunun içindeki `v3_*` testleri 152/152 geçti. Donmuş semantik sözleşme
development 10/10 ve holdout 6/6 olarak korundu. Gerçek öncül 3.0.2 kodundan kurulmuş eski
güncelleyiciyle yerel `3.0.3` aday ZIP'ine geçiş, ilk worker'da eksik notların başlatılması,
hook'tan kimlik geri okuma ve 3.0.2'ye rollback sırasında kişisel notların korunması geçti.
Bu aday paket test sürümüdür; yayımlanmış release iddiası değildir.

```sh
python3 -m unittest discover -s tests -p 'v3_companion_test.py'
python3 -m unittest discover -s tests -p 'v3_*test.py'
python3 scripts/evaluate_v3.py
# Aynı regresyonları açılmış eski checkout üzerinde çalıştırmak için:
BEYIN_TEST_REPO=/path/to/v3.0.2 python3 tests/v3_companion_test.py
```

Bunlar kaynak aktarımı, kurulum ve koruma sözleşmelerinin testleridir. Yeni canlı model
konuşmalarında kişilik kalitesi için kör kullanıcı karşılaştırması yapılmadı. Öğrenme
protokolünün uygulanması aktif ajanın talimat takibine bağlıdır; mevcut hafıza verisi
otomatik olarak geriye dönük yeniden yazılmaz.

Karar defteri kaynak kartın gizlilik ve güven sınırını genişletmez: private, untrusted veya reddedilmiş kaynaklardan karar kopyalanmaz. Yeni `Kararlar.md` yerel aramaya açık (`visibility: internal`) ve uzak danışmana kapalıdır (`remote_allowed: false`). Var olan defterin de `remote_allowed: false` veya `visibility: private` taşıması gerekir; bozuk ya da uygun olmayan defterde kartlar taşınmadan dikkat uyarısı döner. Aynı satır farklı kartlarda geçiyorsa her kartın kararı ayrı korunur; aynı kartın tekrar denemesi yeni kopya eklemez.

En yeni kuralları dosyanın sonuna ekliyorsanız, Markdown gövdesinin ilk satırına
`<!-- beyin:rules-order=latest -->` koyabilirsiniz. Kurallar açılışa sığmadığında aynı pay içinde
sondaki tam kural maddeleri gösterilir, baştakiler numarasıyla atlanmış diye işaretlenir. İşaret
yoksa baştan ve sondan gösterme düzeni geçerlidir. Hangi kural sıralarının atlandığını `doctor`,
kural metnini göstermeden `companion_rules_opening.omitted_rules` alanında bildirir. Bu ölçüm
standart bir referans açılışındır (`measurement: reference_opening`); canlı oturuma özel
bildirimler kural metnine kalan payı ve atlanan aralığı değiştirebilir.

Her açılışta görünmesi gereken birkaç kural maddesine `<!-- beyin:pin -->` işareti
koyabilirsiniz (upstream #890, #924): maddenin herhangi bir satırına, `**neden:**` gerekçesinden
sonra da yazılabilir; gerekçeler açılışa sığmadığı için atıldığında işaret maddede kalır.
Obsidian'ın okuma görünümünde görünmez. Kod bloğu (liste içinde girintili olanlar dahil) ya da
satır içi kod içinde örnek olarak yazılan işaret maddeyi sabitlemez. Gerekçeler atılırken kod
olduğu gibi kalır: kod içinde yazılan `**neden:**` gerekçe sayılmaz ve bir gerekçe kod bloğunu
ortadan bölmez; böylece örnek işaret canlıya dönüşmez, canlı işaret de maddesinde kalır. Kırpma
gerektiğinde işaretli maddeler önce yer alır: atlanan aralıktan gelenler kırpma işaretinin hemen
önünde, madde olarak (ardından gelen başlık ya da girintisiz paragraf olmadan) gösterilir;
işaretteki sayı ve `doctor`'ın `omitted_rules` alanı yalnız gerçekten gösterilmeyen maddeleri
sayar. Aralıktaki maddelerin hepsi gösterilen sabit maddelerse yalnız kural olmayan metin
atlanmıştır: kural aralığı adlandırılmaz, düz kırpma işareti sabit maddelerin önünde durur. Bu,
iki düzende de (baştan ve sondan ya da `rules-order=latest`) ve proje klasörlerindeki
`Kurallar.md` dosyalarında aynı çalışır. Sabitlenenler kural payının en fazla yarısını kullanır
(dosyadaki sırayla, sığanlar); sığmayan işaretli maddeler normal kırpılır ve `doctor` bunları
`companion_rules_opening.pinned_omitted` alanında ve `--human` çıktısında bildirir. İşaretsiz
dosyada kırpma eskisiyle aynıdır. Cortex'in baştan ve sondan düzeni satır sınırında keser
(upstream madde sınırında keser); sabit maddeler bu düzenin üstüne eklenir.

Doctor, kaynak doğrulamasından geçmeyen Kurallar.md için açılış ölçümünü `stale` olarak bildirir; `beyin.py sync` sonrasında yeniden kontrol edin. Bu tanı salt okunurdur, dışlanan kural metnini göstermez ve kuralları arşive taşımaz.
