# Cortex telefon: APK'nın imza anahtarını bu bilgisayarda yapar ve GitHub'a eklemen için sırayla panoya koyar.
# Java gerekmez; Windows'un kendi PowerShell'i (5.1) yeter, PowerShell 7 de olur. Çalıştırmak için PowerShell'de:
#   irm https://raw.githubusercontent.com/GunduzTolga/Cortex/main/mobile/scripts/imza-anahtari.ps1 | iex
#
# Yaptıkları: Belgeler\Cortex-imza\cortex-imza.pfx dosyasını ve rastgele bir parola yapar, GitHub'ın sır sayfasını açar,
# iki sırrın adını ve değerini Enter'a bastıkça panoya kopyalar. Hiçbir yere bir şey göndermez; sayfaya yapıştıran sensin.
# Anahtar zaten varsa yenisini yapmaz: başka bir anahtarla imzalanan APK, telefondakinin üstüne kurulmaz.
# CORTEX_IMZA_KLASORU: Belgeler\Cortex-imza yerine başka bir klasör.

& {
    $ErrorActionPreference = 'Stop'

    if (-not ('System.Security.Cryptography.X509Certificates.CertificateRequest' -as [type])) {
        Write-Host 'Bu Windows çok eski: güncel bir Windows 10 ya da 11 gerekir.' -ForegroundColor Red
        return
    }

    $klasor = $env:CORTEX_IMZA_KLASORU
    if (-not $klasor) { $klasor = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Cortex-imza' }
    $dosya = Join-Path $klasor 'cortex-imza.pfx'

    if (Test-Path -LiteralPath $dosya) {
        Write-Host "Anahtarın zaten var: $dosya" -ForegroundColor Yellow
        Write-Host 'Yenisi yapılmadı. GitHub''a yeniden eklemek için parolasını yaz (parola yöneticinde).'
        $parola = [string](Read-Host 'Parola')
        try {
            $deneme = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($dosya, $parola)
            $deneme.Dispose()
        } catch {
            Write-Host 'Bu parola anahtarı açmıyor. Hiçbir şey değişmedi.' -ForegroundColor Red
            return
        }
    } else {
        # 40 harf ve rakam: 62 karakterden, her biri eşit olasılıkla (248 ve üstü baytlar atılır).
        $harfler = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
        $rastgele = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        $bayt = New-Object byte[] 1
        $parola = ''
        while ($parola.Length -lt 40) {
            $rastgele.GetBytes($bayt)
            if ($bayt[0] -lt 248) { $parola += $harfler[$bayt[0] % 62] }
        }
        $rastgele.Dispose()

        Write-Host 'Anahtar yapılıyor...'
        New-Item -ItemType Directory -Force -Path $klasor | Out-Null
        # .NET'in kendi sınıflarıyla, New-SelfSignedCertificate ile değil: o, sertifika deposunu ve PowerShell'in sürümüne
        # bağlı bir modülü ister. Böylece Windows'un deposunda da kopya kalmaz; anahtarın tek yeri dosyadır.
        $rsa = [System.Security.Cryptography.RSA]::Create(4096)
        $istek = [System.Security.Cryptography.X509Certificates.CertificateRequest]::new('CN=Cortex', $rsa,
            [System.Security.Cryptography.HashAlgorithmName]::SHA256, [System.Security.Cryptography.RSASignaturePadding]::Pkcs1)
        $sertifika = $istek.CreateSelfSigned([DateTimeOffset]::Now.AddDays(-1), [DateTimeOffset]::Now.AddYears(30))
        $icerik = $sertifika.Export([System.Security.Cryptography.X509Certificates.X509ContentType]::Pfx, $parola)
        $sertifika.Dispose()
        $rsa.Dispose()
        # Önce yan dosyaya: yarım kalan bir anahtar, sonraki çalıştırmada var sanılmasın.
        [IO.File]::WriteAllBytes("$dosya.yarim", $icerik)
        Move-Item -LiteralPath "$dosya.yarim" -Destination $dosya
        Write-Host "Anahtar hazır: $dosya" -ForegroundColor Green
        Write-Host ''
        Write-Host 'Parolası (şimdi parola yöneticine kaydet, bir daha gösterilmez):'
        Write-Host "  $parola" -ForegroundColor Cyan
        [void](Read-Host 'Kaydettiysen Enter')
    }

    $sayfa = 'https://github.com/GunduzTolga/Cortex/settings/secrets/actions/new'
    $sirlar = @(
        @('CORTEX_KEYSTORE_BASE64', [Convert]::ToBase64String([IO.File]::ReadAllBytes($dosya))),
        @('CORTEX_KEYSTORE_PASSWORD', $parola)
    )
    $sira = 0
    foreach ($sir in $sirlar) {
        $sira++
        Write-Host ''
        Write-Host "Sır $sira / 2: $($sir[0])" -ForegroundColor Cyan
        Start-Process $sayfa
        Set-Clipboard -Value $sir[0]
        [void](Read-Host "  1. Açılan sayfada Name kutusuna yapıştır (Ctrl+V), sonra buraya dönüp Enter'a bas")
        Set-Clipboard -Value $sir[1]
        [void](Read-Host '  2. Secret kutusuna yapıştır, Add secret''a bas, sonra buraya dönüp Enter''a bas')
    }
    Set-Clipboard -Value ' '

    Write-Host ''
    Write-Host 'Bitti. Bundan sonraki APK''lar bu anahtarla imzalanır ve birbirinin üstüne kurulur.' -ForegroundColor Green
    Write-Host 'Telefondaki uygulamayı son bir kez kaldırman gerekir: o eski anahtarla imzalı.'
    Write-Host "Yedekle: $dosya ve parolası. Kaybolursa yeni anahtar yapılır, uygulama bir kez daha kaldırılıp kurulur."
    Write-Host 'Pano geçmişin açıksa (Win+V) oradaki iki değeri sil.'
}
