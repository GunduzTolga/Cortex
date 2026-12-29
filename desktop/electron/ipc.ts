import { app, BrowserWindow, dialog, ipcMain, type IpcMainInvokeEvent } from 'electron';
import { ASKED_AS, type RehearsalAsk } from '../shared/rehearsal';
import type { AppNotice, AppUpdate, BootstrapPayload, WindowSettings } from '../shared/api';
import type { SetupJob, SetupStatus } from '../shared/setup';
import { onSettingsUnsaved, readSettings, settingsUnreadable, settingsUnsaved, tidyName, updateSettings } from './services/settings';
import { applyTheme } from './services/theme';
import { callHoldsMicrophone, restartingListener, sayMicrophone } from './services/microphone';
import { currentListener, expectVoiceTurn, onHelperChange, startWithWindows, trayChanged } from './services/tray';
import { defaultVaultDir, setVault, vaultStatus } from './services/vault';
import * as auth from './services/auth';
import * as browserLink from './services/browserLink';
import * as browserAgent from './services/browserAgent';
import * as browserPanel from './services/browserPanel';
import { onPathReadLate } from './services/clis';
import * as chat from './services/chat';
import { keepAttachment } from './services/attachments';
import * as github from './services/github';
import * as hermes from './services/hermesChat';
import * as tailnet from './services/tailnet';
import { captureToInbox } from './services/inbox';
import * as mcp from './services/mcp';
import * as officeTalk from './services/officeTalk';
import { makeSample, rememberOwn } from './services/sampleVault';
import * as setup from './services/setup';
import * as telegram from './services/telegram';
import * as dailyWork from './services/dailyWork';
import { callTimes, recordCall } from './services/timings';
import * as setupPlan from './services/setupPlan';
import * as projects from './services/projects';
import * as undo from './services/undo';
import * as vaultSync from './services/vaultSync';
import * as vaultNotes from './services/vaultNotes';
import { checkForUpdatesNow, installUpdate, onUpdateState, onUpdateTrouble, pendingUpdate, quietFile, startUpdates, updatesSwitchedOn, updateState, updatesWanted } from './services/updater';
import * as meeting from './services/meeting';
import { callMicrophone, isMicWindow, meetingSound } from './services/micWindow';
import * as rehearsal from './services/rehearsal';
import * as voiceCall from './services/voiceCall';

/**
 * What the window can ask, and nothing else (shared/api.ts, electron/preload.ts).
 *
 * Every argument arrives as `unknown` and is checked by the service that takes
 * it: the window is not a boundary, and what it sends is read as if anybody
 * had written it. No channel takes a path outside the vault; the vault itself
 * comes through the system's dialog, here.
 */

/** The address this app's own page is served from: its built files, or the dev server while developing. */
let pageOrigin: (url: string) => boolean = () => false;

export function trustPagesWhere(test: (url: string) => boolean): void {
  pageOrigin = test;
}

/**
 * A channel answered only for the app's own page in its own window: a frame
 * that is not the top one, or a page that got there by some way round the
 * navigation rules in main.ts, is refused before its arguments are read.
 */
function handle(channel: string, listener: (...args: unknown[]) => unknown): void {
  ipcMain.handle(channel, (event: IpcMainInvokeEvent, ...args: unknown[]) => {
    const frame = event.senderFrame;
    if (!frame || frame !== event.sender.mainFrame || !pageOrigin(frame.url)) throw new Error('Refused: not the app’s own page.');
    return listener(...args);
  });
}

/** To the app's windows; the hidden one that holds the microphone has no use for what a chat says. */
function broadcast(channel: string, payload: unknown): void {
  for (const win of BrowserWindow.getAllWindows()) {
    if (!win.isDestroyed() && !isMicWindow(win)) win.webContents.send(channel, payload);
  }
}

/**
 * The app's window goes on drawing while a voice call goes on: minimized or behind another, Chromium stops its frames,
 * and the answer, which the chat takes in a frame at a time (src/chat/chatStore.ts), would not be said until the window
 * was brought back.
 */
function keepDrawing(on: boolean): void {
  for (const win of BrowserWindow.getAllWindows()) if (!win.isDestroyed() && !isMicWindow(win)) win.webContents.setBackgroundThrottling(!on);
}

/** A word for the window from work it did not ask for and does not wait on (yakala moved): said in a toast. */
function notice(word: AppNotice): void {
  broadcast('app:notice', word);
}

/**
 * Yakala moved to the vault open now, in the background, where it served another (services/setup.ts, repointYakala):
 * said once it has moved - the notes taken with the key go somewhere else from now on - or when it could not. At the
 * app's start (electron/main.ts), only from a vault no longer there.
 */
export function moveYakala(onlyWhereGone = false): void {
  const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);
  void setup.repointYakala(onlyWhereGone).then(
    (key) => {
      if (!key) return;
      notice({
        tone: 'success',
        title: say('Not alma bu kasaya taşındı', 'Note taking moved to this vault'),
        detail: say(`${key}, uyandırma sözü ve Gönder → Beyne At ile alınan notlar artık bu kasaya kaydediliyor.`, `Notes taken with ${key}, the wake phrase and Send to → Beyne At now go into this vault.`),
      });
    },
    (err: unknown) =>
      notice({
        tone: 'error',
        title: say('Not alma bu kasaya taşınamadı', 'Note taking could not be moved to this vault'),
        detail: `${err instanceof Error ? err.message : String(err)} ${say('Kısayolla alınan notlar hâlâ önceki kasaya gidiyor.', 'Notes taken with the key still go into the vault before.')}`,
      }),
  );
}

/**
 * The app following its releases (services/updater.ts), from its start: a newer one downloaded and checked is said in
 * the window, and in the notification area for a person who has the window closed. Where the app says nobody has seen
 * it since it started with Windows (`unseen`), and no setup or answer is going on, it is installed without a word.
 */
export function startAppUpdates(trayWord: (title: string, body: string) => void, unseen: () => boolean): void {
  // A newer version that would not come down twice running, or was begun unasked and did not install: said once, in
  // the window (it stays until closed) and in the notification area. Before, only the console heard (G4).
  onUpdateTrouble(({ kind, version }) => {
    const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);
    const title = kind === 'download' ? say(`Cortex ${version} indirilemedi`, `Cortex ${version} could not be downloaded`) : say(`Cortex ${version} kendiliğinden kurulamadı`, `Cortex ${version} could not be installed by itself`);
    const detail =
      kind === 'download'
        ? say(
            'Güncelleme indirilemedi; bağlantını kontrol et ya da kurulum dosyasını Ayarlar › Hakkında’daki sürümler sayfasından elle indir.',
            'The update could not be downloaded; check your connection, or download the installer yourself from the releases page in Settings › About.',
          )
        : say(
            '“Yeniden başlat”a basıp yeniden dene; yine olmazsa kurulum dosyasını Ayarlar › Hakkında’daki sürümler sayfasından elle indir.',
            'Press “Restart” to try again; if that fails too, download the installer yourself from the releases page in Settings › About.',
          );
    notice({ tone: 'error', title, detail });
    // In the notification area too where nothing else is said there: "ready" follows a failed install by itself.
    if (kind === 'download') trayWord(title, detail);
  });
  if (!updatesWanted()) return;
  const quiet = { unseen: () => quietInstallAllowed(unseen), file: quietFile() };
  void startUpdates((update: AppUpdate) => {
    broadcast('app:update', update);
    const english = readSettings().language === 'en';
    trayWord(
      english ? `Cortex ${update.version} is ready` : `Cortex ${update.version} hazır`,
      english ? 'It is installed when Cortex restarts. Open Cortex to restart now.' : 'Cortex yeniden başlayınca kurulur. Şimdi kurmak için Cortex’i aç.',
    );
  }, quiet).catch((err: unknown) => console.warn('[updates]', err instanceof Error ? err.message : err));
}

/**
 * Whether a newer Cortex may be installed without a word, which closes the app: nobody has seen it since it started
 * with Windows (`unseen`), no setup and no answer is going on, and no browser is connected or asked something a
 * moment ago (services/browserLink.ts) - closed under it, its question would be left without an answer.
 */
export function quietInstallAllowed(unseen: () => boolean): boolean {
  return unseen() && setup.setupBusy() === null && !chat.chatsRunning() && !browserLink.browserLinkBusy();
}

function windowSettings(): WindowSettings {
  const { theme, language, allFiles, nameIcons, userName, onboarded, background, voiceConsent, wakeConsent, autoUpdate } = readSettings();
  return { theme, language, allFiles, nameIcons, userName, onboarded, background, voiceConsent, wakeConsent, autoUpdate };
}

/**
 * The settings file would not be written (services/settings.ts): said once to each page, with the folder, so that a
 * first run coming back at every start is not a riddle (K10). Not before a page has asked for its start: a word sent
 * to a window still loading is lost.
 */
let pageAsked = false;
let unsavedSaid = false;
function sayUnsaved(): void {
  const folder = settingsUnsaved();
  if (!folder || unsavedSaid || !pageAsked) return;
  unsavedSaid = true;
  const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);
  notice({
    tone: 'error',
    title: say('Ayarlar kaydedilemedi', 'The settings could not be saved'),
    detail: say(
      `${folder} klasörüne yazılamıyor; klasörün yazma iznini ve diskte yer olduğunu kontrol et, yoksa seçimlerin Cortex kapanınca kaybolur.`,
      `Nothing can be written into ${folder}; check that the folder can be written to and the disk has room, or your choices are lost when Cortex closes.`,
    ),
  });
}

/** The wake phrase listened for after it was turned on: the listener starts again and loads its models, a minute on a slow processor. */
const WAKE_WAIT = 3 * 60_000;
let resumeSetup: () => boolean = () => false;

/** What was chosen to be set up and was not when Cortex closed, gone on with (services/setupPlan.ts); at the app's start, once its vault is settled. */
export function goOnSettingUp(): boolean {
  return resumeSetup();
}

export function registerIpc(): void {
  // The app's own update: the one waiting, and installing it now - not while a setup runs, which quitting would cut short.
  handle('update:ready', () => pendingUpdate());
  handle('update:install', () => installUpdate(setup.setupBusy() !== null));
  onUpdateState((state) => broadcast('app:updateState', state));
  handle('update:check', () => checkForUpdatesNow());
  handle('update:state', () => updateState());

  onSettingsUnsaved(sayUnsaved);
  handle('app:bootstrap', async (): Promise<BootstrapPayload> => {
    const payload = { settings: windowSettings(), vault: await vaultStatus(), settingsUnreadable: settingsUnreadable(), version: app.getVersion() };
    // A page starting: a write that failed before it was there (or before a reload) is said to it.
    pageAsked = true;
    unsavedSaid = false;
    sayUnsaved();
    return payload;
  });

  // The language and how the tree shows the vault, each only as a value it can have: the vault is not the window's to set.
  handle('settings:set', (patch: unknown) => {
    const asked = patch && typeof patch === 'object' ? (patch as Record<string, unknown>) : {};
    const change: Partial<WindowSettings> = {};
    if (asked.theme === 'system' || asked.theme === 'light' || asked.theme === 'dark') change.theme = asked.theme;
    if (asked.language === 'en' || asked.language === 'tr' || asked.language === null) change.language = asked.language;
    if (typeof asked.allFiles === 'boolean') change.allFiles = asked.allFiles;
    if (typeof asked.nameIcons === 'boolean') change.nameIcons = asked.nameIcons;
    if (typeof asked.userName === 'string' || asked.userName === null) change.userName = tidyName(asked.userName);
    if (typeof asked.onboarded === 'boolean') change.onboarded = asked.onboarded;
    if (typeof asked.background === 'boolean') change.background = asked.background;
    if (typeof asked.voiceConsent === 'boolean') change.voiceConsent = asked.voiceConsent;
    if (typeof asked.wakeConsent === 'boolean') change.wakeConsent = asked.wakeConsent;
    if (typeof asked.autoUpdate === 'boolean') change.autoUpdate = asked.autoUpdate;
    if (Object.keys(change).length) updateSettings((settings) => Object.assign(settings, change));
    // Turned on: asked of GitHub now (services/updater.ts). Turned off, the next check finds it off and asks nothing.
    if (change.autoUpdate === true) updatesSwitchedOn();
    if (change.background !== undefined) startWithWindows(change.background);
    if (change.theme !== undefined) applyTheme(change.theme);
    // The listener hears it within two seconds: allowed, the microphone listens; taken back, it lets go. Yakala's
    // window takes the language from the same word.
    if (change.wakeConsent !== undefined || change.language !== undefined) sayMicrophone();
    // The icon's words follow: leave given or taken back, or another language.
    if (change.wakeConsent !== undefined || change.language !== undefined) trayChanged();
    return windowSettings();
  });

  handle('vault:status', () => vaultStatus());
  // A folder taken as the vault, chosen or made, and everything held to the vault left moved to it.
  // `own`: the sample vault is what is taken, and this the one to go back to.
  const adoptVault = async (dir: string, own: string | null = null) => {
    const before = readSettings().vault;
    await setVault(dir);
    rememberOwn(own);
    const status = await vaultStatus();
    const changed = before !== readSettings().vault;
    // The notes screen reads the vault now chosen, watched from its next read (services/vaultNotes.ts).
    if (changed) {
      vaultNotes.stopWatchingVault();
      // The CLIs were started in the vault left: ended, to start again in this one.
      chat.shutdownChats();
      broadcast('notes:changed', null);
    }
    // Its engine bound to where the folder is now (a vault moved, renamed or copied), in the background; the
    // Telegram listener writes into the vault chosen now once that is done (services/setup.ts, settleVault).
    const settled = setup.settleVault();
    if (changed) void settled.then(() => telegram.restartTelegram());
    // Kept in step from the vault opened now, where it is a git repository and the switch is on (services/vaultSync.ts).
    if (changed) void settled.then(() => vaultSync.startVaultSync());
    if (changed) void settled.then(() => dailyWork.startDailyWork());
    if (changed) undo.warmUndo(readSettings().vault);
    // Yakala - the key, "Pyn, not al", Send To - kept writing into the vault left (yakala-3): it follows, once bound.
    // Chosen again, the same vault tries again where moving it failed; where it is this vault's already, nothing runs.
    void settled.then(() => moveYakala());
    return status;
  };
  // The system's dialog, in the main process: the window names no folder, and learns the chosen one's name only.
  const pickFolder = async (): Promise<string | null> => {
    // The app's window, not the hidden one that records (services/micWindow.ts).
    const win = BrowserWindow.getAllWindows().find((one) => !isMicWindow(one));
    const options: Electron.OpenDialogOptions = { title: 'Cortex', properties: ['openDirectory', 'createDirectory'] };
    const result = win ? await dialog.showOpenDialog(win, options) : await dialog.showOpenDialog(options);
    return result.canceled ? null : (result.filePaths[0] ?? null);
  };
  handle('vault:choose', async () => {
    const dir = await pickFolder();
    return dir ? adoptVault(dir) : null;
  });
  // The first run's vault, made in Documents without a dialog (services/vault.ts, defaultVaultDir).
  handle('vault:createDefault', async () => adoptVault(await defaultVaultDir(app.getPath('documents'))));
  // The sample vault, to show Cortex with (services/sampleVault.ts); Cortex's memory is set up in it as it opens.
  handle('vault:openSample', async () => {
    const own = readSettings().sampleFrom ?? readSettings().vault;
    const status = await adoptVault(await makeSample(app.getPath('documents')), own);
    void setup.vaultSettled().then(() => setup.installEngine()).then(() => dailyWork.startDailyWork(), () => undefined); // what failed is said by the job itself
    return status;
  });
  handle('vault:leaveSample', async () => {
    const own = readSettings().sampleFrom;
    return own ? adoptVault(own) : vaultStatus();
  });

  // The whole vault, for the person's own notes screen (services/vaultNotes.ts): a reader nothing else is given.
  // A change on disk: read again by the window, and in step with the vault's remote a little after (services/vaultSync.ts).
  const vaultTouched = () => {
    broadcast('notes:changed', null);
    vaultSync.vaultFilesChanged();
    dailyWork.dailyFilesChanged();
  };
  handle('notes:index', (whole) => {
    vaultNotes.watchVault(vaultTouched);
    return vaultNotes.vaultIndex(whole === true);
  });
  handle('notes:read', (file) => vaultNotes.readVaultNote(file));
  handle('notes:text', (file) => vaultNotes.readVaultText(file));
  // What the person writes from here while an answer goes on is not the answer's (services/undo.ts).
  handle('notes:save', (file, text, base) => {
    undo.personWrote(file);
    return vaultNotes.saveVaultNote(file, text, base);
  });
  handle('notes:create', async (folder, name, options) => {
    const made = await vaultNotes.createVaultNote(folder, name, (options ?? {}) as { text?: unknown; unique?: unknown; template?: unknown });
    undo.personWrote(made.path);
    return made;
  });
  handle('notes:createFolder', (parent, name) => vaultNotes.createVaultFolder(parent, name));
  // A rename or a move changes the links in other notes too: while it does, only what the answer's steps name is its.
  handle('notes:rename', (file, name) => {
    undo.othersWrite();
    return vaultNotes.renameVaultEntry(file, name);
  });
  handle('notes:move', (file, folder) => {
    undo.othersWrite();
    return vaultNotes.moveVaultEntry(file, folder);
  });
  handle('notes:trash', (file) => {
    undo.personWrote(file);
    return vaultNotes.trashVaultEntry(file);
  });
  handle('notes:binList', () => vaultNotes.listVaultTrash());
  handle('notes:binRestore', async (id) => {
    const back = await vaultNotes.restoreVaultTrash(id);
    undo.personWrote(back.path);
    return back;
  });
  handle('notes:binDelete', (id) => vaultNotes.deleteVaultTrash(id));
  handle('notes:binEmpty', () => vaultNotes.emptyVaultTrash());
  handle('notes:backlinks', (file) => vaultNotes.vaultBacklinks(file));
  handle('notes:search', (query) => vaultNotes.searchVault(query));
  handle('notes:asset', (file) => vaultNotes.vaultAsset(file));
  handle('notes:open', (file, how) => vaultNotes.openVaultEntry(file, how));

  // The chat with the person's own AI CLIs (services/chat.ts): the window names a CLI from the list it is given, never a program.
  chat.onChatPush((payload) => broadcast('chat:event', payload));
  // The browser beside Pyn's chat (services/browserPanel.ts, shared/browserPanel.ts).
  browserPanel.onPanelState((state) => broadcast('browserPanel:state', state));
  handle('browserPanel:open', (address) => browserPanel.openPanel(address));
  handle('browserPanel:place', (bounds) => browserPanel.placePanel(bounds));
  handle('browserPanel:close', () => browserPanel.closePanel());
  handle('browserPanel:go', (input) => browserPanel.goPanel(input));
  handle('browserPanel:back', () => browserPanel.panelBack());
  handle('browserPanel:forward', () => browserPanel.panelForward());
  handle('browserPanel:reload', () => browserPanel.panelReload());
  handle('browserPanel:stop', () => browserPanel.panelStop());
  handle('browserPanel:outside', () => browserPanel.panelOutside());
  handle('browserPanel:downloadOutside', () => browserPanel.panelDownloadOutside());
  handle('browserPanel:showDownloads', () => browserPanel.showDownloads());
  // Pyn driving the browser (services/browserAgent.ts): the pane's Stop, and "go on" after the person took it over.
  handle('browserPanel:agentStop', () => browserAgent.agentStop());
  handle('browserPanel:agentResume', () => browserAgent.agentResume());
  handle('browserPanel:takePage', () => browserPanel.takePanelPage());
  handle('browserPanel:dropPage', (id) => browserPanel.dropPanelPage(id));
  handle('browserPanel:forget', () => browserPanel.forgetPanel());
  handle('browserPanel:state', () => browserPanel.panelState());
  // The voice call (services/voiceCall.ts, shared/voiceCall.ts): the wake listener rests while it holds the microphone.
  handle('voiceCall:start', (into, cli) => {
    if (meeting.inMeeting()) throw new Error('A meeting is being written down: finish it first.');
    rehearsal.endRehearsal();
    try {
      voiceCall.startVoiceCall(
        setup.voiceCallLaunch(),
        callMicrophone,
        (event) => {
          if (event.type === 'ended') {
            callHoldsMicrophone(false);
            keepDrawing(false);
          }
          broadcast('voiceCall:event', event);
        },
        () => readSettings().language === 'en',
      );
    } finally {
      callHoldsMicrophone(voiceCall.inVoiceCall());
      keepDrawing(voiceCall.inVoiceCall());
    }
    void chat.warmChat(into ?? null, cli);
  });
  handle('voiceCall:listen', (through) => voiceCall.listenVoiceCall(through === true));
  handle('voiceCall:hold', (release) => voiceCall.holdVoiceCall(release === true));
  handle('voiceCall:end', () => voiceCall.endVoiceCall());
  handle('voiceCall:say', (text, number, language) => {
    if (typeof text === 'string' && typeof number === 'number') voiceCall.sayInVoiceCall(text, number, language === 'en' ? 'en' : 'tr');
  });
  handle('voiceCall:hush', () => voiceCall.hushVoiceCall());
  // How long each part of a spoken turn took (services/timings.ts): numbers, kept here, shown in Settings › Sesle yazma.
  handle('voiceCall:timed', (times) => void recordCall(times));
  handle('voiceCall:times', () => callTimes());
  // "Sesi dene" (services/rehearsal.ts, shared/rehearsal.ts): the wake listener rests while it holds the microphone,
  // or "Hey Pyn" said to try it would open yakala's window too.
  handle('rehearsal:start', () => {
    if (meeting.inMeeting()) throw new Error('A meeting is being written down: finish it first.');
    if (voiceCall.inVoiceCall()) throw new Error('A voice call is going on: end it first.');
    try {
      rehearsal.startRehearsal(
        setup.voiceCallLaunch('deneme'),
        callMicrophone,
        (event) => {
          if (event.type === 'ended') callHoldsMicrophone(voiceCall.inVoiceCall() || meeting.inMeeting());
          broadcast('rehearsal:event', event);
        },
        () => readSettings().language === 'en',
      );
    } finally {
      callHoldsMicrophone(rehearsal.inRehearsal());
    }
  });
  handle('rehearsal:ask', (what) => {
    if (typeof what === 'string' && Object.hasOwn(ASKED_AS, what)) rehearsal.askRehearsal(what as RehearsalAsk);
  });
  handle('rehearsal:end', () => rehearsal.endRehearsal());
  // A meeting written down (services/meeting.ts, shared/meeting.ts): the wake listener rests while it is recorded.
  meeting.onMeeting(
    (status) => broadcast('meeting:event', status),
    (levels) => broadcast('meeting:level', levels),
    (on) => callHoldsMicrophone(on || voiceCall.inVoiceCall()),
  );
  handle('meeting:status', () => meeting.meetingStatus());
  handle('meeting:start', (name, prefs) => {
    if (voiceCall.inVoiceCall()) throw new Error('A voice call is going on: end it first.');
    rehearsal.endRehearsal();
    meeting.startMeeting(name, prefs, () => setup.voiceCallLaunch('toplanti'), meetingSound);
  });
  handle('meeting:models', (tool) => meeting.meetingModels(tool));
  handle('meeting:jot', (notes) => meeting.jotMeeting(notes));
  handle('meeting:pause', () => meeting.pauseMeeting());
  handle('meeting:resume', () => meeting.resumeMeeting());
  handle('meeting:finish', () => meeting.finishMeeting());
  handle('meeting:note', (tool, model) => meeting.noteMeeting(tool, model));
  handle('meeting:save', (choice) => meeting.saveMeeting(choice));
  handle('meeting:discard', () => meeting.discardMeeting());
  handle('meeting:takeUp', (id, tool, model) => meeting.takeUpMeeting(id, tool, model));
  handle('meeting:drop', (id) => meeting.dropMeeting(id));
  handle('chat:clis', () => chat.listChatClis());
  handle('chat:list', () => {
    const chats = chat.listChats();
    const broken = chat.takeIndexBroken();
    if (broken) {
      const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);
      notice({
        tone: 'error',
        title: say('Sohbet listesi okunamadı', 'The chat list could not be read'),
        detail:
          broken === 'copied'
            ? say('Liste yeniden başladı; eski listenin bir kopyası uygulamanın klasöründe saklandı.', 'The list began again; a copy of the old one was kept in the app’s folder.')
            : broken === 'damaged'
              ? say(
                  'Liste bozuk ve kopyası alınamadı; dosyaya dokunulmadı, uygulamanın klasöründe olduğu gibi duruyor. Bu arada açılan sohbetler listeye yazılmaz.',
                  'The list is damaged and no copy of it could be made; the file was left as it is in the app’s folder. Chats begun meanwhile are not added to the list.',
                )
              : say(
                'Başka bir program tutuyor olabilir. Eski sohbetler silinmedi, uygulama yeniden açılınca geri gelir; bu arada açılan sohbetler listeye yazılmaz.',
                'Another program may be holding it. The old chats were not deleted and come back when the app is opened again; chats begun meanwhile are not added to the list.',
              ),
      });
    }
    return chats;
  });
  handle('chat:open', (id) => chat.openChat(id));
  // A page added from the browser beside the chat comes by its id: its text was read and kept in the main process
  // (services/browserPanel.ts), and the window never held it to hand on.
  // Let go once sent: a message refused (an answer still coming) keeps it, to be sent again.
  handle('chat:send', (id, cli, text, attachments, page, unguarded) => {
    if (page === undefined || page === null) return chat.sendChat(id, cli, text, attachments);
    const sent = chat.sendChat(id, cli, text, attachments, undefined, browserPanel.heldPanelPage(page), unguarded === true);
    browserPanel.dropPanelPage(page);
    return sent;
  });
  handle('chat:sendSpoken', (id, cli, text, heard) => chat.sendChat(id, cli, text, undefined, undefined, undefined, false, true, typeof heard === 'string' ? heard : undefined));
  handle('chat:attach', (name, data) => keepAttachment(name, data));
  handle('chat:cancel', (id) => chat.cancelChat(id));
  handle('chat:answer', (id, permission, option) => chat.answerChat(id, permission, option));
  handle('chat:setOption', (id, option, value) => chat.setChatOption(id, option, value));
  handle('chat:offer', (cli) => chat.offerChat(cli));
  handle('chat:begin', (cli, option, value) => chat.beginChat(cli, option, value));
  handle('chat:rename', (id, title) => chat.renameChat(id, title));
  handle('chat:remove', (id) => chat.removeChat(id));
  undo.undoBin(vaultNotes.trashVaultEntry);
  handle('chat:undo', (id, turn, again) => chat.undoAnswer(id, turn, again));
  handle('chat:change', (id, turn, file) => chat.answerChange(id, turn, file));
  // A message kept for later in the vault's inbox (services/inbox.ts): words go in, a card's place comes back.
  handle('chat:toInbox', (text) => captureToInbox({ text }, 'pyn'));

  // Signing in to those tools (services/auth.ts): a key goes in and is never sent back.
  auth.onAuthChanged((cli) => {
    // A sign-in or an install ended: CLIs started before it start again with it at their next message.
    chat.restartIdleChats();
    broadcast('chat:authChanged', cli);
  });
  // The PATH read again behind an answer already given, and found changed: the statuses are asked once more. Told
  // on a channel of its own: "an install ended" would have an installer still running said failed (the third look,
  // U3-E1), and nothing is started again for it, as nothing was signed in to or installed from here.
  onPathReadLate(() => broadcast('chat:toolsFound', null));
  handle('chat:auth', () => auth.authStatuses());
  handle('chat:login', (cli) => auth.startLogin(cli));
  handle('chat:cancelLogin', (cli) => auth.cancelLogin(cli));
  handle('chat:install', (cli) => auth.installTool(cli));
  handle('chat:installProgress', (cli) => auth.installProgressOf(cli));
  handle('chat:setKey', async (cli, key, baseUrl) => {
    await auth.setToolKey(cli, key, baseUrl);
    chat.restartIdleChats();
    return auth.authStatuses();
  });
  // "Ekle": installed where it is not, added to the chat, its sign-in opened where it is not signed in.
  handle('chat:addTool', async (cli) => {
    await auth.addTool(cli);
    return auth.authStatuses();
  });
  // "Sil": the chats' programs ended first, so none of the tool's files is held open while it is deleted.
  handle('chat:removeTool', async (cli) => {
    chat.restartIdleChats();
    await auth.removeTool(cli);
    return auth.authStatuses();
  });

  // The office's live conversations (services/officeTalk.ts): the window names a tool and a model it was offered.
  handle('office:models', (tool) => officeTalk.talkModels(tool));
  handle('office:talk', (request) => officeTalk.officeTalk(request));

  // Cortex's engine and voice typing set up from the app (services/setup.ts): the window names a job, never a program or a file.
  setup.onSetupPush((payload) => broadcast('setup:event', payload));
  // Switched from the notification-area icon: the settings, open or not, show the voice as it is now.
  setup.onVoiceStatus((voice) => broadcast('setup:voice', voice));
  // The voice helper fetching a model, loading it, ready or failed, the listener not running: the settings' bar follows.
  onHelperChange((seen) => broadcast('setup:helper', seen));
  handle('setup:helper', () => currentListener());
  // The listener found not running started again; the key another app holds changed (yakala kur).
  handle('setup:restartListener', () => {
    expectVoiceTurn();
    return setup.restartListener();
  });
  handle('setup:hotkey', (spec) => {
    expectVoiceTurn();
    return setup.changeHotkey(spec);
  });
  handle('setup:status', () => setup.setupStatus());
  // The vault opened bound to where it is now: the window says a failure once (src/App.tsx).
  handle('setup:settle', () => setup.settleVault());
  // What was set up is taken up now, not at the next start: the Telegram listener starts (or starts
  // again on the new engine), and the chats' CLIs take the engine's new hooks at their next message.
  const installs: Record<SetupJob, () => Promise<SetupStatus>> = {
    async python() {
      const status = await setup.installPython();
      // The vault opened while there was no Python is bound to where it is now with this one (services/setup.ts,
      // settleVault), its failure said once as at its opening; the Telegram listener starts in it after.
      void setup.settleVault().then((failure) => {
        const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);
        if (failure) notice({ tone: 'error', title: say('Pyn\'in hafızası bu kasaya bağlanamadı', 'Pyn’s memory could not be tied to this vault'), detail: failure });
        return telegram.restartTelegram();
      });
      return status;
    },
    async engine() {
      // Yakala's listener runs from the engine's files and starts itself again once they change: given the time to come
      // up that every restart the app causes is given, not said "not running" meanwhile on a slow laptop.
      const status = await restartingListener(() => setup.installEngine());
      chat.restartIdleChats();
      void telegram.restartTelegram();
      // A vault chosen before it had an engine: yakala moves to it now (yakala-3).
      moveYakala();
      return status;
    },
    voice() {
      // The voice getting ready is said in the notification area: asked for now.
      expectVoiceTurn();
      return setup.installVoice();
    },
    // Pyn's own voice in the voice call: yakala's listener is stopped and started again around it, as for voice typing.
    naturalVoice() {
      expectVoiceTurn();
      return setup.installNaturalVoice();
    },
    meaning: () => setup.installMeaning(),
  };
  handle('setup:installPython', () => installs.python());
  handle('setup:installEngine', () => installs.engine());
  handle('setup:installVoice', () => installs.voice());
  handle('setup:installNaturalVoice', () => installs.naturalVoice());
  handle('setup:installMeaning', () => installs.meaning());
  handle('setup:voice', (patch) => {
    expectVoiceTurn();
    return setup.setVoice(patch);
  });
  // Everything chosen at once, set up in a row (services/setupPlan.ts); what a closed Cortex left is gone on with.
  const hands: setupPlan.PlanHands = {
    idle: () => setup.whenSetupIdle(),
    status: () => setup.setupStatus(),
    install: (job) => installs[job](),
    async wake() {
      expectVoiceTurn();
      await setup.setVoice({ on: true, wake: true });
      return setupPlan.heardListening(currentListener, onHelperChange, WAKE_WAIT);
    },
    holds: (job) => setup.holdSetup(job),
  };
  setupPlan.onPlan((plan) => broadcast('setup:plan', plan));
  handle('setup:startPlan', (parts) => setupPlan.startPlan(parts, hands));
  handle('setup:plan', () => setupPlan.planNow());
  resumeSetup = () => setupPlan.resumePlan(hands);
  handle('setup:removeNaturalVoice', () => setup.removeNaturalVoice());
  handle('setup:meaning', () => setup.meaningStatus());
  handle('setup:removeMeaning', () => setup.removeMeaning());

  // The vault connected to the person's AI tools through its MCP gate (services/mcp.ts, Settings): the lines to copy,
  // and Claude Code's own `claude mcp add`. Neither takes anything from the window: the vault is the one open now, the
  // Python and Claude Code the ones found here.
  handle('mcp:status', () => mcp.mcpStatus());
  handle('mcp:addToClaude', () => mcp.addToClaude());

  // A Hermes Agent on another machine as a chat engine (services/hermesChat.ts): its address set here, its key going in and never sent back.
  handle('hermes:status', () => hermes.hermesStatus());
  handle('hermes:save', (setup) => hermes.saveHermes(setup));
  handle('hermes:forget', () => hermes.forgetHermes());
  handle('hermes:test', () => hermes.testHermes());
  // The same server reached by a pairing code, with nothing installed (services/tailnet.ts, Settings › Eşitleme): the
  // code goes in once and is dropped; the window hears the connection's state and one sentence.
  handle('tailnet:status', () => tailnet.tailnetStatus());
  handle('tailnet:pair', (code) => tailnet.pairTailnet(code));
  handle('tailnet:forget', () => tailnet.forgetTailnet());
  tailnet.onTailnet((status) => broadcast('tailnet:status', status));

  // Cortex Browser's link (services/browserLink.ts): the window opens and closes it, hears how it is, answers for the
  // person when a browser first connects, and takes the leave back. The token goes to the browser alone; nothing of it is told here.
  handle('browserLink:status', () => browserLink.browserLinkStatus());
  handle('browserLink:setOn', (on) => browserLink.setBrowserLinkOn(on));
  handle('browserLink:decide', (allow) => browserLink.decidePairing(allow));
  handle('browserLink:allow', () => browserLink.allowBrowserFromSettings());
  handle('browserLink:unpair', () => browserLink.unpairBrowser());
  browserLink.onBrowserLink((status) => broadcast('browserLink:status', status));

  // Notes from the phone through the person's own Telegram bot (services/telegram.ts): a key goes in and is never sent back.
  handle('telegram:status', () => telegram.telegramStatus());
  handle('telegram:connect', (key) => telegram.connectTelegram(key));
  handle('telegram:pairAgain', () => telegram.pairTelegramAgain());
  handle('telegram:disconnect', () => telegram.disconnectTelegram());

  // The vault kept on GitHub (services/github.ts, Settings › Eşitleme): signed in with a code, a repository made or
  // picked, the vault joined to it. The tokens stay here; the window hears the account and the repository.
  handle('github:status', () => github.githubStatus());
  handle('github:start', () => github.startGithub());
  handle('github:openVerify', () => github.openVerify());
  handle('github:repos', () => github.githubRepos());
  handle('github:openInstall', () => github.openInstall());
  handle('github:create', (name) => github.createRepo(name));
  handle('github:connect', (fullName) => github.connectRepo(fullName));
  handle('github:disconnect', () => github.disconnectGithub());
  github.onGithub((status) => broadcast('github:status', status));

  // Pyn's daily work without a server (services/dailyWork.ts, Settings › Günlük işler): what is switched on, now, how it stands.
  handle('dailyWork:status', () => dailyWork.dailyStatus());
  handle('dailyWork:set', (patch) => dailyWork.setDailyWork(patch));
  handle('dailyWork:now', () => dailyWork.dailyNow());
  dailyWork.onDailyWork((status) => broadcast('dailyWork:status', status));

  // The person's projects (services/projects.ts, the Projects view): read by the engine; a file or folder only shown, a
  // release's installer opened when it is pressed for.
  handle('projects:list', () => projects.listProjects());
  handle('projects:open', (key) => projects.openProject(key));
  handle('projects:addFolder', () => projects.addProjectFolder(pickFolder));
  handle('projects:removeFolder', (folder) => projects.removeProjectFolder(folder));
  handle('projects:say', (key, choice) => projects.sayOfProject(key, choice));
  handle('projects:beginPlan', (key, goal) => projects.beginPlan(key, goal));
  handle('projects:draftPlan', (key, tool) => projects.draftPlan(key, tool));
  handle('projects:dropDraft', () => projects.dropDraft());
  handle('projects:savePlan', (key, text) => projects.savePlan(key, text));
  handle('projects:ruleProject', (key) => projects.ruleProject(key));
  handle('projects:reveal', (key, file) => projects.revealOfProject(key, file));
  handle('projects:revealPlan', (key) => projects.revealPlan(key));
  handle('projects:install', (key, link) => projects.installOfProject(key, link, (percent) => broadcast('projects:installing', { key, percent })));
  handle('projects:rule', () => projects.planRule());
  handle('projects:setRule', (on) => projects.setPlanRule(on));

  // The vault kept in step with its git remote (services/vaultSync.ts, Settings › Eşitleme): a switch, a status, now.
  handle('vaultSync:status', () => vaultSync.vaultSyncStatus());
  handle('vaultSync:setOn', (on) => vaultSync.setVaultSync(on));
  handle('vaultSync:now', () => vaultSync.syncVaultNow());
  handle('vaultSync:installGit', () => vaultSync.installVaultGit());
  vaultSync.onVaultSync((status) => broadcast('vaultSync:status', status));
  vaultSync.onVaultSyncTrouble((state, detail) => {
    const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);
    const lines = detail.join('\n');
    if (state === 'conflict') {
      notice({
        tone: 'error',
        title: say('Kasa eşitlemesi durdu: çakışma', 'Vault sync stopped: a conflict'),
        detail: say(
          `Bu bilgisayardaki ve sunucudaki notlar aynı yerde ayrıştı; hiçbir şey silinmedi. Pyn'e "kasa çakışmasını çöz" de.\n${lines}`,
          `The notes here and on the server changed in the same place; nothing was deleted. Ask Pyn to solve the vault conflict.\n${lines}`,
        ),
      });
    } else if (state === 'secret') {
      notice({
        tone: 'error',
        title: say('Kasa eşitlemesi durdu: notta sır olabilir', 'Vault sync stopped: a note may hold a secret'),
        detail: say(
          `Hiçbir şey gönderilmedi. Sırrı nottan sil; bir örnekse satıra sir-tarama:izin yaz.\n${lines}`,
          `Nothing was sent. Take the secret out of the note; if it is an example, write sir-tarama:izin on the line.\n${lines}`,
        ),
      });
    } else {
      notice({ tone: 'error', title: say('Kasa eşitlenemedi', 'The vault could not be synced'), detail: lines });
    }
  });
}

export function stopWatching(): void {
  vaultNotes.stopWatchingVault();
  dailyWork.stopDailyWork();
  // No CLI outlives the app, nor the Telegram listener. A turn still answering is stopped, not failed.
  chat.shutdownChats(true);
  void telegram.stopTelegram();
  tailnet.stopTailnet();
}
