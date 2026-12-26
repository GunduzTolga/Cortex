# Projeler ve yol haritası

İstek: projelerin ilerlemesi, bilgileri ve son exe/APK tek yerde görünsün; her projede aynı biçimde bir plan dosyası
olsun, Claude onu her projede kullansın, Cortex okuyup yüzde çıkarsın; bulunan yanlış ve mantıksızlıklar kaydedilsin.

## Kararlar

1. **Plan repoda durur:** proje kökünde `YOL-HARITASI.md` (var olan `ROADMAP.md` de okunur). Koda en yakın yer orası;
   bulut oturumu da görür, bilgisayardaki kopyası özel repoda GitHub izni istemeden okunur.
2. **Yüzde yalnız sayımdır:** aşamalardaki `- [ ]` satırları. Alt adımlar üst satırla gösterilir, sayılmaz. `Sonra`,
   `Bulunan sorunlar` ve `Yapmayacaklarımız` yüzdeye girmez: her fikir sayılırsa proje hiç bitmez.
   Efor tahmini yok; ekranda yüzdenin yanında hep `14/18` yazar. Yeni madde eklenince yüzdenin düşmesi doğrudur.
3. **Ayrı hata günlüğü yok.** Uzayan ders dosyaları okunmuyor. Sorun, plandaki `Bulunan sorunlar` altında tek satırdır ve
   kapanırken önlemi yazılır (`→ önlem: …`). Aynı tür sorun ikinci kez çıkarsa önlem test ya da denetim olur. Önlemsiz
   kapanan satırları okuyucu sayıp söyler.
4. **Güncel kalması kurala bırakılmaz.** Kimsenin güncellemediği plan yanıltır. Üç şey bunu tutar: kural (işaret, işle aynı
   commit'te), projede açılan oturuma verilen tek satır (yüzde, sıradaki iş), ve plan 10 commit'tir değişmediyse uyarı.
5. **Kasadaki görevlerle çakışmaz:** projenin planı yol haritasında; birini bekleyen ya da tarihli iş kasadaki görevde. Aynı
   iş ikisine birden yazılmaz.
6. **Herkese açık repoda** plan ve sorunlar da herkese açıktır; güvenlik açığı oraya yazılmaz.

## Motor

- `beyin_v3_yolharitasi.py`, `beyin.py yol-haritasi`: `oku` (varsayılan), `kur` (var olanın üzerine yazmaz),
  `kural ac|kapat|durum`. Kural `~/.claude/CLAUDE.md`'ye (bütün projeler), Codex için `~/.codex/AGENTS.md`'ye ya da `--klasor`
  ile tek projeye yazılır. Yalnız iki işaretimizin arasına dokunur.
- Köprü (`beyin_v3_bridge.py`): açılışta planın tek satırı; talimatların bütçesine sığmazsa satır düşer, talimat değil.
- Dosya başkasının reposundan gelebilir: metni veridir, yerine konmuş bağlantı izlenmez, git reponun kancaları kapalı sorulur.

## Projeler ekranı, ilk sürüm

- Kaynaklar: kasadaki proje notları ve görevler; kişinin seçtiği proje klasörleri (plan, son commit, derleme çıktıları);
  herkese açık repoların yayınları. Özel repoların yayınları yalnız okuyan ayrı bir GitHub izni ister, sonraki adım.
- Pano, sprint, Gantt yok. Ekran kendini dolduran bilgiden kurulur; kişiden tek istenen durumdur (sürüyor, bekliyor, bitti).

Bakılanlar: Linear ve Plane (proje sağlığı, kısa durum yazısı), Backstage (yayın ve derleme kartları), Obtainium (yayındaki
doğru APK'yı adından seçmek). Kod alınmadı.
