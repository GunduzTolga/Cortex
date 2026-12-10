import { Capacitor } from '@capacitor/core';
import { SecureStoragePlugin } from 'capacitor-secure-storage-plugin';

/**
 * Where the phone keeps things. Secrets (GitHub's tokens, the OpenCode key) only in Android's Keystore-backed secure
 * storage; settings that are no secret (the repository's name, the model) in localStorage. In a browser (`npm run
 * dev`) the secure storage is not there: secrets are then kept for the session only, never written.
 */

const memory = new Map<string, string>();
const native = Capacitor.isNativePlatform();

export async function getSecret(key: string): Promise<string | null> {
  if (!native) return memory.get(key) ?? null;
  try {
    return (await SecureStoragePlugin.get({ key })).value;
  } catch {
    // The plugin rejects a key it does not hold.
    return null;
  }
}

export async function setSecret(key: string, value: string): Promise<void> {
  if (!native) {
    memory.set(key, value);
    return;
  }
  await SecureStoragePlugin.set({ key, value });
}

export async function removeSecret(key: string): Promise<void> {
  if (!native) {
    memory.delete(key);
    return;
  }
  try {
    await SecureStoragePlugin.remove({ key });
  } catch {
    /* not there */
  }
}

export function getSetting(key: string): string | null {
  try {
    return localStorage.getItem('cortex.' + key);
  } catch {
    return null;
  }
}

export function setSetting(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem('cortex.' + key);
    else localStorage.setItem('cortex.' + key, value);
  } catch {
    /* storage refused: the setting lasts this session */
  }
}
