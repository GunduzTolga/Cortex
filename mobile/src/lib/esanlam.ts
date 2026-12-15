/**
 * Words that stand for one another in a person's notes, for the phone's search: the engine's groups
 * (template/.claude/scripts/beyin_v3_esanlam.py), copied as they are. tests/esanlam.test.ts keeps the two lists equal.
 * A question's word also matches the other words of its group, and the group counts as that one word.
 */
export const GROUPS = `
para ücret fiyat tutar bedel maliyet ödeme price cost fee
bütçe budget
maaş salary
kira rent
vergi tax
fatura invoice
avans advance
teklif offer proposal quote
sözleşme kontrat contract
müşteri client customer
toplantı görüşme meeting
teslim deadline
sürüm release version
lansman launch
fiyatlandırma pricing
abonelik subscription
kullanıcı user
hata bug error
çökme crash
oran rate
sunucu server
şifre parola password
eposta email mail
düzenleme refactor
senkronizasyon eşitleme sync
çizim illüstrasyon illustration drawing
ev daire konut home house
tadilat yenileme renovasyon tamirat onarım renovation
spor antrenman egzersiz idman gym workout fitness
muhasebeci muhasebe müşavir accountant
ilaç hap tablet medication pill
doktor hekim doctor
uyku uyumak sleep
alerji allergy
aşı vaccine
doğum birthday
kedi cat
köpek dog
şoför sürücü driver
tez thesis
danışman advisor supervisor
`.trim();
