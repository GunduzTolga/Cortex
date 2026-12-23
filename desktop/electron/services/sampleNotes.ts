/**
 * What the sample vault holds (services/sampleVault.ts): a small coffee brand opening its second shop, invented for
 * showing Cortex to somebody without one's own notes on the screen. Nobody and no company in it is real. Dates are
 * counted from the day it is opened, so something is always late, due today and coming up.
 */

export type SampleNotes = Record<string, string>;

const P = '🏰 300-Projects';
const K = '🧠 500-Knowledge';

const iso = (today: Date, days: number) => {
  const at = new Date(today.getFullYear(), today.getMonth(), today.getDate() + days);
  return `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, '0')}-${String(at.getDate()).padStart(2, '0')}`;
};
const said = (today: Date, days: number, language: 'tr' | 'en') =>
  new Date(today.getFullYear(), today.getMonth(), today.getDate() + days).toLocaleDateString(language === 'en' ? 'en-GB' : 'tr-TR', { day: 'numeric', month: 'long' });

const task = (title: string, status: string, due: string, next: string, body: string) => `---
kind: task
title: ${title}
status: ${status}
due: ${due}
next_action: ${next}
---
# ${title}

${body}
`;

function turkish(today: Date): SampleNotes {
  const d = (n: number) => iso(today, n);
  const g = (n: number) => said(today, n, 'tr');
  const project = `${P}/Alsancak şubesi`;
  return {
    [`${project}/Alsancak şubesi.md`]: `---
tags: [proje, şube]
status: active
hedef: ${d(24)}
---
# Alsancak şubesi

Nar Kahve'nin ikinci dükkânı. Hedef: ${g(24)} açılış.

## Durum

- [x] Kira sözleşmesi imzalandı: [[Kira görüşmesi]]
- [x] İç mimar seçildi: [[Selin Koç]]
- [ ] Ruhsat başvurusu: [[Belediye ruhsatı]]
- [ ] Espresso makinesi: [[Makine kararı]]
- [ ] Açılış ekibi: [[İşe alım notları]]
- [ ] Duyuru: [[Açılış kampanyası]]

> [!warning] En büyük risk
> Ruhsat gecikirse açılış iki hafta kayar. Elektrik proje onayı ${g(-3)} gününden beri bekliyor.
`,
    [`${project}/Kira görüşmesi.md`]: `# Kira görüşmesi

- 85 metrekare, aylık 68 bin lira, beş yıllık. İlk iki ay kirasız: tadilat için istedik, kabul ettiler.
- Tente ve tabela izni sözleşmeye yazıldı.
- Mülk sahibi Nesrin Hanım; aramak yerine mesaj yazılmasını istiyor.
`,
    [`${project}/Belediye ruhsatı.md`]: `---
tags: [resmi]
---
# Belediye ruhsatı

- Dosya numarası 4471, takip eden: Defne.
- Eksik belge: itfaiye raporu. Keşif ${g(2)} saat 11.00.
- Baca uzunluğu 6 metreden kısa olursa reddediliyor; [[Selin Koç]] projeyi buna göre değiştirdi.
`,
    [`${project}/Makine kararı.md`]: `---
tags: [karar]
---
# Makine kararı

İki seçenek vardı:

| | Lorenza 2 grup | Torino 3 grup |
| --- | --- | --- |
| Fiyat | 410 bin | 575 bin |
| Servis | İzmir'de | İstanbul'dan |
| Saatte fincan | 120 | 200 |

**Karar:** Lorenza. Sabah yoğunluğu 90 fincanı geçmiyor, servisin aynı gün gelmesi daha önemli.
Bakım: [[Espresso makinesi bakımı]]
`,
    [`${project}/Açılış kampanyası.md`]: `---
tags: [pazarlama]
---
# Açılış kampanyası

- İlk 100 kişiye bez çanta. Kupon yok: [[Fiyat politikası]]
- Mahalledeki üç kitapçıyla ortak raf.
- Fotoğraflar ${g(10)} çekilecek, metinleri [[Defne Aras]] yazıyor.
- Ölçü: ikinci kez gelenlerin sayısı, ilk gün cirosu değil.
`,
    [`${project}/İşe alım notları.md`]: `---
tags: [ekip]
---
# İşe alım notları

Dört kişilik ekip: iki barista, bir vardiya sorumlusu, bir mutfak.

- **Ece:** üçüncü dalga tecrübesi var, hafta sonu çalışamıyor.
- **Baran:** hızlı öğreniyor, müşteriyle arası çok iyi. Deneme günü ${g(1)}.
- Adaya önce kahve yaptır, sonra konuş; kâğıt üstündeki tecrübe iki kez yanılttı.
`,
    [`${P}/Toptan satış/Toptan satış.md`]: `---
tags: [proje, satış]
status: active
---
# Toptan satış

Kafelere ve ofislere çekirdek. Şu an 14 müşteri, ayda 380 kilo.

- En büyük alıcı Mavi Ofis, ayda 90 kilo. Ödemesi 20 gün gecikti: [[Mavi Ofis]]
- Yeni hedef: oteller. İlk görüşme [[Otel görüşmesi]]
- Kavurma kapasitesi haftada 120 kilo; üç yeni müşteri daha sınırı zorlar.
`,
    [`${P}/Toptan satış/Mavi Ofis.md`]: `# Mavi Ofis

- Muhatap: satın almadan Okan Bey. Fatura her ayın beşinde.
- ${g(-20)} vadeli 63 bin lira ödenmedi. Muhasebe değişmiş, evrak yeni kişiye gidecek.
- Kahveyi koyu kavrulmuş seviyorlar; numunede Kolombiya'yı ekşi buldular.
`,
    [`${P}/Toptan satış/Otel görüşmesi.md`]: `# Otel görüşmesi

Körfez Otel, 140 oda. Kahvaltıda filtre, barda espresso istiyorlar.

- Personel eğitimi vermezsek anlaşma olmaz dediler.
- Rakip kilosunu 40 lira ucuza veriyor ama makine getirmiyor.
- ${g(6)} tadım yapılacak: Brezilya ve Etiyopya.
`,
    [`${K}/Fiyat politikası.md`]: `---
tags: [karar]
---
# Fiyat politikası

- İndirim yapmıyoruz; sadık müşteriye ikram ediyoruz. Kampanyayla gelen müşterinin yüzde 8'i geri döndü.
- Fiyat yılda iki kez değişir: Şubat ve Eylül.
- Filtre kahve 95, latte 125 lira. Alsancak'ta da aynı olacak.
`,
    [`${K}/Espresso makinesi bakımı.md`]: `---
tags: [işletme]
---
# Espresso makinesi bakımı

- Her akşam grup başlıkları kör filtreyle yıkanır.
- Conta altı ayda bir değişir; son değişim ${g(-160)}.
- Basınç 9 barın altına düşerse önce su filtresine bak. Düzelmezse servis: Tamer Usta, aynı gün geliyor.
`,
    [`${K}/Kavurma profilleri.md`]: `---
tags: [üretim]
---
# Kavurma profilleri

| Çekirdek | Süre | Bitiş | Not |
| --- | --- | --- | --- |
| Etiyopya Sidama | 9.40 | 204 °C | çiçeksi, filtre için |
| Brezilya Cerrado | 11.10 | 214 °C | fındık, espresso tabanı |
| Kolombiya Huila | 10.20 | 209 °C | dengeli |

Nemli havada süreye 20 saniye ekle. Kavurma defterini [[Kerem Uslu]] tutuyor.
`,
    [`${K}/Müşteri neden gidiyor.md`]: `---
tags: [araştırma]
---
# Müşteri neden gidiyor

40 kişiyle konuştuk.

- 17 kişi: sabah sıra uzun.
- 9 kişi: oturacak priz yok.
- Yalnız 3 kişi fiyatı söyledi.

Sonuç: önce telefondan sipariş, sonra yeni masa. [[Alsancak şubesi]] planına 12 priz eklendi.
`,
    [`${K}/Gıda güvenliği denetimi.md`]: `# Gıda güvenliği denetimi

Yılda iki kez habersiz gelirler. Bakılanlar: dolap sıcaklık çizelgesi, personelin hijyen belgesi, son kullanma etiketleri.
Geçen denetimde tek uyarı süt dolabı içindi: 4 derecenin üstündeydi.
`,
    [`notes/kisiler/Defne Aras.md`]: `---
kind: person
---
# Defne Aras

İşletme müdürü. Uzun e-posta okumaz, üç madde yaz. Salı günleri uzaktan çalışır.
`,
    [`notes/kisiler/Kerem Uslu.md`]: `---
kind: person
---
# Kerem Uslu

Kavurma ustası. Yeni çekirdeği kendisi tatmadan aldırma. ${g(12)} izne çıkıyor, yerine Baran bakacak.
`,
    [`notes/kisiler/Selin Koç.md`]: `---
kind: person
---
# Selin Koç

İç mimar. Karar istediğinde iki seçenek götür, üçüncüsü konuşmayı uzatıyor. Çizimler ortak klasörde.
`,
    [`${P}/Toplantılar/Haftalık toplantı ${d(-2)}.md`]: `---
tags: [toplantı]
---
# Haftalık toplantı ${d(-2)}

Katılanlar: [[Defne Aras]], [[Kerem Uslu]], [[Selin Koç]]

**Kararlar**

- Açılış tarihi değişmiyor; ruhsat ${g(8)} gününe kadar çıkmazsa yeniden bakılacak.
- Latte fiyatı bu dönem sabit kalıyor. Süt zammını biz karşılayacağız.
- Kart puan sistemi yerine deftere imza: ucuz ve sıcak.

**Kim ne yapacak**

- Defne: itfaiye keşfi
- Kerem: Alsancak için espresso karışımı, ${g(5)}
- Selin: tabela ölçüleri
`,
    'tasks/mavi-ofis-odeme.md': task('Mavi Ofis ödemesini iste', 'next', d(-4), 'Okan Bey yerine yeni muhasebeciyi ara', '63 bin lira, 20 gün gecikti. [[Mavi Ofis]]'),
    'tasks/itfaiye-kesfi.md': task('İtfaiye keşfi için baca ölçüsünü gönder', 'next', d(0), 'Selin çizimi dışa aktarsın', '[[Belediye ruhsatı]]'),
    'tasks/tabela-onayi.md': task('Tabela rengini onayla', 'next', d(1), 'İki örneği gün ışığında karşılaştır', '[[Selin Koç]] iki renk gönderdi.'),
    'tasks/espresso-karisimi.md': task('Alsancak espresso karışımını tat', 'next', d(3), 'Kerem üç örnek hazırlasın', '[[Kavurma profilleri]]'),
    'tasks/otel-tadimi.md': task('Körfez Otel tadımını hazırla', 'waiting', d(6), 'Otelden saat bekleniyor', '[[Otel görüşmesi]]'),
    '🔮 850-Companion/Last-Session.md': `# Son oturum

## ${d(-1)} 17:40 · Alsancak açılış planı · ornek01a

- Makine kararı verildi: Lorenza. Gerekçesi [[Makine kararı]] notunda.
- Açık kalan: ruhsat için itfaiye raporu, Mavi Ofis'in gecikmiş ödemesi.
- Sıradaki: açılış kampanyasının metinleri.
`,
    '🔮 850-Companion/Threads.md': `# Açık konular

- **Alsancak ruhsatı:** itfaiye keşfi ${g(2)}. Gecikirse açılış kayar.
- **Mavi Ofis ödemesi:** 20 gün gecikti, muhatap değişti.
- **Toptan kapasite:** oteller gelirse kavurma yetmeyebilir.
`,
  };
}

function english(today: Date): SampleNotes {
  const d = (n: number) => iso(today, n);
  const g = (n: number) => said(today, n, 'en');
  const project = `${P}/Harbour Street shop`;
  return {
    [`${project}/Harbour Street shop.md`]: `---
tags: [project, shop]
status: active
target: ${d(24)}
---
# Harbour Street shop

Nar Coffee's second shop. Target: open on ${g(24)}.

## Where it stands

- [x] Lease signed: [[Lease talks]]
- [x] Interior designer chosen: [[Selin Koç]]
- [ ] Licence application: [[Council licence]]
- [ ] Espresso machine: [[Machine decision]]
- [ ] Opening team: [[Hiring notes]]
- [ ] Announcement: [[Opening campaign]]

> [!warning] The biggest risk
> If the licence is late, the opening slips two weeks. The wiring approval has been waiting since ${g(-3)}.
`,
    [`${project}/Lease talks.md`]: `# Lease talks

- 85 square metres, 68k a month, five years. The first two months are free: we asked for the building work, and they agreed.
- Leave for the awning and the sign is written into the lease.
- The owner is Nesrin, who prefers a message to a call.
`,
    [`${project}/Council licence.md`]: `---
tags: [official]
---
# Council licence

- File number 4471, followed by Defne.
- Missing: the fire report. The visit is on ${g(2)} at 11:00.
- A flue shorter than 6 metres is turned down; [[Selin Koç]] changed the drawing for it.
`,
    [`${project}/Machine decision.md`]: `---
tags: [decision]
---
# Machine decision

| | Lorenza, 2 groups | Torino, 3 groups |
| --- | --- | --- |
| Price | 410k | 575k |
| Service | in town | from another city |
| Cups an hour | 120 | 200 |

**Decision:** Lorenza. The morning rush never passes 90 cups, and same-day service matters more.
Care: [[Espresso machine care]]
`,
    [`${project}/Opening campaign.md`]: `---
tags: [marketing]
---
# Opening campaign

- A cloth bag for the first 100 people. No coupons: [[Pricing policy]]
- A shared shelf with three bookshops nearby.
- Photos on ${g(10)}; [[Defne Aras]] writes the words.
- What we measure: people who come a second time, not the first day's takings.
`,
    [`${project}/Hiring notes.md`]: `---
tags: [team]
---
# Hiring notes

A team of four: two baristas, a shift lead, one for the kitchen.

- **Ece:** speciality coffee experience, cannot work weekends.
- **Baran:** learns fast, wonderful with customers. Trial day ${g(1)}.
- Have them make coffee first, then talk; experience on paper misled us twice.
`,
    [`${P}/Wholesale/Wholesale.md`]: `---
tags: [project, sales]
status: active
---
# Wholesale

Beans for cafés and offices. 14 customers now, 380 kilos a month.

- The largest is Blue Office, 90 kilos a month. Its payment is 20 days late: [[Blue Office]]
- Next: hotels. First talk: [[Hotel meeting]]
- We can roast 120 kilos a week; three more customers would push that.
`,
    [`${P}/Wholesale/Blue Office.md`]: `# Blue Office

- Contact: Okan in purchasing. Invoice on the fifth of each month.
- 63k due on ${g(-20)} is unpaid. Their accountant changed; the papers go to the new one.
- They like it dark; they found the Colombian sour.
`,
    [`${P}/Wholesale/Hotel meeting.md`]: `# Hotel meeting

Bay Hotel, 140 rooms. Filter at breakfast, espresso at the bar.

- No deal unless we train their staff.
- The other bidder is 40 a kilo cheaper but brings no machine.
- Tasting on ${g(6)}: Brazil and Ethiopia.
`,
    [`${K}/Pricing policy.md`]: `---
tags: [decision]
---
# Pricing policy

- We do not discount; we treat regulars. Only 8% of people who came for an offer came back.
- Prices change twice a year: February and September.
- Filter 95, latte 125. The same on Harbour Street.
`,
    [`${K}/Espresso machine care.md`]: `---
tags: [running]
---
# Espresso machine care

- Every evening the group heads are washed with a blind filter.
- Gaskets are changed twice a year; last on ${g(-160)}.
- If pressure drops under 9 bar, look at the water filter first. Still low: call Tamer, who comes the same day.
`,
    [`${K}/Roast profiles.md`]: `---
tags: [production]
---
# Roast profiles

| Bean | Time | End | Note |
| --- | --- | --- | --- |
| Ethiopia Sidama | 9:40 | 204 °C | floral, for filter |
| Brazil Cerrado | 11:10 | 214 °C | nutty, espresso base |
| Colombia Huila | 10:20 | 209 °C | balanced |

In humid weather add 20 seconds. [[Kerem Uslu]] keeps the roasting log.
`,
    [`${K}/Why customers leave.md`]: `---
tags: [research]
---
# Why customers leave

We talked to 40 people.

- 17: the morning queue is long.
- 9: nowhere to plug in.
- Only 3 named the price.

So: ordering by phone first, new tables after. 12 sockets were added to [[Harbour Street shop]].
`,
    [`${K}/Food safety inspection.md`]: `# Food safety inspection

They come twice a year, unannounced. They look at the fridge temperature sheet, staff hygiene papers and use-by labels.
The only remark last time was the milk fridge: it was above 4 degrees.
`,
    [`notes/people/Defne Aras.md`]: `---
kind: person
---
# Defne Aras

Runs operations. Does not read long emails; write three points. Works from home on Tuesdays.
`,
    [`notes/people/Kerem Uslu.md`]: `---
kind: person
---
# Kerem Uslu

Head roaster. Never buy a new bean before Kerem has tasted it. Away from ${g(12)}; Baran covers.
`,
    [`notes/people/Selin Koç.md`]: `---
kind: person
---
# Selin Koç

Interior designer. Bring two options when a decision is needed; a third only makes the talk longer.
`,
    [`${P}/Meetings/Weekly meeting ${d(-2)}.md`]: `---
tags: [meeting]
---
# Weekly meeting ${d(-2)}

With [[Defne Aras]], [[Kerem Uslu]], [[Selin Koç]]

**Decided**

- The opening date stands; looked at again if the licence is not there by ${g(8)}.
- The price of a latte stays for this term. We carry the rise in milk.
- A signed notebook instead of a points card: cheap and warm.

**Who does what**

- Defne: the fire visit
- Kerem: an espresso blend for Harbour Street, ${g(5)}
- Selin: sizes for the sign
`,
    'tasks/blue-office-payment.md': task('Ask Blue Office for its payment', 'next', d(-4), 'Call the new accountant, not Okan', '63k, 20 days late. [[Blue Office]]'),
    'tasks/fire-visit.md': task('Send the flue measurements for the fire visit', 'next', d(0), 'Selin exports the drawing', '[[Council licence]]'),
    'tasks/sign-colour.md': task('Approve the colour of the sign', 'next', d(1), 'Compare both samples in daylight', '[[Selin Koç]] sent two.'),
    'tasks/espresso-blend.md': task('Taste the Harbour Street espresso blend', 'next', d(3), 'Kerem prepares three samples', '[[Roast profiles]]'),
    'tasks/hotel-tasting.md': task('Prepare the Bay Hotel tasting', 'waiting', d(6), 'Waiting for a time from the hotel', '[[Hotel meeting]]'),
    '🔮 850-Companion/Last-Session.md': `# Last session

## ${d(-1)} 17:40 · Harbour Street opening plan · ornek01a

- The machine was decided: Lorenza. Why is in [[Machine decision]].
- Still open: the fire report for the licence, Blue Office's late payment.
- Next: the words for the opening campaign.
`,
    '🔮 850-Companion/Threads.md': `# Open threads

- **Harbour Street licence:** fire visit on ${g(2)}. If it is late, the opening slips.
- **Blue Office payment:** 20 days late, new contact.
- **Wholesale capacity:** if hotels come, roasting may not keep up.
`,
  };
}

export const sampleNotes = (language: 'tr' | 'en', today = new Date()): SampleNotes => (language === 'en' ? english(today) : turkish(today));
