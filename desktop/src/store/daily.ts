import { useEffect } from 'react';
import { create } from 'zustand';
import type { DailyPrefs, DailyStatus } from '@shared/dailyWork';
import { useApp } from './app';
import { useSaved } from './saved';

/** Pyn's daily work as the main process tells it (electron/services/dailyWork.ts): one status for the settings and the morning card. */
interface DailyState {
  status: DailyStatus | null;
  change(patch: Partial<DailyPrefs>): Promise<void>;
  now(): Promise<void>;
}

export const useDaily = create<DailyState>((set) => ({
  status: null,
  async change(patch) {
    set({ status: await window.cortex.dailyWork.set(patch) });
    useSaved.getState().flash();
  },
  async now() {
    set({ status: await window.cortex.dailyWork.now() });
  },
}));

/** Kept up to date while something shows it: asked at first and when another vault is opened, told of every change. */
export function useDailyStatus(): DailyStatus | null {
  const vault = useApp((state) => state.vault.vault);
  useEffect(() => {
    void window.cortex.dailyWork.status().then(
      (status) => useDaily.setState({ status }),
      () => undefined,
    );
    return window.cortex.on.dailyWork((status) => useDaily.setState({ status }));
  }, [vault]);
  return useDaily((state) => state.status);
}
