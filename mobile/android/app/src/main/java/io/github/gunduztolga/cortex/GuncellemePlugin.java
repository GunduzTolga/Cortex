package io.github.gunduztolga.cortex;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import androidx.core.content.FileProvider;
import androidx.core.content.pm.PackageInfoCompat;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * The app brings itself up to date (src/lib/update.ts asks GitHub and decides; this downloads and hands over). What it
 * may install is held here, not in the web page: only an APK from this repository's own releases, whose bytes are the
 * ones GitHub names, that is this very app, newer than the one installed and signed with the same key. Android asks the
 * person before it installs, and refuses another key's APK by itself; that is checked here first to say so in words.
 */
@CapacitorPlugin(name = "Guncelleme")
public class GuncellemePlugin extends Plugin {

    private static final String RELEASES = "https://github.com/GunduzTolga/Cortex/releases/download/";
    private static final long MOST = 200L * 1024 * 1024;

    private final AtomicBoolean busy = new AtomicBoolean(false);
    /** Checked by the last download; nothing else is ever handed to the installer. */
    private volatile File ready;

    /** What is installed, and whether Android lets this app open an installer. */
    @PluginMethod
    public void state(PluginCall call) {
        try {
            PackageInfo own = getContext().getPackageManager().getPackageInfo(getContext().getPackageName(), 0);
            JSObject answer = new JSObject();
            answer.put("version", own.versionName);
            // A trial build is signed with a key made for that one build: no other APK installs over it.
            answer.put("trial", (getContext().getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0);
            answer.put("allowed", getContext().getPackageManager().canRequestPackageInstalls());
            call.resolve(answer);
        } catch (PackageManager.NameNotFoundException error) {
            call.reject("Kurulu sürüm okunamadı.", "state");
        }
    }

    /** Android's page where the person lets Cortex install its own updates; asked once. */
    @PluginMethod
    public void allow(PluginCall call) {
        try {
            getActivity().startActivity(
                new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getContext().getPackageName()))
            );
            call.resolve();
        } catch (ActivityNotFoundException error) {
            call.reject("Telefonun izin sayfası açılamadı.", "allow");
        }
    }

    @PluginMethod
    public void download(PluginCall call) {
        String url = call.getString("url", "");
        String sha256 = call.getString("sha256", "");
        if (!url.startsWith(RELEASES) || url.contains("..") || !url.endsWith(".apk") || !sha256.matches("[0-9a-f]{64}")) {
            call.reject("Bu dosya Cortex'in yayınından değil.", "source");
            return;
        }
        if (!busy.compareAndSet(false, true)) {
            call.reject("Güncelleme zaten iniyor.", "busy");
            return;
        }
        ready = null;
        // Not Capacitor's execute(): that is one thread for every plugin, and the vault's sync would wait for the download.
        new Thread(() -> {
            File folder = new File(getContext().getCacheDir(), "guncelleme");
            File part = new File(folder, "cortex.apk.part");
            File apk = new File(folder, "cortex.apk");
            try {
                if (!folder.isDirectory() && !folder.mkdirs()) throw new IOException("folder");
                apk.delete();
                String found = fetch(url, part);
                if (!found.equals(sha256)) throw new Refusal("digest", "İnen dosya GitHub'dakiyle aynı değil; yeniden dene.");
                check(part);
                if (!part.renameTo(apk)) throw new IOException("rename");
                ready = apk;
                call.resolve();
            } catch (Refusal refusal) {
                call.reject(refusal.getMessage(), refusal.code);
            } catch (IOException error) {
                call.reject("Güncelleme indirilemedi: internet bağlantını ve boş yeri kontrol et.", "network", error);
            } finally {
                part.delete();
                busy.set(false);
            }
        }, "cortex-guncelleme").start();
    }

    /** Opens Android's installer on what was downloaded; the person confirms there. */
    @PluginMethod
    public void install(PluginCall call) {
        File apk = ready;
        if (apk == null || !apk.isFile()) {
            call.reject("Güncelleme henüz inmedi.", "missing");
            return;
        }
        if (!getContext().getPackageManager().canRequestPackageInstalls()) {
            call.reject("Android, Cortex'in güncelleme kurmasına izin vermiyor.", "permission");
            return;
        }
        Uri uri = FileProvider.getUriForFile(getContext(), getContext().getPackageName() + ".fileprovider", apk);
        Intent open = new Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            getActivity().startActivity(open);
            call.resolve();
        } catch (ActivityNotFoundException error) {
            call.reject("Telefonun kurulum ekranı açılamadı.", "installer");
        }
    }

    /** Downloads into the file and returns its sha256. GitHub sends a release's file on to its own storage. */
    private String fetch(String url, File target) throws IOException, Refusal {
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        connection.setConnectTimeout(20_000);
        connection.setReadTimeout(30_000);
        try {
            if (connection.getResponseCode() != HttpURLConnection.HTTP_OK) throw new IOException("status " + connection.getResponseCode());
            if (!"https".equals(connection.getURL().getProtocol())) throw new Refusal("source", "Bu dosya Cortex'in yayınından değil.");
            long total = connection.getContentLengthLong();
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            long done = 0;
            int told = -1;
            try (InputStream in = connection.getInputStream(); OutputStream out = new FileOutputStream(target)) {
                byte[] buffer = new byte[64 * 1024];
                int read;
                while ((read = in.read(buffer)) != -1) {
                    done += read;
                    if (done > MOST) throw new Refusal("size", "Dosya beklenenden büyük; indirilmedi.");
                    out.write(buffer, 0, read);
                    digest.update(buffer, 0, read);
                    int percent = total > 0 ? (int) (done * 100 / total) : 0;
                    if (percent != told) {
                        told = percent;
                        notifyListeners("progress", new JSObject().put("percent", percent));
                    }
                }
            }
            StringBuilder hex = new StringBuilder();
            for (byte one : digest.digest()) hex.append(Character.forDigit((one >> 4) & 0xf, 16)).append(Character.forDigit(one & 0xf, 16));
            return hex.toString();
        } catch (java.security.NoSuchAlgorithmException error) {
            throw new IOException(error);
        } finally {
            connection.disconnect();
        }
    }

    private void check(File apk) throws Refusal {
        PackageManager packages = getContext().getPackageManager();
        String name = getContext().getPackageName();
        int signatures = Build.VERSION.SDK_INT >= Build.VERSION_CODES.P ? PackageManager.GET_SIGNING_CERTIFICATES : 0;
        PackageInfo own;
        try {
            own = packages.getPackageInfo(name, signatures);
        } catch (PackageManager.NameNotFoundException error) {
            throw new Refusal("state", "Kurulu sürüm okunamadı.");
        }
        PackageInfo next = packages.getPackageArchiveInfo(apk.getPath(), signatures);
        if (next == null || !name.equals(next.packageName)) throw new Refusal("package", "İnen dosya Cortex değil.");
        if (PackageInfoCompat.getLongVersionCode(next) < PackageInfoCompat.getLongVersionCode(own)) {
            throw new Refusal("older", "İnen sürüm telefondakinden eski.");
        }
        // Before Android 9 the archive's signature is not read this way: there Android's own refusal is the answer.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            // None read is no refusal: Android 9 leaves an archive's certificates out for this flag. Android itself never
            // installs an unsigned file, nor one signed with another key, over Cortex.
            Set<Signature> theirs = signers(next);
            if (!theirs.isEmpty() && !theirs.equals(signers(own))) {
                throw new Refusal("key", "Bu kurulum başka bir anahtarla imzalı: yenisi üstüne kurulamaz.");
            }
        }
    }

    @androidx.annotation.RequiresApi(Build.VERSION_CODES.P)
    private static Set<Signature> signers(PackageInfo info) {
        Set<Signature> found = new HashSet<>();
        if (info.signingInfo != null && info.signingInfo.getApkContentsSigners() != null) {
            found.addAll(Arrays.asList(info.signingInfo.getApkContentsSigners()));
        }
        return found;
    }

    /** Why an update was not taken, in the person's words. */
    private static class Refusal extends Exception {

        final String code;

        Refusal(String code, String words) {
            super(words);
            this.code = code;
        }
    }
}
