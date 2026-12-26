import { create } from 'zustand';
import { EMPTY_PANEL, type PanelPage, type PanelState } from '@shared/browserPanel';
import { messageOf } from '@shared/ipcError';

/**
 * The browser beside Pyn's chat, as the window holds it (src/chat/BrowserPane.tsx): whether it is shown, the page's
 * state as the main process tells it (electron/services/browserPanel.ts), and a page added to the next message - by
 * its name and id only: its text stays in the main process until the message goes.
 */

interface BrowserPanelStore {
  /** Shown beside the chat. */
  shown: boolean;
  state: PanelState;
  /** A page added to the next message, not yet sent. */
  page: PanelPage | null;
  taking: boolean;
  /** A refusal from the main process, said once by the pane. */
  error: string | null;
  booted: boolean;
  boot(): void;
  show(): Promise<void>;
  hide(): void;
  go(input: string): Promise<void>;
  takePage(): Promise<boolean>;
  dropPage(): void;
  /** The message that carried the page went: it is no longer the next one's. */
  pageSent(): void;
}

export const useBrowserPanel = create<BrowserPanelStore>((set, get) => ({
  shown: false,
  state: EMPTY_PANEL,
  page: null,
  taking: false,
  error: null,
  booted: false,

  boot() {
    if (get().booted) return;
    set({ booted: true });
    // Pyn starting to work in the browser brings it beside the chat: its steps are taken in front of the person.
    window.cortex.on.browserPanel((state) => set(state.agent.driving && !get().state.agent.driving && !get().shown ? { state, shown: true } : { state }));
    void window.cortex.browserPanel.state().then(
      // Already at work in it as this window begins to listen: shown too.
      (state) => set(state.agent.driving && !get().state.agent.driving ? { state, shown: true } : { state }),
      () => undefined,
    );
  },

  async show() {
    get().boot();
    try {
      const state = await window.cortex.browserPanel.open();
      set({ shown: true, state });
    } catch (err) {
      set({ error: messageOf(err) });
    }
  },

  hide() {
    set({ shown: false });
    void window.cortex.browserPanel.close().catch(() => undefined);
  },

  async go(input) {
    try {
      const state = await window.cortex.browserPanel.go(input);
      set({ state });
    } catch (err) {
      set({ error: messageOf(err) });
    }
  },

  async takePage() {
    if (get().taking) return false;
    set({ taking: true });
    try {
      const page = await window.cortex.browserPanel.takePage();
      const before = get().page;
      if (before) void window.cortex.browserPanel.dropPage(before.id).catch(() => undefined);
      set({ page });
      return true;
    } catch (err) {
      set({ error: messageOf(err) });
      return false;
    } finally {
      set({ taking: false });
    }
  },

  dropPage() {
    const page = get().page;
    if (!page) return;
    set({ page: null });
    void window.cortex.browserPanel.dropPage(page.id).catch(() => undefined);
  },

  pageSent() {
    set({ page: null });
  },
}));
