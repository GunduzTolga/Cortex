package io.github.gunduztolga.cortex;

import android.content.ActivityNotFoundException;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.drawable.Drawable;
import android.provider.Settings;
import android.util.Base64;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.ByteArrayOutputStream;
import java.util.List;

/**
 * Pinea's home screen on the phone: the apps that can be opened, opening one, and whether Cortex is the phone's home
 * screen. Cortex answers the HOME intent only through the PineaHome alias, which ships disabled: the person turns it on
 * in Settings and then picks Cortex as the home app in Android's own settings, so installing the APK changes nothing.
 */
@CapacitorPlugin(name = "PineaLauncher")
public class PineaLauncherPlugin extends Plugin {

    private static final String HOME_ALIAS = MainActivity.class.getPackage().getName() + ".PineaHome";

    /** Every app with a launcher entry, Cortex itself left out, each with its label and a small PNG icon. */
    @PluginMethod
    public void listApps(PluginCall call) {
        Context context = getContext();
        PackageManager pm = context.getPackageManager();
        int size = Math.max(32, Math.min(192, call.getInt("iconSize", 96)));
        Intent main = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
        List<ResolveInfo> found = pm.queryIntentActivities(main, 0);
        JSArray apps = new JSArray();
        for (ResolveInfo info : found) {
            ActivityInfo activity = info.activityInfo;
            if (activity == null || context.getPackageName().equals(activity.packageName)) continue;
            JSObject app = new JSObject();
            app.put("packageName", activity.packageName);
            app.put("activity", activity.name);
            app.put("label", String.valueOf(info.loadLabel(pm)));
            String icon = iconData(info.loadIcon(pm), size);
            if (icon != null) app.put("icon", icon);
            apps.put(app);
        }
        JSObject result = new JSObject();
        result.put("apps", apps);
        call.resolve(result);
    }

    /** Opens an app, but only one of the launcher entries listApps gives: no other activity can be started here. */
    @PluginMethod
    public void openApp(PluginCall call) {
        String packageName = call.getString("packageName");
        String activity = call.getString("activity");
        if (packageName == null || activity == null) {
            call.reject("packageName ve activity gerekli");
            return;
        }
        PackageManager pm = getContext().getPackageManager();
        Intent main = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER).setPackage(packageName);
        boolean listed = false;
        for (ResolveInfo info : pm.queryIntentActivities(main, 0)) {
            if (info.activityInfo != null && activity.equals(info.activityInfo.name)) {
                listed = true;
                break;
            }
        }
        if (!listed) {
            call.reject("Bu uygulama telefonda yok");
            return;
        }
        Intent open = new Intent(Intent.ACTION_MAIN)
            .addCategory(Intent.CATEGORY_LAUNCHER)
            .setClassName(packageName, activity)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
        try {
            getActivity().startActivity(open);
            call.resolve();
        } catch (ActivityNotFoundException | SecurityException err) {
            call.reject("Uygulama açılamadı", err);
        }
    }

    /** Whether the home alias is on, whether Android uses Cortex as its home screen, and how this window was opened. */
    @PluginMethod
    public void homeState(PluginCall call) {
        Context context = getContext();
        PackageManager pm = context.getPackageManager();
        int setting = pm.getComponentEnabledSetting(new ComponentName(context.getPackageName(), HOME_ALIAS));
        Intent home = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME);
        ResolveInfo current = pm.resolveActivity(home, PackageManager.MATCH_DEFAULT_ONLY);
        boolean isDefault = current != null && current.activityInfo != null && context.getPackageName().equals(current.activityInfo.packageName);
        Intent opened = getActivity() == null ? null : getActivity().getIntent();
        JSObject result = new JSObject();
        result.put("enabled", setting == PackageManager.COMPONENT_ENABLED_STATE_ENABLED);
        result.put("isDefault", isDefault);
        result.put("openedAsHome", opened != null && opened.hasCategory(Intent.CATEGORY_HOME));
        call.resolve(result);
    }

    /** Turns the home alias on or off. Off, Android goes back to the phone's own home screen. */
    @PluginMethod
    public void setHomeEnabled(PluginCall call) {
        boolean enabled = Boolean.TRUE.equals(call.getBoolean("enabled", false));
        Context context = getContext();
        context.getPackageManager().setComponentEnabledSetting(
            new ComponentName(context.getPackageName(), HOME_ALIAS),
            enabled ? PackageManager.COMPONENT_ENABLED_STATE_ENABLED : PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
            PackageManager.DONT_KILL_APP
        );
        call.resolve();
    }

    /** Android's own page for choosing the home app: the choice stays the person's. */
    @PluginMethod
    public void openHomeSettings(PluginCall call) {
        String[] pages = { Settings.ACTION_HOME_SETTINGS, Settings.ACTION_MANAGE_DEFAULT_APPS_SETTINGS, Settings.ACTION_SETTINGS };
        for (String page : pages) {
            try {
                getActivity().startActivity(new Intent(page).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                call.resolve();
                return;
            } catch (ActivityNotFoundException err) {
                // the next page
            }
        }
        call.reject("Ayarlar açılamadı");
    }

    /** The home button pressed while Cortex is the home screen: the app shows its home view. */
    @Override
    protected void handleOnNewIntent(Intent intent) {
        super.handleOnNewIntent(intent);
        if (intent != null && intent.hasCategory(Intent.CATEGORY_HOME)) notifyListeners("home", new JSObject());
    }

    private static String iconData(Drawable icon, int size) {
        if (icon == null) return null;
        try {
            Bitmap bitmap = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
            Canvas canvas = new Canvas(bitmap);
            icon.setBounds(0, 0, size, size);
            icon.draw(canvas);
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            bitmap.compress(Bitmap.CompressFormat.PNG, 100, out);
            bitmap.recycle();
            return "data:image/png;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP);
        } catch (RuntimeException err) {
            return null;
        }
    }
}
