import { Capacitor, type PluginListenerHandle, registerPlugin } from '@capacitor/core';
import type { LaunchApp } from './launcher';

/** The Android plugin behind the home screen (android/.../PineaLauncherPlugin.java). There is no web version. */

export interface HomeState {
  /** The PineaHome alias is on: Android lists Cortex among the home apps. */
  enabled: boolean;
  /** Android uses Cortex as its home screen. */
  isDefault: boolean;
  /** This window was opened by the home button. */
  openedAsHome: boolean;
}

interface PineaLauncherPlugin {
  listApps(options?: { iconSize?: number }): Promise<{ apps: LaunchApp[] }>;
  openApp(options: { packageName: string; activity: string }): Promise<void>;
  homeState(): Promise<HomeState>;
  setHomeEnabled(options: { enabled: boolean }): Promise<void>;
  openHomeSettings(): Promise<void>;
  addListener(event: 'home', listener: () => void): Promise<PluginListenerHandle>;
}

export const PineaLauncher = registerPlugin<PineaLauncherPlugin>('PineaLauncher');

/** The home screen works only in the Android app, not in `npm run dev`. */
export function launcherAvailable(): boolean {
  return Capacitor.getPlatform() === 'android';
}
