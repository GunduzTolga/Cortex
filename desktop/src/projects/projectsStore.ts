import { create } from 'zustand';
import { messageOf } from '@shared/ipcError';
import { inGroup, type PlanRule, type ProjectChoice, type ProjectGroup, type ProjectList, type ProjectRow, type ProjectWhole } from '@shared/projects';

/** The person's projects as this window holds them: the list, and the one that is open (electron/services/projects.ts). */
interface ProjectsState {
  list: ProjectList | null;
  error: string | null;
  loading: boolean;
  group: ProjectGroup;
  chosen: string | null;
  /** The open project whole; null until it was read. Its row from the list is shown meanwhile. */
  whole: ProjectWhole | null;
  wholeError: string | null;
  rule: PlanRule | null;
  refresh(): Promise<void>;
  setGroup(group: ProjectGroup): void;
  choose(key: string): Promise<void>;
  addFolder(): Promise<void>;
  removeFolder(folder: string): Promise<void>;
  say(key: string, choice: ProjectChoice): Promise<void>;
  beginPlan(key: string, goal: string): Promise<void>;
  savePlan(key: string, text: string): Promise<void>;
  /** The rule written into these projects' own files, one after another; how many took it. */
  ruleProjects(keys: string[]): Promise<number>;
  setRule(on: boolean): Promise<void>;
  /** Another vault: nothing of the last one's is kept. */
  forget(): void;
}

const NONE = { list: null, error: null, loading: false, chosen: null, whole: null, wholeError: null };

export const useProjects = create<ProjectsState>((set, get) => {
  // Each reading has its number: an answer that a newer question overtook is dropped.
  let asked = 0;
  let opened = 0;
  const taken = (list: ProjectList) => {
    const { chosen, group } = get();
    const here = list.projects.some((one) => one.key === chosen);
    set({ list, error: null });
    if (!here) {
      // Nothing under this heading but projects there are: all of them, so what is open is always among what is listed.
      if (!inGroup(list.projects, group).length && list.projects.length) set({ group: 'all' });
      const first = inGroup(list.projects, get().group)[0];
      set({ chosen: null, whole: null, wholeError: null });
      if (first) void get().choose(first.key);
    }
  };
  return {
    ...NONE,
    group: 'active',
    rule: null,
    async refresh() {
      const mine = ++asked;
      set({ loading: true });
      try {
        const list = await window.cortex.projects.list();
        if (mine !== asked) return;
        const again = get().chosen;
        taken(list);
        if (again && get().chosen === again) void get().choose(again);
      } catch (err) {
        if (mine === asked) set({ error: messageOf(err) });
      } finally {
        if (mine === asked) set({ loading: false });
      }
      void window.cortex.projects.rule().then(
        (rule) => set({ rule }),
        () => undefined, // the list has said what is wrong
      );
    },
    setGroup(group) {
      set({ group });
      const { list, chosen } = get();
      const rows = inGroup(list?.projects ?? [], group);
      if (rows.length && !rows.some((one) => one.key === chosen)) void get().choose(rows[0].key);
    },
    async choose(key) {
      const mine = ++opened;
      set((state) => ({ chosen: key, whole: state.whole?.key === key ? state.whole : null, wholeError: null }));
      try {
        const whole = await window.cortex.projects.open(key);
        if (mine === opened) set({ whole });
      } catch (err) {
        if (mine === opened) set({ wholeError: messageOf(err) });
      }
    },
    async addFolder() {
      const list = await window.cortex.projects.addFolder();
      if (list) taken(list);
    },
    async removeFolder(folder) {
      taken(await window.cortex.projects.removeFolder(folder));
    },
    async say(key, choice) {
      const list = await window.cortex.projects.say(key, choice);
      taken(list);
      const row = list.projects.find((one) => one.key === key);
      // Its status is the list's now; the rest of it did not change.
      if (row) set((state) => (state.whole?.key === key ? { whole: { ...state.whole, status: row.status, statusFrom: row.statusFrom } } : {}));
    },
    async beginPlan(key, goal) {
      const whole = await window.cortex.projects.beginPlan(key, goal);
      const list = await window.cortex.projects.list();
      set({ list, whole: get().chosen === key ? whole : get().whole });
    },
    async savePlan(key, text) {
      const whole = await window.cortex.projects.savePlan(key, text);
      const list = await window.cortex.projects.list();
      set({ list, whole: get().chosen === key ? whole : get().whole });
    },
    async ruleProjects(keys) {
      let done = 0;
      let refused: unknown = null;
      for (const key of keys) {
        try {
          const list = await window.cortex.projects.ruleProject(key);
          const rule = list.projects.find((one) => one.key === key)?.rule ?? null;
          set((state) => ({ list, whole: state.whole?.key === key ? { ...state.whole, rule } : state.whole }));
          done += 1;
        } catch (err) {
          refused = err; // the others are still written
        }
      }
      if (!done && refused) throw refused;
      return done;
    },
    async setRule(on) {
      set({ rule: await window.cortex.projects.setRule(on) });
    },
    forget() {
      asked += 1;
      opened += 1;
      set({ ...NONE });
    },
  };
});

export function rowOfChosen(state: ProjectsState): ProjectRow | null {
  return state.list?.projects.find((one) => one.key === state.chosen) ?? null;
}
