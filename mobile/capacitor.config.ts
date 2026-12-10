import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'io.github.gunduztolga.cortex',
  appName: 'Cortex',
  webDir: 'dist',
  plugins: {
    // Every fetch goes through Android's own HTTP: GitHub's sign-in endpoints answer no browser (no CORS headers).
    CapacitorHttp: { enabled: true },
    LocalNotifications: { smallIcon: 'ic_stat_cortex', iconColor: '#FEC104' },
  },
  android: { allowMixedContent: false },
};

export default config;
