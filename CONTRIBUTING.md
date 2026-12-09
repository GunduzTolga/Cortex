# Katkı

Cortex iki parçadır: kasaya kurulan hafıza motoru (Python, yalnız standart kütüphane) ve masaüstü
uygulaması (Electron, React, TypeScript). Değişiklik yapmadan önce ilgili bölümün testlerini koşun.

## Motor

```text
python scripts/run_v3_tests.py          # çevrimdışı sözleşme testleri
python scripts/evaluate_v3.py           # dondurulmuş arama kapıları
```

Motor Python 3.11+ ile çalışır ve hiçbir pip paketi içe almaz; yeni bağımlılık eklemeyin.

## Masaüstü uygulaması

```text
cd desktop
npm ci
npm run typecheck
npm test
npm run e2e                             # gizli pencerede uçtan uca
```

## Beklentiler

- Kasa dosyalarına dokunan her kural testle tutulur: yol sınırı, çakışmada üstüne yazmama, sır
  maskesi, `.trash` ile silme. Bu kuralları değiştiren bir davranış değişikliği testsiz gelmez.
- Kullanıcıya görünen metinler Türkçe; uygulama arayüzünde Türkçe ve İngilizce (`src/i18n/`).
- Satır sonu LF'dir (`.gitattributes`, `.editorconfig`); girinti Python'da 4, TypeScript ve
  YAML/JSON'da 2 boşluktur.
- Sürüm değişikliği `VERSION`, `desktop/package.json` ve `docs/v3/releases/<sürüm>.md` birlikte
  güncellenir; CI üçünün uyumunu denetler. Motor dosyaları değiştiyse sürüm, yayımlanmış son
  sürümden yukarıda olmalıdır; `release.yml` bunu da denetler.
- İş akışlarındaki her `uses:` bir işleme (SHA) sabitlenir, yanına `# vN` yorumu yazılır;
  `actions-pinned.yml` etikete bağlı eylem bırakmaz. Dependabot bu sabitlemeleri günceller.

## Marka

Kod MIT lisanslıdır; **Cortex** ve **Pyn** adları ile logo dosyaları lisansın dışındadır
([MARKA.md](MARKA.md)). Değiştirilmiş bir sürümü kendi adınız ve kendi görsellerinizle yayınlayın.
