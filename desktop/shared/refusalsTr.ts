/**
 * What the main process says, in Turkish.
 *
 * The main process refuses in English (src/i18n/index.ts): a sentence it threw
 * reaches the window as the detail under a translated title, or as the line
 * under a chat answer that failed. A window in Turkish showed a Turkish title
 * over an English sentence; this puts the sentence in Turkish too, at the
 * point where it is shown, so the main process and its tests keep one language.
 *
 * One rule per sentence the main process can throw (electron/**, setup.ts
 * aside: it speaks Turkish already). What a sentence carries - a path, a
 * name, a program's own words - is caught and put back as it was. A sentence
 * no rule knows comes back unchanged: a CLI's own error, a system error.
 * tests/refusalsTr.test.ts reads electron/ for thrown sentences, so a new one
 * without a rule here fails the tests.
 */

interface Rule {
  pattern: RegExp;
  say: (parts: string[]) => string;
}

/** Why a name was refused (core/vaultNotes.ts, `nameProblem`), as tr.ts says it under the name field. */
const NAME_PROBLEMS: Record<string, string> = {
  empty: 'ad boş',
  long: 'ad çok uzun',
  characters: 'ad şunları içeremez: \\ / : * ? " < > | # ^ [ ]',
  dot: 'ad nokta ile başlayamaz, nokta ya da boşlukla bitemez',
  reserved: 'Windows bu adı kendine ayırıyor',
};

/** The reason in brackets where it is known; left out where it is not, rather than shown in English. */
const why = (problem: string) => (NAME_PROBLEMS[problem] ? ` (${NAME_PROBLEMS[problem]})` : '');

/** What is not done to a note Cortex keeps (vaultNotes.ts, `refuseKept`); anything else, said in general. */
const NOT_DONE: Record<string, string> = {
  'moved or renamed': 'taşınamaz ya da yeniden adlandırılamaz',
  'put in the bin': 'çöpe taşınamaz',
};
const notDone = (what: string) => NOT_DONE[what] ?? 'değiştirilemez';

/** Where something already is: a folder by its path, or the vault itself. */
const placed = (folder: string) => (folder === 'the vault' ? 'Kasada' : `${folder} klasöründe`);

/** A program's last words carry one sentence of Cortex's own (acp.ts, a line too long): that one is put in Turkish, the program's are left. */
const programWords = (text: string) => text.replace(/A message longer than (\d+) bytes: the program was stopped\./g, '$1 bayttan uzun bir mesaj geldi: program durduruldu.');

/** Order matters only where one sentence begins as another does: the longer first. */
const RULES: Rule[] = [
  // electron/ipc.ts
  { pattern: /^Refused: not the app’s own page\.$/, say: () => 'Reddedildi: bu, uygulamanın kendi sayfası değil.' },

  // electron/services/acp.ts: a program spoken to over JSON-RPC
  { pattern: /^The program is not running\.$/, say: () => 'Program çalışmıyor.' },
  { pattern: /^The program stopped\.$/, say: () => 'Program durdu.' },
  { pattern: /^The program stopped: ([\s\S]*)$/, say: ([words]) => `Program durdu: ${programWords(words)}` },
  { pattern: /^The program refused\.$/, say: () => 'Program isteği reddetti.' },

  // electron/services/acpChat.ts, codexChat.ts, claudeChat.ts, chat.ts, auth.ts
  { pattern: /^([\s\S]+?) is not installed on this machine\.$/, say: ([cli]) => `${cli} bu bilgisayarda kurulu değil.` },
  { pattern: /^The program did not start a session\.$/, say: () => 'Program bir oturum başlatmadı.' },
  { pattern: /^The AI tool did not answer within (\S+) seconds of starting, and was closed\.$/, say: ([seconds]) => `Yapay zeka aracı açıldıktan sonra ${seconds} saniye içinde cevap vermedi ve kapatıldı.` },
  { pattern: /^The chat is not connected; write to it first\.$/, say: () => 'Sohbet bağlı değil; önce bir mesaj yaz.' },
  { pattern: /^Claude Code was stopped\.$/, say: () => 'Claude Code durduruldu.' },
  { pattern: /^Claude Code stopped\.$/, say: () => 'Claude Code durdu.' },
  { pattern: /^Claude Code stopped: ([\s\S]*)$/, say: ([words]) => `Claude Code durdu: ${words}` },
  { pattern: /^Claude Code could not start\.$/, say: () => 'Claude Code başlatılamadı.' },
  { pattern: /^Claude Code could not start \(([^)]*)\)\.$/, say: ([code]) => `Claude Code başlatılamadı (sistem hatası: ${code}).` },
  { pattern: /^(Claude Code|Codex) could not answer\.$/, say: ([tool]) => `${tool} cevap veremedi.` },
  { pattern: /^Codex did not start a thread\.$/, say: () => 'Codex bir konuşma başlatmadı.' },
  { pattern: /^Codex stopped\.$/, say: () => 'Codex durdu.' },
  { pattern: /^Codex stopped: ([\s\S]*)$/, say: ([words]) => `Codex durdu: ${words}` },

  // electron/services/localChat.ts: LM Studio, Ollama
  { pattern: /^([\s\S]+?) is not running\. Open it, load a model, and write again\.$/, say: ([server]) => `${server} çalışmıyor. Uygulamayı aç, bir model yükle ve yeniden yaz.` },
  { pattern: /^([\s\S]+?) is not running, or has no model\. Open it, load a model, and write again\.$/, say: ([server]) => `${server} çalışmıyor ya da yüklü bir modeli yok. Uygulamayı aç, bir model yükle ve yeniden yaz.` },
  { pattern: /^([\s\S]+?) did not answer in time: it may be busy\. Wait a moment and write again\.$/, say: ([server]) => `${server} zamanında cevap vermedi: meşgul olabilir. Biraz bekleyip yeniden yaz.` },
  { pattern: /^([\s\S]+?) has no model\.$/, say: ([server]) => `${server}: yüklü bir model yok.` },

  // electron/services/hermesChat.ts: a Hermes Agent on another computer
  { pattern: /^That is not the address of a Pyn server\. Give it as https:\/\/host:port\.$/, say: () => 'Bu bir Pyn sunucusunun adresi değil. https://host:port biçiminde yaz.' },
  { pattern: /^That is not the name of a profile: letters, digits, - and _ only\.$/, say: () => 'Bu bir profil adı değil: yalnız harf, rakam, - ve _ olabilir.' },
  { pattern: /^Pyn on the server needs its API key \(API_SERVER_KEY\)\.$/, say: () => 'Sunucudaki Pyn için API anahtarı (API_SERVER_KEY) gerekli.' },
  { pattern: /^A new address needs its key again: a kept key is sent only to the server it was given for\.$/, say: () => 'Yeni bir adres için anahtarı yeniden gir: kayıtlı anahtar yalnız verildiği sunucuya gönderilir.' },
  { pattern: /^The key kept for Pyn on the server cannot be read on this computer\. Give its API key again in the AI tools window\.$/, say: () => 'Sunucudaki Pyn için kayıtlı anahtar bu bilgisayarda okunamıyor. API anahtarını yapay zeka araçları penceresinde yeniden gir.' },
  { pattern: /^Pyn on the server is not set up: give its address and its API key in the AI tools window\.$/, say: () => 'Sunucudaki Pyn ayarlı değil: adresini ve API anahtarını yapay zeka araçları penceresinde gir.' },
  { pattern: /^Pyn on the server answered with more than Cortex reads\.$/, say: () => 'Sunucudaki Pyn, Cortex’in okuyabileceğinden uzun bir cevap verdi.' },
  { pattern: /^Pyn on the server could not be reached([\s\S]*?)\. Check that the server is running and that the address is right\.$/, say: ([code]) => `Sunucudaki Pyn’e ulaşılamadı${code}. Sunucunun çalıştığını ve adresin doğru olduğunu kontrol et.` },
  { pattern: /^Pyn on the server stopped answering mid-way: the connection was lost\.$/, say: () => 'Sunucudaki Pyn cevabın ortasında sustu: bağlantı koptu.' },
  { pattern: /^([\s\S]+?) stopped answering mid-way: the connection was lost\.$/, say: ([server]) => `${server} cevabın ortasında sustu: bağlantı koptu.` },
  { pattern: /^Pyn on the server did not take the key\. Give its API_SERVER_KEY again in the AI tools window\.$/, say: () => 'Sunucudaki Pyn anahtarı kabul etmedi. API_SERVER_KEY anahtarını yapay zeka araçları penceresinde yeniden gir.' },
  { pattern: /^Pyn on the server is busy with this session\. Wait for its turn to end, or choose another session\.$/, say: () => 'Sunucudaki Pyn bu oturumda meşgul. Süren işin bitmesini bekle ya da başka bir oturum seç.' },
  { pattern: /^Pyn on the server is busy with this session: ([\s\S]*)$/, say: ([words]) => `Sunucudaki Pyn bu oturumda meşgul: ${words}` },
  { pattern: /^Pyn on the server is running as many turns as it takes\. Try again in a moment\.$/, say: () => 'Sunucudaki Pyn aynı anda alabileceği kadar iş yürütüyor. Birazdan yeniden dene.' },
  { pattern: /^Pyn on the server refused \(HTTP ([^)]*)\)\.$/, say: ([status]) => `Sunucudaki Pyn isteği reddetti (HTTP ${status}).` },
  { pattern: /^Pyn on the server refused \(HTTP ([^)]*)\): ([\s\S]*)$/, say: ([status, words]) => `Sunucudaki Pyn isteği reddetti (HTTP ${status}): ${words}` },
  { pattern: /^Pyn on the server answered with something Cortex does not read\. Is this the address of its API server\?$/, say: () => 'Sunucudaki Pyn, Cortex’in okuyamadığı bir cevap verdi. Bu, API sunucusunun adresi mi?' },
  { pattern: /^There is no Pyn API server at this address: check the address and the profile\.$/, say: () => 'Bu adreste Pyn’in API sunucusu yok: adresi ve profili kontrol et.' },
  { pattern: /^Pyn on the server did not start a session\.$/, say: () => 'Sunucudaki Pyn bir oturum başlatmadı.' },
  { pattern: /^That session is gone\.$/, say: () => 'Bu oturum artık yok.' },
  { pattern: /^Pyn on the server could not finish the answer\.$/, say: () => 'Sunucudaki Pyn cevabı bitiremedi.' },
  { pattern: /^Pyn on the server could not finish the answer: ([\s\S]*)$/, say: ([words]) => `Sunucudaki Pyn cevabı bitiremedi: ${words}` },
  { pattern: /^Pyn on the server stopped\.$/, say: () => 'Sunucudaki Pyn durdu.' },
  { pattern: /^Pyn on the server stopped: ([\s\S]*)$/, say: ([words]) => `Sunucudaki Pyn durdu: ${words}` },

  // electron/services/auth.ts, keys.ts: signing in, keys
  { pattern: /^Not a tool Cortex signs in to\.$/, say: () => 'Bu, Cortex’in giriş yaptığı araçlardan biri değil.' },
  { pattern: /^This tool is not signed in to from here\.$/, say: () => 'Bu araca buradan giriş yapılmıyor.' },
  { pattern: /^Signing in from Cortex opens a console window, which only Windows does here\.$/, say: () => 'Cortex’ten giriş yapmak bir konsol penceresi açar; bu yalnız Windows’ta çalışır.' },
  { pattern: /^Cortex does not install this tool\.$/, say: () => 'Cortex bu aracı kurmuyor.' },
  { pattern: /^Installing from Cortex opens a console window, which only Windows does here\.$/, say: () => 'Cortex’ten kurmak bir konsol penceresi açar; bu yalnız Windows’ta çalışır.' },
  { pattern: /^This tool is installed already\.$/, say: () => 'Bu araç zaten kurulu.' },
  { pattern: /^This tool is not installed on this computer\.$/, say: () => 'Bu araç bu bilgisayarda kurulu değil.' },
  { pattern: /^This tool is being installed already\.$/, say: () => 'Bu araç zaten kuruluyor.' },
  {
    pattern: /^The tool was signed out and taken from the chat, but its files are in use\. Close Cortex, open it again and remove it once more\.$/,
    say: () => 'Aracın girişi silindi ve sohbetten kaldırıldı, ama dosyaları şu an kullanımda. Cortex’i kapatıp yeniden aç, sonra bir kez daha Sil’e bas.',
  },
  // electron/services/acpChat.ts: OpenCode signed in, the chosen model's provider not
  // OpenCode's own sentence from its log (acpChat.ts, opencodeSaid): the ones that say what to do, in Turkish; the rest as it wrote them.
  {
    pattern: /^OpenCode: (?:This|Your) API key has expired\b/,
    say: () => 'OpenCode: bu API anahtarının süresi dolmuş. opencode.ai\'de (OpenCode Console) yeni bir API anahtarı oluştur ve onu gir; yeniden giriş yapmak eski anahtarı yenilemez.',
  },
  { pattern: /^OpenCode: (?:Verify your API key is correct|Invalid API key)\b/i, say: () => 'OpenCode: API anahtarı geçersiz. Sağlayıcının sitesindeki anahtarı yeniden kopyalayıp gir.' },
  // opencode.ai's answer to a key it does not know: a made-up key gets the same one (2 November).
  {
    pattern: /^OpenCode: (?:Upstream request failed: )?Invalid credential\b/i,
    say: () => 'OpenCode: opencode.ai bu anahtarı tanımadı. opencode.ai\'de OpenCode Go aboneliğinin olduğu çalışma alanında yeni bir API anahtarı oluştur, tamamını kopyalayıp Yapay zeka araçları › OpenCode › API anahtarı\'na yapıştır.',
  },
  { pattern: /^OpenCode: Insufficient balance\b/, say: () => 'OpenCode: hesapta yeterli bakiye yok. Sağlayıcının sitesinde bakiye ya da aboneliği kontrol et.' },
  { pattern: /^OpenCode: (.+)$/, say: ([said]) => `OpenCode diyor ki: ${said}` },
  { pattern: /^The chosen model's provider \((.+)\) is not signed in\.$/, say: ([provider]) => `Seçili modelin sağlayıcısına (${provider}) giriş yapılmamış.` },
  // electron/services/toolPackages.ts: OpenCode, Codex, Gemini CLI and Qwen Code installed by Cortex
  { pattern: /^The download did not start: check the internet connection and try again\.$/, say: () => 'İndirme başlamadı: internet bağlantını denetleyip yeniden dene.' },
  { pattern: /^The download did not finish: check the internet connection and try again\.$/, say: () => 'İndirme bitmedi: internet bağlantını denetleyip yeniden dene.' },
  { pattern: /^The download stalled: nothing came for a while\. Check the internet connection and try again\.$/, say: () => 'İndirme takıldı: bir süredir veri gelmiyor; internet bağlantını denetleyip yeniden dene.' },
  { pattern: /^The package was not found \((.+)\)\. Try again later\.$/, say: ([status]) => `Paket bulunamadı (${status}). Biraz sonra yeniden dene.` },
  { pattern: /^The package was not found\. Try again later\.$/, say: () => 'Paket bulunamadı. Biraz sonra yeniden dene.' },
  { pattern: /^The download was not the package its maker published \(its SHA-512 differs\)\. Nothing was installed; try again\.$/, say: () => 'İnen dosya, aracı yapanın yayımladığı paket değil (SHA-512 tutmuyor). Hiçbir şey kurulmadı; yeniden dene.' },
  { pattern: /^The package has no program in it\. Nothing was installed\.$/, say: () => 'Pakette program yok. Hiçbir şey kurulmadı.' },
  { pattern: /^The package names a file outside its folder\. Nothing was installed\.$/, say: () => 'Paket kendi klasörünün dışına dosya yazmak istiyor. Hiçbir şey kurulmadı.' },
  { pattern: /^The package is not one Cortex can open\.$/, say: () => 'Cortex bu paketi açamıyor.' },
  { pattern: /^The tool could not be put in place: close it where it is open, then try again\.$/, say: () => 'Araç yerine konamadı: açık olduğu yerde kapatıp yeniden dene.' },
  {
    pattern: /^The tool could not be put in place: another program \(an antivirus, perhaps\) is holding its new files\. Try again in a moment\.$/,
    say: () => 'Araç yerine konamadı: yeni dosyalarını başka bir program (belki antivirüs) tutuyor; birazdan yeniden dene.',
  },
  { pattern: /^This tool keeps its keys in its own sign-in\.$/, say: () => 'Bu araç anahtarlarını kendi girişinde saklar.' },
  { pattern: /^That is not a key\.$/, say: () => 'Bu bir anahtar değil.' },
  { pattern: /^Codex did not take the key\.$/, say: () => 'Codex anahtarı kabul etmedi.' },
  { pattern: /^This tool does not take a key here\.$/, say: () => 'Bu araç burada anahtar almıyor.' },
  { pattern: /^That is not an address\.$/, say: () => 'Bu bir adres değil.' },
  { pattern: /^This computer offers no safe place to keep a key\.$/, say: () => 'Bu bilgisayarda anahtarı saklayacak güvenli bir yer yok.' },
  {
    pattern: /^The kept keys could not be read just now, so nothing was written over them\. Try again in a moment\.$/,
    say: () => 'Saklanan anahtarlar şu an okunamadı; üzerlerine hiçbir şey yazılmadı. Birazdan yeniden dene.',
  },

  // electron/services/chat.ts: the chats
  { pattern: /^Choose the vault first\.$/, say: () => 'Önce kasayı seç.' },
  { pattern: /^Not a chat\.$/, say: () => 'Bu bir sohbet değil.' },
  { pattern: /^That chat is gone\.$/, say: () => 'Bu sohbet artık yok.' },
  { pattern: /^An empty message is not sent\.$/, say: () => 'Boş mesaj gönderilmez.' },
  { pattern: /^This tool does not take attachments\.$/, say: () => 'Bu araç ek almıyor.' },
  { pattern: /^That file could not be read\.$/, say: () => 'Dosya okunamadı.' },
  { pattern: /^That file is too large \(at most 20 MB\)\.$/, say: () => 'Bu dosya çok büyük (en çok 20 MB).' },
  { pattern: /^That file is empty\.$/, say: () => 'Dosya boş.' },
  { pattern: /^At most ten files go with one message\.$/, say: () => 'Bir mesajla en çok on dosya gider.' },
  { pattern: /^That attachment is not one of the chat’s\.$/, say: () => 'Bu ek sohbetin değil.' },
  { pattern: /^An attached file was not found; add it again\.$/, say: () => 'Eklenen dosya bulunamadı; yeniden ekle.' },
  // The browser beside the chat (electron/services/browserPanel.ts).
  { pattern: /^The browser is not open\.$/, say: () => 'Tarayıcı açık değil.' },
  { pattern: /^That is not a web address\.$/, say: () => 'Bu bir web adresi değil.' },
  { pattern: /^No page is open in the browser\.$/, say: () => 'Tarayıcıda açık bir sayfa yok.' },
  { pattern: /^The page could not be read\.$/, say: () => 'Sayfa okunamadı.' },
  { pattern: /^That page was not kept; add it again\.$/, say: () => 'O sayfa tutulmadı; yeniden ekle.' },
  { pattern: /^This tool may go on unasked once a page is added\.$/, say: () => 'Bu araç, sayfa eklendikten sonra adımlarını sormadan sürdürebilir.' },
  { pattern: /^The browser page was not made in its own session\.$/, say: () => 'Tarayıcı sayfası kendi oturumunda açılamadı.' },
  { pattern: /^That message is too long to send\.$/, say: () => 'Bu mesaj gönderilemeyecek kadar uzun.' },
  { pattern: /^A meeting is being written down: finish it first\.$/, say: () => 'Bir toplantı yazıya dökülüyor: önce onu bitir.' },
  { pattern: /^A voice call is going on: end it first\.$/, say: () => 'Sesli sohbet sürüyor: önce onu bitir.' },
  { pattern: /^Trying the voice needs voice typing set up first \(Settings → Voice typing\)\.$/, say: () => 'Sesi denemek için önce sesle yazmayı kur (Ayarlar → Sesle yazma).' },
  { pattern: /^A voice call needs voice typing set up first \(Settings → Voice typing\)\.$/, say: () => 'Sesli sohbet için önce sesle yazmayı kur (Ayarlar → Sesle yazma).' },
  { pattern: /^Not a CLI the chat knows\.$/, say: () => 'Bu, sohbetin tanıdığı bir yapay zeka aracı değil.' },
  { pattern: /^That chat was held in another vault\.$/, say: () => 'Bu sohbet başka bir kasada tutuluyordu.' },
  { pattern: /^Wait for the answer, or stop it, before writing again\.$/, say: () => 'Yeniden yazmadan önce cevabı bekle ya da durdur.' },
  { pattern: /^Not a setting\.$/, say: () => 'Bu bir ayar değil.' },
  { pattern: /^Not a choice this chat offers\.$/, say: () => 'Bu, sohbetin sunduğu bir seçenek değil.' },
  { pattern: /^Wait for the answer to end before changing this\.$/, say: () => 'Bunu değiştirmeden önce cevabın bitmesini bekle.' },
  { pattern: /^This chat holds a web page’s content: it asks before each step\.$/, say: () => 'Bu sohbete web sayfası içeriği eklendi: her adımdan önce sorar, bu mod seçilemez.' },
  { pattern: /^A chat needs a name\.$/, say: () => 'Sohbetin bir adı olmalı.' },

  // electron/services/vault.ts: choosing the vault
  { pattern: /^No folder could be made for the vault in Documents\. Choose one\.$/, say: () => 'Belgeler içinde kasa için klasör açılamadı. Bir klasör seç.' },
  {
    pattern: /^Cortex could not make a folder for the vault in Documents: Windows did not allow it \(the folder may be protected\)\. Choose another folder\.$/,
    say: () => 'Cortex, Belgeler içinde kasa için klasör açamadı: Windows izin vermedi (klasör korumalı olabilir); Kasayı seç ile başka bir klasör seç.',
  },
  { pattern: /^([\s\S]+?) cannot be the vault: the app keeps its own files in or around it\. Choose the folder your notes are in\.$/, say: ([name]) => `${name} kasa olamaz: uygulama kendi dosyalarını onun içinde ya da çevresinde tutuyor. Notlarının durduğu klasörü seç.` },
  { pattern: /^The vault ([\s\S]+?) leads elsewhere through a link now\. Choose it again\.$/, say: ([name]) => `${name} kasası artık bir bağlantı üzerinden başka bir yere çıkıyor. Onu yeniden seç.` },
  { pattern: /^([\s\S]+?) leads elsewhere through a link\. Choose the folder itself\.$/, say: ([name]) => `${name} bir bağlantı üzerinden başka bir yere çıkıyor. Klasörün kendisini seç.` },
  { pattern: /^([\s\S]+?) cannot be opened: Cortex cannot reach it\. Choose another folder\.$/, say: ([name]) => `${name} açılamadı: Cortex bu klasöre erişemiyor. Başka bir klasör seç.` },
  { pattern: /^Cortex cannot write in ([\s\S]+?): your notes are kept there\. Choose a folder you can write in\.$/, say: ([name]) => `Cortex ${name} klasörüne yazamıyor; notların orada tutulur. Yazabildiğin bir klasör seç.` },
  { pattern: /^Not a folder: ([\s\S]*)$/, say: ([name]) => `Klasör değil: ${name}` },

  // electron/services/vaultNotes.ts: the notes screen
  { pattern: /^Not a path inside the vault\.$/, say: () => 'Bu, kasanın içinde bir yol değil.' },
  { pattern: /^Not a path the notes screen reads: ([\s\S]*)$/, say: ([path]) => `Not ekranının okuduğu bir yol değil: ${path}` },
  { pattern: /^The vault ([\s\S]+?) is not where it was any more\.$/, say: ([name]) => `${name} kasası artık olduğu yerde değil.` },
  { pattern: /^Not in the vault: ([\s\S]*)$/, say: ([path]) => `Kasada değil: ${path}` },
  { pattern: /^Reached through a link: ([\s\S]*)$/, say: ([path]) => `Bir bağlantı üzerinden ulaşılıyor: ${path}` },
  { pattern: /^Not a note: ([\s\S]*)$/, say: ([path]) => `Not değil: ${path}` },
  { pattern: /^A note is read as a note: ([\s\S]*)$/, say: ([path]) => `Bu bir not, not olarak açılır: ${path}` },
  { pattern: /^Not a file: ([\s\S]*)$/, say: ([path]) => `Dosya değil: ${path}` },
  { pattern: /^A note is saved as text, over the version that was read\.$/, say: () => 'Not, okunan sürümün üzerine metin olarak kaydedilir.' },
  { pattern: /^The note is larger than a note the screen keeps\.$/, say: () => 'Bu not, ekranın kaydedebileceğinden büyük.' },
  { pattern: /^([\s\S]+?) is not UTF-8 text, and saving it here would change bytes the person did not touch\.$/, say: ([path]) => `${path} UTF-8 metin değil; burada kaydetmek dokunmadığın baytları da değiştirir.` },
  { pattern: /^Cortex keeps ([\s\S]+?) itself: it is read here and not written\.$/, say: ([path]) => `Cortex bunu kendisi tutuyor, burada okunur ama yazılmaz: ${path}` },
  { pattern: /^Cortex keeps ([\s\S]+?) itself: it is not ([\s\S]+?) from here\.$/, say: ([path, what]) => `Cortex bunu kendisi tutuyor, buradan ${notDone(what)}: ${path}` },
  { pattern: /^([\s\S]+?) holds notes Cortex keeps \(([\s\S]+?)\): it is not ([\s\S]+?) from here\.$/, say: ([path, kept, what]) => `Bu klasörde Cortex’in tuttuğu notlar var (${kept}), buradan ${notDone(what)}: ${path}` },
  { pattern: /^A note needs a name\.$/, say: () => 'Notun bir adı olmalı.' },
  { pattern: /^A folder needs a name\.$/, say: () => 'Klasörün bir adı olmalı.' },
  { pattern: /^A new name is needed\.$/, say: () => 'Yeni bir ad gerekli.' },
  { pattern: /^Not a name a note can have \(([^)]*)\): ([\s\S]*)$/, say: ([problem, name]) => `Bir not bu adı alamaz${why(problem)}: ${name}` },
  { pattern: /^Not a name a folder can have \(([^)]*)\): ([\s\S]*)$/, say: ([problem, name]) => `Bir klasör bu adı alamaz${why(problem)}: ${name}` },
  { pattern: /^Not a name it can have \(([^)]*)\): ([\s\S]*)$/, say: ([problem, name]) => `Bu ad verilemez${why(problem)}: ${name}` },
  { pattern: /^A note named ([\s\S]+?) is already in ([\s\S]+)\.$/, say: ([name, folder]) => `${placed(folder)} ${name} adında bir not zaten var.` },
  { pattern: /^([\s\S]+?) could not be written: the system did not let Cortex write it\.$/, say: ([name]) => `${name} yazılamadı: sistem Cortex'in ona yazmasına izin vermedi.` },
  { pattern: /^Something named ([\s\S]+?) is already in ([\s\S]+)\.$/, say: ([name, folder]) => `${placed(folder)} ${name} adında bir şey zaten var.` },
  { pattern: /^No free name for a new note was found\.$/, say: () => 'Yeni not için boş bir ad bulunamadı.' },
  { pattern: /^No free name for ([\s\S]+?) was found\.$/, say: ([name]) => `${name} için boş bir ad bulunamadı.` },
  { pattern: /^The vault itself is not moved from here\.$/, say: () => 'Kasanın kendisi buradan taşınmaz.' },
  { pattern: /^The vault itself is not put in the bin from here\.$/, say: () => 'Kasanın kendisi buradan çöpe taşınmaz.' },
  { pattern: /^A folder cannot go inside itself: ([\s\S]*)$/, say: ([path]) => `Bir klasör kendi içine taşınamaz: ${path}` },
  { pattern: /^([\s\S]+?) in the vault is not a folder Cortex can keep its bin in\.$/, say: ([name]) => `Kasadaki ${name}, Cortex’in çöp kutusunu tutabileceği bir klasör değil.` },
  { pattern: /^Not something in the bin\.$/, say: () => 'Çöp kutusunda böyle bir şey yok.' },
  { pattern: /^([\s\S]+?) is not in the bin any more\.$/, say: ([name]) => `${name} artık çöp kutusunda değil.` },
  { pattern: /^([\s\S]+?) is not a folder any more\.$/, say: ([path]) => `${path} artık bir klasör değil.` },
  // The projects (services/projects.ts).
  { pattern: /^Choose a vault to see its projects\.$/, say: () => 'Önce bir kasa seç.' },
  { pattern: /^The vault's Cortex is an earlier version: update it in Settings → Cortex\.$/, say: () => 'Kasandaki Cortex önceki bir sürüm: Ayarlar → Cortex bölümünden güncelle.' },
  { pattern: /^Another vault was opened meanwhile\.$/, say: () => 'Bu sırada başka bir kasa açıldı.' },
  { pattern: /^That project is no longer there\.$/, say: () => 'Bu proje artık yok.' },
  { pattern: /^The project could not be read\.$/, say: () => 'Proje okunamadı.' },
  { pattern: /^No project folder was named\.$/, say: () => 'Klasör yok.' },
  { pattern: /^Not a status a project can have\.$/, say: () => 'Bilinmeyen durum.' },
  { pattern: /^This project has no folder on this computer\.$/, say: () => 'Bu projenin bu bilgisayarda klasörü yok.' },
  { pattern: /^Choose who should write it\.$/, say: () => 'Kimin yazacağını seç.' },
  { pattern: /^The draft was given up\.$/, say: () => 'Taslaktan vazgeçildi.' },
  { pattern: /^The plan is empty\.$/, say: () => 'Yol haritası boş.' },
  { pattern: /^That built file is no longer there\.$/, say: () => 'Bu dosya artık yerinde değil.' },
  { pattern: /^The project's folder is no longer there\.$/, say: () => 'Projenin klasörü artık yerinde değil.' },
  { pattern: /^The roadmap is no longer there\.$/, say: () => 'Yol haritası artık yerinde değil.' },
  { pattern: /^That file is no longer on offer\.$/, say: () => 'Bu sürüm artık listede değil. Projeyi yeniden aç.' },
  { pattern: /^Another program is being downloaded\.$/, say: () => 'Başka bir program indiriliyor; o bitince yeniden dene.' },
  { pattern: /^It could not be downloaded: check the internet connection\.$/, say: () => 'İndirilemedi: internet bağlantını kontrol et.' },
  { pattern: /^What was downloaded is not the file GitHub has\. It was not opened\.$/, say: () => 'İnen dosya GitHub’dakiyle aynı değil. Açılmadı.' },
  { pattern: /^The downloaded file could not be written\.$/, say: () => 'İnen dosya yazılamadı. Diskte yer var mı bak.' },
  { pattern: /^The installer could not be opened\.$/, say: () => 'Kurulum açılamadı.' },
  { pattern: /^Opened in Obsidian or shown in its folder, nothing else\.$/, say: () => 'Yalnız Obsidian’da açılır ya da klasöründe gösterilir.' },
];

/** The Turkish of a sentence the main process said; a sentence it does not know, as it came. */
export function turkishOf(message: string): string {
  for (const rule of RULES) {
    const found = message.match(rule.pattern);
    if (found) return rule.say(found.slice(1));
  }
  return message;
}
