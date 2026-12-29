import { useEffect, useRef, useState } from 'react';
import { ArrowUp, ChevronRight, CircleAlert, ExternalLink, FolderOpen, FolderPlus, GitPullRequest, Map as MapIcon, RefreshCw, Sparkles, X } from 'lucide-react';
import { messageOf } from '@shared/ipcError';
import { MEETING_GOES_TO, MEETING_TOOL_NAME, type MeetingTool } from '@shared/meeting';
import { askText, inGroup, newerThanRelease, type PlanDraft, type ProjectChoice, type ProjectFile, type ProjectGroup, type ProjectRow, type ProjectWhole, withoutRule } from '@shared/projects';
import { useChat } from '../chat/chatStore';
import { openNote } from '../chat/noteLinks';
import type { Key } from '../i18n';
import { useLanguage, useT } from '../i18n/useT';
import { useMeeting } from '../meeting/meetingStore';
import { useReadyTools } from '../meeting/meetingTools';
import { refusal, useApp } from '../store/app';
import { useView } from '../store/view';
import { Segments } from '../ui/settingsParts';
import { Button, inputClass, Spinner, Switch } from '../ui/ui';
import { rowOfChosen, useProjects } from './projectsStore';

/**
 * The person's projects (26 December: "ulan son exe nerede, hadi git yine sor"): on the left which are going on, waiting
 * or done; on the right one of them - where its last installer is, how far its plan has come, what waits on the person,
 * the mistakes still open, its tests on GitHub and its notes. Nobody fills it in: the engine reads it from the vault, the
 * project's folder and GitHub (electron/services/projects.ts). Linear's and Plane's health marks and Backstage's release
 * card gave it its shape; a board, sprints and a Gantt chart were left out, being work for whoever keeps them.
 */

const GROUPS: readonly ProjectGroup[] = ['active', 'waiting', 'done', 'all'];
const CHOICES: readonly Exclude<ProjectChoice, 'self'>[] = ['active', 'waiting', 'done', 'dropped'];

function useDay(): (day: string | null) => string {
  const language = useLanguage();
  return (day) => {
    if (!day) return '';
    const when = new Date(`${day}T12:00:00`);
    return when.toLocaleDateString(language === 'en' ? 'en-GB' : 'tr-TR', { day: 'numeric', month: 'long', ...(when.getFullYear() === new Date().getFullYear() ? {} : { year: 'numeric' }) });
  };
}

function useAgo(): (days: number | null) => string {
  const t = useT();
  return (days) => (days === null ? '' : days === 0 ? t('projects.today') : days === 1 ? t('projects.yesterday') : t('projects.ago', { count: days }));
}

/** Said with its words beside it: the colour alone tells nobody who cannot see it. */
function Dot({ one }: { one: ProjectRow }) {
  const tone = one.status === 'active' ? (one.attention.length ? 'bg-gold border border-darkDelegation' : 'bg-green-600') : one.status === 'waiting' ? 'bg-gold border border-darkDelegation' : 'bg-zinc-400';
  return <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${tone}`} aria-hidden />;
}

function Bar({ percent, label }: { percent: number; label: string }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-200" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <div className="h-full rounded-full bg-darkDelegation" style={{ width: `${percent}%` }} />
    </div>
  );
}

function ListRow({ one, current, onChoose }: { one: ProjectRow; current: boolean; onChoose: () => void }) {
  const t = useT();
  const ago = useAgo();
  const said =
    one.status === 'quiet' ? t('projects.quiet', { count: one.days ?? 0 })
    : one.plan?.next && one.status === 'active' ? t('projects.row.next', { next: one.plan.next })
    : one.tasks.open ? t('projects.row.tasks', { count: one.tasks.open })
    : one.statusFrom === 'others' ? t('projects.row.others')
    : one.repo ?? (one.notes ? t('projects.row.notes', { count: one.notes }) : '');
  return (
    <button
      type="button"
      onClick={onChoose}
      aria-current={current || undefined}
      className={`mb-2 block w-full rounded-xl border bg-paper-2 px-3 py-2.5 text-left transition-shadow ${current ? 'border-darkDelegation shadow-[3px_3px_0_0_var(--color-shadow)]' : 'border-zinc-200 hover:border-zinc-400'}`}
      data-project={one.key}
    >
      <span className="flex items-center gap-2">
        <Dot one={one} />
        <span className="min-w-0 flex-1 truncate text-[13.5px] font-semibold text-darkDelegation">{one.name}</span>
        <span className="shrink-0 text-[11px] tabular-nums text-zinc-500">{ago(one.days)}</span>
      </span>
      <span className="mt-0.5 block truncate text-[11.5px] text-zinc-500">
        {t(`projects.status.${one.status}`)}
        {said ? ` · ${said}` : ''}
      </span>
      {one.plan?.percent !== null && one.plan ? (
        <span className="mt-2 flex items-center gap-2">
          <Bar percent={one.plan.percent} label={t('projects.progress')} />
          <span className="shrink-0 text-[11px] tabular-nums text-zinc-500">
            {one.plan.done}/{one.plan.total}
          </span>
        </span>
      ) : null}
    </button>
  );
}

function Card({ title, children, data, wide = false }: { title: string; children: React.ReactNode; data: string; wide?: boolean }) {
  return (
    <section className={`min-w-0 rounded-2xl border border-zinc-200 bg-paper-2 px-4 py-3.5 ${wide ? '@3xl:col-span-2' : ''}`} data-project-card={data}>
      <h3 className="mb-1.5 text-[10px] font-black uppercase tracking-widest text-zinc-500">{title}</h3>
      {children}
    </section>
  );
}

const line = 'flex items-center gap-2.5 border-t border-zinc-100 py-2 text-[13px] text-zinc-700 first:border-t-0';
const act = 'ml-auto shrink-0 text-[12px] font-semibold text-darkDelegation underline underline-offset-2 hover:text-zinc-600';

/** A released program put on this computer from here: asked once more, then downloaded, checked and its installer opened. */
function Install({ project, file, link }: { project: ProjectWhole; file: ProjectFile; link: string }) {
  const t = useT();
  const toast = useApp((state) => state.toast);
  const [step, setStep] = useState<'rest' | 'sure' | number>('rest');
  useEffect(() => window.cortex.projects.onInstall((at) => setStep((now) => (typeof now === 'number' && at.key === project.key ? at.percent : now))), [project.key]);
  const same = Boolean(file.installed && file.version && file.installed === file.version);
  const install = async () => {
    setStep(0);
    try {
      await window.cortex.projects.install(project.key, link);
      toast({ tone: 'success', title: t('projects.install.opened', { name: project.name }) });
    } catch (err) {
      toast({ tone: 'error', title: t('projects.install.failed'), detail: refusal(messageOf(err)) });
    }
    setStep('rest');
  };
  if (typeof step === 'number') {
    return (
      <span className="ml-auto shrink-0 text-[12px] tabular-nums text-zinc-500" role="status" data-project-installing>
        {step < 100 ? t('projects.install.percent', { percent: String(step) }) : t('projects.install.opening')}
      </span>
    );
  }
  if (step === 'sure') {
    return (
      <span className="ml-auto flex shrink-0 items-baseline gap-2.5">
        <button type="button" autoFocus onClick={() => void install()} className="text-[12px] font-semibold text-darkDelegation underline underline-offset-2 hover:text-zinc-600" data-project-install="yes">
          {t('projects.install.sure')}
        </button>
        <button type="button" onClick={() => setStep('rest')} className="text-[12px] text-zinc-500 hover:text-zinc-700">
          {t('projects.install.no')}
        </button>
      </span>
    );
  }
  return (
    <span className="ml-auto flex shrink-0 items-baseline gap-2.5">
      {file.installed ? <span className="text-[11.5px] text-zinc-500">{same ? t('projects.install.same') : t('projects.install.has', { version: file.installed })}</span> : null}
      <button
        type="button"
        onClick={() => setStep('sure')}
        className={file.installed && !same ? 'rounded-md border border-darkDelegation bg-gold px-2.5 py-0.5 text-[12px] font-semibold text-onGold hover:bg-signal' : 'text-[12px] font-semibold text-darkDelegation underline underline-offset-2 hover:text-zinc-600'}
        data-project-install={same ? 'again' : file.installed ? 'update' : 'first'}
      >
        {t(same ? 'projects.install.again' : file.installed ? 'projects.install.update' : 'projects.install.first')}
      </button>
    </span>
  );
}

function FileRow({ project, file }: { project: ProjectWhole; file: ProjectFile }) {
  const t = useT();
  const day = useDay();
  const toast = useApp((state) => state.toast);
  const size = file.size && file.size >= 1_000_000 ? `${Math.round(file.size / 1_000_000)} MB` : '';
  const said = [t(`projects.where.${file.where}`), file.version, day(file.day), size, file.branch ? t('projects.file.branch', { branch: file.branch }) : ''].filter(Boolean).join(' · ');
  const show = async () => {
    try {
      await window.cortex.projects.reveal(project.key, file.path ?? undefined);
    } catch (err) {
      toast({ tone: 'error', title: t('projects.file.gone'), detail: messageOf(err) });
    }
  };
  return (
    <li className="flex items-baseline gap-2.5 py-0.5 text-[12.5px] text-zinc-600" data-project-file={`${file.where}:${file.kind}`}>
      <span className="min-w-0 truncate" title={file.name}>
        {said}
      </span>
      {file.installs && file.link ? (
        <Install project={project} file={file} link={file.link} />
      ) : file.link ? (
        <a href={file.link} target="_blank" rel="noreferrer" className={act} title={file.where === 'build' ? t('projects.file.signIn') : undefined}>
          {t('projects.file.get')}
        </a>
      ) : (
        <button type="button" onClick={() => void show()} className={act}>
          {t('projects.file.show')}
        </button>
      )}
    </li>
  );
}

function Files({ project }: { project: ProjectWhole }) {
  const t = useT();
  const day = useDay();
  const newer = newerThanRelease(project.files);
  const { github } = project;
  return (
    <Card title={t('projects.files')} data="files">
      {project.files.length ? (
        <ul>
          {[...new Set(project.files.map((file) => file.kind))].map((kind) => (
            <li key={kind} className="border-t border-zinc-100 py-2 first:border-t-0 first:pt-0.5">
              <p className="text-[13px] font-semibold text-darkDelegation">{t(`projects.kind.${kind}`)}</p>
              <ul>
                {project.files.filter((file) => file.kind === kind).map((file) => (
                  <FileRow key={file.link ?? file.path} project={project} file={file} />
                ))}
              </ul>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-[12.5px] text-zinc-500">{t(project.folder || project.repo ? 'projects.files.none' : 'projects.files.nowhere')}</p>
      )}
      {newer && github?.release ? (
        <p className="mt-2 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-2 text-[12px] text-darkDelegation" data-project-newer>
          {t('projects.files.newer', { version: github.release.version, day: day(newer.day) })}{' '}
          <a href={github.release.link} target="_blank" rel="noreferrer" className="font-semibold underline underline-offset-2">
            {t('projects.files.releases')}
          </a>
        </p>
      ) : null}
      {github && github.state !== 'ok' ? <p className="mt-2 text-[11.5px] text-zinc-500">{t(`projects.github.${github.state}`)}</p> : null}
      {github?.old ? <p className="mt-2 text-[11.5px] text-zinc-500">{t('projects.github.old')}</p> : null}
    </Card>
  );
}

/**
 * The plan of a project begun without one, worked out by the person's own model from the commits, the README and the
 * files (electron/services/projects.ts). What comes back is shown to be read and changed first: it was written from what
 * the commits say, and nobody has tried whether that works.
 */
function PlanDrafting({ project, onOpen }: { project: ProjectWhole; onOpen: (open: boolean) => void }) {
  const t = useT();
  const toast = useApp((state) => state.toast);
  const tools = useReadyTools();
  const usual = useMeeting((state) => state.prefs.tool);
  const [picked, setPicked] = useState<MeetingTool | null>(null);
  const [state, setState] = useState<'idle' | 'asking' | 'saving'>('idle');
  const [draft, setDraft] = useState<PlanDraft | null>(null);
  const [text, setText] = useState('');
  const tool = [picked, usual, tools[0]].find((one) => one && tools.includes(one)) ?? null;
  const gone = useRef(false);
  useEffect(() => {
    gone.current = false;
    // Another project opened, or the tab left for good: nobody waits for the answer.
    return () => {
      gone.current = true;
      void window.cortex.projects.dropDraft();
    };
  }, []);
  const show = (next: PlanDraft | null) => {
    setDraft(next);
    setText(next?.text ?? '');
    onOpen(next !== null);
  };
  const ask = async () => {
    if (!tool) return;
    setState('asking');
    try {
      const next = await window.cortex.projects.draftPlan(project.key, tool);
      if (!gone.current) show(next);
    } catch (err) {
      if (!gone.current && !/draft was given up/.test(messageOf(err))) toast({ tone: 'error', title: t('projects.draft.failed'), detail: messageOf(err) });
    } finally {
      if (!gone.current) setState('idle');
    }
  };
  const save = async () => {
    setState('saving');
    try {
      await useProjects.getState().savePlan(project.key, text);
      toast({ tone: 'success', title: t('projects.draft.saved'), detail: t('projects.rule.commit') });
      onOpen(false);
    } catch (err) {
      toast({ tone: 'error', title: t('projects.plan.failed'), detail: messageOf(err) });
      setState('idle');
    }
  };
  if (draft) {
    return (
      <div data-project-draft>
        <p className="text-[12.5px] leading-relaxed text-zinc-700">{t('projects.draft.look', { done: draft.done, total: draft.total, count: draft.commits })}</p>
        <textarea value={text} onChange={(event) => setText(event.target.value)} spellCheck={false} aria-label={t('projects.progress')} className={`${inputClass} mt-2 h-80 resize-y py-2.5 font-mono text-[12px] leading-relaxed`} data-project-draft-text />
        <div className="mt-2.5 flex justify-end gap-2">
          <Button onClick={() => show(null)} disabled={state === 'saving'} data-project-draft-drop>
            {t('projects.draft.drop')}
          </Button>
          <Button tone="primary" onClick={() => void save()} disabled={state === 'saving' || !text.trim()} data-project-draft-save>
            {t('projects.draft.save')}
          </Button>
        </div>
      </div>
    );
  }
  return (
    <div className="mt-2.5" data-project-drafting={state}>
      {state === 'asking' ? (
        <div className="flex items-center gap-2 text-[12.5px] text-zinc-600">
          <Spinner />
          <span className="min-w-0 flex-1">{t('projects.draft.asking', { tool: tool ? MEETING_TOOL_NAME[tool] : '' })}</span>
          <Button className="h-8 shrink-0" onClick={() => void window.cortex.projects.dropDraft()}>
            {t('projects.draft.drop')}
          </Button>
        </div>
      ) : tool ? (
        <>
          {tools.length > 1 ? (
            <div className="mb-2 overflow-x-auto">
              <Segments<MeetingTool> label={t('projects.draft.who')} data="project-draft-tool" chosen={tool} onChoose={setPicked} options={tools.map((id) => ({ id, label: MEETING_TOOL_NAME[id] }))} />
            </div>
          ) : null}
          <Button tone="primary" className="w-full" onClick={() => void ask()} data-project-draft-ask={tool}>
            <Sparkles size={14} />
            {t('projects.draft.ask', { tool: MEETING_TOOL_NAME[tool] })}
          </Button>
          <p className="mt-1.5 text-[11.5px] leading-relaxed text-zinc-500">{MEETING_GOES_TO[tool] ? t('projects.draft.goes', { who: MEETING_GOES_TO[tool] ?? '' }) : t('projects.draft.stays')}</p>
        </>
      ) : (
        <button type="button" className={act.replace('ml-auto ', '')} onClick={() => useChat.getState().openAuth()} data-project-draft-add>
          {t('projects.draft.add')}
        </button>
      )}
    </div>
  );
}

/** Whether the project itself carries the rule: the Claude of the cloud, the phone and another computer sees only that. */
function ProjectRule({ project }: { project: ProjectWhole }) {
  const t = useT();
  const toast = useApp((state) => state.toast);
  const [busy, setBusy] = useState(false);
  if (!project.folder || project.rule === null) return null;
  if (project.rule === 'on') {
    return (
      <p className="mt-2.5 border-t border-zinc-100 pt-2 text-[11.5px] leading-relaxed text-zinc-500" data-project-rule="on">
        {t('projects.rule.here')}
      </p>
    );
  }
  const write = async () => {
    setBusy(true);
    try {
      await useProjects.getState().ruleProjects([project.key]);
      toast({ tone: 'success', title: t('projects.rule.written'), detail: t('projects.rule.commit') });
    } catch (err) {
      toast({ tone: 'error', title: t('projects.rule.failed'), detail: messageOf(err) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mt-2.5 flex items-center gap-3 border-t border-zinc-100 pt-2" data-project-rule={project.rule}>
      <p className="min-w-0 flex-1 text-[11.5px] leading-relaxed text-zinc-500">{t(project.rule === 'old' ? 'projects.rule.here.old' : 'projects.rule.here.off')}</p>
      <Button className="h-8 shrink-0" onClick={() => void write()} disabled={busy} data-project-rule-write>
        {t(project.rule === 'old' ? 'projects.rule.here.update' : 'projects.rule.here.write')}
      </Button>
    </div>
  );
}

const ASKED = 'cortex.projects.ruleAsked';
const wasAsked = (): boolean => {
  try {
    return localStorage.getItem(ASKED) === '1';
  } catch {
    return true;
  }
};

/** Asked once, where the projects are first seen: the switch under the list was not found by the person it was made for. */
function RuleAsk() {
  const t = useT();
  const toast = useApp((state) => state.toast);
  const rule = useProjects((state) => state.rule);
  const [asked, setAsked] = useState(wasAsked);
  if (!rule || rule.on || asked) return null;
  const answer = async (yes: boolean) => {
    try {
      if (yes) await useProjects.getState().setRule(true);
      localStorage.setItem(ASKED, '1');
      setAsked(true);
    } catch (err) {
      toast({ tone: 'error', title: t('projects.rule.failed'), detail: messageOf(err) });
    }
  };
  return (
    <div className="mx-6 mt-5 flex flex-wrap items-center gap-3 rounded-2xl border border-amber-300 bg-amber-50 px-4 py-3" data-projects-rule-ask>
      <div className="min-w-0 flex-1 basis-72">
        <p className="text-[13.5px] font-semibold text-darkDelegation">{t('projects.rule.ask')}</p>
        <p className="mt-0.5 text-[12px] leading-relaxed text-zinc-600">{t('projects.rule.ask.why')}</p>
      </div>
      <Button onClick={() => void answer(false)} data-projects-rule-no>
        {t('projects.rule.ask.no')}
      </Button>
      <Button tone="primary" onClick={() => void answer(true)} data-projects-rule-yes>
        {t('projects.rule.ask.yes')}
      </Button>
    </div>
  );
}

function Plan({ project }: { project: ProjectWhole }) {
  const t = useT();
  const toast = useApp((state) => state.toast);
  const [goal, setGoal] = useState('');
  const [busy, setBusy] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const { plan } = project;
  const begin = async () => {
    setBusy(true);
    try {
      await useProjects.getState().beginPlan(project.key, goal);
      setGoal('');
      toast({ tone: 'success', title: t('projects.plan.begun'), detail: t('projects.plan.begun.next') });
    } catch (err) {
      toast({ tone: 'error', title: t('projects.plan.failed'), detail: messageOf(err) });
    } finally {
      setBusy(false);
    }
  };
  const open = async () => {
    try {
      await window.cortex.projects.revealPlan(project.key);
    } catch (err) {
      toast({ tone: 'error', title: t('projects.plan.failed'), detail: messageOf(err) });
    }
  };
  if (!plan) {
    return (
      <Card title={t('projects.progress')} data="plan" wide={drafting}>
        {drafting ? null : <p className="text-[12.5px] leading-relaxed text-zinc-500">{t(project.folder ? 'projects.plan.none' : 'projects.plan.noFolder')}</p>}
        {project.folder ? <PlanDrafting project={project} onOpen={setDrafting} /> : null}
        {project.folder && !drafting ? (
          <form
            className="mt-3 flex gap-2 border-t border-zinc-100 pt-3"
            onSubmit={(event) => {
              event.preventDefault();
              if (goal.trim() && !busy) void begin();
            }}
          >
            <input value={goal} onChange={(event) => setGoal(event.target.value)} maxLength={300} placeholder={t('projects.plan.goal')} aria-label={t('projects.plan.goal')} className={inputClass} data-project-goal />
            <Button type="submit" disabled={!goal.trim() || busy} className="shrink-0" data-project-begin>
              {t('projects.plan.begin')}
            </Button>
          </form>
        ) : null}
      </Card>
    );
  }
  const current = project.phases.findIndex((phase) => phase.done < phase.total);
  return (
    <Card title={t('projects.progress')} data="plan" wide={drafting}>
      {plan.percent === null ? (
        <>
          {drafting ? null : <p className="text-[12.5px] text-zinc-500">{t('projects.plan.empty')}</p>}
          {project.later || project.problems.length || project.phases.length || project.written ? null : <PlanDrafting project={project} onOpen={setDrafting} />}
        </>
      ) : (
        <>
          <div className="flex items-baseline gap-2" data-project-share={plan.percent}>
            <span className="text-[26px] font-bold leading-none text-darkDelegation [font-family:var(--font-display)]">
              {plan.done} / {plan.total}
            </span>
            <span className="text-[12.5px] text-zinc-500">{t('projects.plan.done', { percent: plan.percent })}</span>
          </div>
          <div className="mt-2">
            <Bar percent={plan.percent} label={t('projects.progress')} />
          </div>
          <ul className="mt-2.5">
            {project.phases.map((phase, at) => (
              <li key={at}>
                {/* The phase being worked on is open; the rest a click away. */}
                <details open={at === current} className="group" data-project-phase={at}>
                  <summary className="flex cursor-pointer list-none items-baseline gap-2 rounded py-0.5 text-[12.5px] hover:text-darkDelegation">
                    <ChevronRight size={11} className="shrink-0 self-center text-zinc-400 transition-transform group-open:rotate-90" aria-hidden />
                    <span className={`min-w-0 flex-1 truncate ${phase.done === phase.total ? 'text-zinc-500' : 'font-semibold text-darkDelegation'}`}>{phase.name || t('projects.plan.unnamed')}</span>
                    <span className="shrink-0 tabular-nums text-zinc-500">
                      {phase.done}/{phase.total}
                    </span>
                  </summary>
                  <ul className="pb-1.5 pl-5">
                    {phase.lines.map((one, n) => (
                      <li key={n} className={`flex items-baseline gap-2 py-0.5 text-[12px] ${one.state === 'done' || one.state === 'dropped' ? 'text-zinc-500' : 'text-zinc-700'}`}>
                        <span className="shrink-0" role="img" aria-label={t(`projects.line.${one.state}`)} title={t(`projects.line.${one.state}`)}>
                          {one.state === 'done' ? '✓' : one.state === 'dropped' ? '–' : one.state === 'begun' ? '◐' : '○'}
                        </span>
                        <span className={`min-w-0 ${one.state === 'dropped' ? 'line-through' : ''}`}>
                          {one.text}
                          {one.steps ? <span className="text-zinc-500"> ({one.steps[0]}/{one.steps[1]})</span> : null}
                        </span>
                      </li>
                    ))}
                  </ul>
                </details>
              </li>
            ))}
          </ul>
          {plan.next ? (
            <p className="mt-2 text-[12.5px] text-zinc-700">
              <span className="font-semibold text-darkDelegation">{t('projects.plan.next')}</span> {plan.next}
            </p>
          ) : null}
        </>
      )}
      {project.releases.length ? (
        <details className="mt-2 text-[12.5px]" data-project-releases={project.releases.length}>
          <summary className="cursor-pointer font-semibold text-zinc-700">{t('projects.plan.releases')}</summary>
          <ul className="mt-1 space-y-1 text-zinc-600">
            {project.releases.map((one, at) => (
              <li key={at}>
                {one.text}
                {one.day ? <span className="text-zinc-400"> · {one.day}</span> : null}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {project.attention.includes('stalePlan') ? <p className="mt-2 text-[12px] text-red-700">{t('projects.plan.stale', { count: plan.behind ?? 0 })}</p> : null}
      <p className="mt-2 flex items-center gap-3 text-[11.5px] text-zinc-500">
        {project.later ? t('projects.plan.later', { count: project.later }) : null}
        <button type="button" onClick={() => void open()} className={act} data-project-plan-open>
          {t('projects.plan.open')}
        </button>
      </p>
      <ProjectRule project={project} />
    </Card>
  );
}

function Waiting({ project }: { project: ProjectWhole }) {
  const t = useT();
  const day = useDay();
  const waiting = project.plan?.waiting ?? [];
  if (!waiting.length && !project.taskList.length) return null;
  return (
    <Card title={t('projects.waiting')} data="waiting">
      <ul>
        {waiting.map((one, at) => (
          <li key={`p${at}`} className={line}>
            <span className="min-w-0">
              <span className="block text-darkDelegation">{one.text}</span>
              <span className="block text-[11.5px] text-zinc-500">{t('projects.waiting.for', { who: one.who })}</span>
            </span>
          </li>
        ))}
        {project.taskList.slice(0, 8).map((task) => (
          <li key={task.path} className={line}>
            <button type="button" onClick={() => openNote(task.path, true)} className="min-w-0 flex-1 text-left hover:text-darkDelegation" data-project-task={task.path}>
              {task.title}
            </button>
            {task.due ? <span className="shrink-0 text-[11.5px] tabular-nums text-zinc-500">{day(task.due)}</span> : null}
          </li>
        ))}
      </ul>
      {project.taskList.length > 8 ? <p className="text-[11.5px] text-zinc-500">{t('projects.more', { count: project.taskList.length - 8 })}</p> : null}
    </Card>
  );
}

function Health({ project }: { project: ProjectWhole }) {
  const t = useT();
  const day = useDay();
  const open = project.problems.filter((one) => one.open);
  const { checks, pulls } = project.github ?? { checks: null, pulls: null };
  if (!open.length && !project.unguarded && !checks && !pulls) return null;
  return (
    <Card title={t('projects.health')} data="health">
      <ul>
        {open.map((one, at) => (
          <li key={at} className={line} data-project-problem>
            <CircleAlert size={14} className="shrink-0 text-red-700" />
            <span className="min-w-0">
              {one.text}
              {one.kind ? <span className="text-zinc-500"> ({t(`projects.problem.${one.kind}`)})</span> : null}
            </span>
          </li>
        ))}
        {project.unguarded ? <li className={line}>{t('projects.problem.unguarded', { count: project.unguarded })}</li> : null}
        {checks ? (
          <li className={line} data-project-checks={checks.state}>
            <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${checks.state === 'broken' ? 'bg-red-600' : checks.state === 'passed' ? 'bg-green-600' : 'bg-zinc-400'}`} aria-hidden />
            <span className="min-w-0">
              {t(`projects.checks.${checks.state}`)}
              {checks.broken.length ? <span className="text-zinc-500"> · {checks.broken.join(', ')}</span> : null}
              {checks.day ? <span className="text-zinc-500"> · {day(checks.day)}</span> : null}
            </span>
            <a href={checks.link} target="_blank" rel="noreferrer" className={act}>
              {t('projects.open')}
            </a>
          </li>
        ) : null}
        {pulls?.open ? (
          <li className={line}>
            <GitPullRequest size={14} className="shrink-0 text-zinc-500" />
            <span className="min-w-0">
              {t('projects.pulls', { count: pulls.open })}
              {pulls.bots ? <span className="text-zinc-500"> · {t('projects.pulls.bots', { count: pulls.bots })}</span> : null}
            </span>
            <a href={pulls.link} target="_blank" rel="noreferrer" className={act}>
              {t('projects.open')}
            </a>
          </li>
        ) : null}
      </ul>
    </Card>
  );
}

/** A question about the project, asked of Pyn in a new chat with what this screen knows, so any model answers from it. */
function Ask({ project }: { project: ProjectWhole }) {
  const t = useT();
  const language = useLanguage();
  const [text, setText] = useState('');
  const ask = async (question: string) => {
    if (!question.trim()) return;
    const chat = useChat.getState();
    const said = askText(project, question.trim(), language);
    await chat.select(null);
    chat.setDraft('new', said); // kept in the field if it cannot be sent
    useView.getState().setView('pyn');
    setText('');
    await chat.send(said);
  };
  return (
    <div className="mt-4">
      <form
        className="flex items-center gap-2 rounded-2xl border border-darkDelegation/40 bg-paper-2 py-1.5 pl-4 pr-1.5 focus-within:border-darkDelegation"
        onSubmit={(event) => {
          event.preventDefault();
          void ask(text);
        }}
      >
        <input value={text} onChange={(event) => setText(event.target.value)} maxLength={2000} placeholder={t('projects.ask', { name: project.name })} aria-label={t('projects.ask', { name: project.name })} className="h-8 min-w-0 flex-1 bg-transparent text-[13px] text-darkDelegation outline-none placeholder:text-zinc-500" data-project-ask />
        <button type="submit" disabled={!text.trim()} aria-label={t('projects.ask.send')} title={t('projects.ask.send')} className="flex h-8 w-8 items-center justify-center rounded-full bg-darkDelegation text-paper disabled:opacity-30">
          <ArrowUp size={15} />
        </button>
      </form>
      <div className="mt-2 flex flex-wrap gap-2">
        {(['left', 'brief', 'wrong'] as const).map((one) => (
          <button key={one} type="button" onClick={() => void ask(t(`projects.ask.${one}`))} className="rounded-full border border-zinc-200 bg-paper-2 px-3 py-1 text-[11.5px] font-semibold text-zinc-600 hover:border-darkDelegation hover:text-darkDelegation">
            {t(`projects.ask.${one}`)}
          </button>
        ))}
      </div>
    </div>
  );
}

function Detail({ row, whole }: { row: ProjectRow; whole: ProjectWhole | null }) {
  const t = useT();
  const ago = useAgo();
  const toast = useApp((state) => state.toast);
  const error = useProjects((state) => state.wholeError);
  const say = async (choice: ProjectChoice) => {
    try {
      await useProjects.getState().say(row.key, choice);
    } catch (err) {
      toast({ tone: 'error', title: t('projects.say.failed'), detail: messageOf(err) });
    }
  };
  const folder = async () => {
    try {
      await window.cortex.projects.reveal(row.key);
    } catch (err) {
      toast({ tone: 'error', title: t('projects.file.gone'), detail: messageOf(err) });
    }
  };
  const chip = 'inline-flex items-center gap-1.5 rounded-full border border-zinc-200 bg-paper-2 px-2.5 py-1 text-[11.5px] font-semibold text-zinc-600';
  return (
    <div className="@container mx-auto max-w-5xl px-7 py-6" data-project-open={row.key}>
      <h2 className="text-[28px] font-bold leading-tight text-darkDelegation [font-family:var(--font-display)]">{row.name}</h2>
      {whole?.plan?.goal ? <p className="mt-1 max-w-2xl text-[13px] text-zinc-600">{whole.plan.goal}</p> : null}
      {whole?.now ? <p className="mt-1.5 max-w-2xl text-[13px] text-zinc-800" data-project-now>{whole.now}</p> : null}
      <div className="mt-2.5 flex flex-wrap items-center gap-2">
        {row.statusFrom === 'plan' ? (
          <span className={chip} title={t('projects.status.byPlan', { file: row.plan?.file ?? '' })}>
            <Dot one={row} />
            {t(`projects.status.${row.status}`)}
          </span>
        ) : (
          <label className={`${chip} hover:border-darkDelegation`}>
            <Dot one={row} />
            <select
              value={row.statusFrom === 'choice' ? row.status : 'self'}
              onChange={(event) => void say(event.target.value as ProjectChoice)}
              aria-label={t('projects.status')}
              className="cursor-pointer bg-transparent font-semibold outline-none"
              data-project-status={row.status}
            >
              <option value="self">{row.statusFrom === 'choice' ? t('projects.status.self') : t(`projects.status.${row.status}`)}</option>
              {CHOICES.map((one) => (
                <option key={one} value={one}>
                  {t(`projects.status.${one}`)}
                </option>
              ))}
            </select>
          </label>
        )}
        {row.repo ? (
          <a href={`https://github.com/${row.repo}`} target="_blank" rel="noreferrer" className={`${chip} hover:border-darkDelegation hover:text-darkDelegation`}>
            {row.repo}
            <ExternalLink size={11} />
          </a>
        ) : null}
        {row.folder ? (
          <button type="button" onClick={() => void folder()} title={row.folder} className={`${chip} hover:border-darkDelegation hover:text-darkDelegation`} data-project-folder>
            <FolderOpen size={12} />
            {t('projects.folder.open')}
          </button>
        ) : null}
        {row.days !== null ? <span className="text-[11.5px] text-zinc-500">{t('projects.last', { when: ago(row.days) })}</span> : null}
      </div>
      {row.status === 'quiet' ? (
        <div className="mt-4 flex flex-wrap items-center gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2.5" data-project-quiet>
          <span className="mr-2 text-[13px] text-darkDelegation">{t(row.days === null ? 'projects.quiet.askPlain' : 'projects.quiet.ask', { count: row.days ?? 0 })}</span>
          {CHOICES.map((one) => (
            <button key={one} type="button" onClick={() => void say(one)} className="rounded-full border border-darkDelegation/30 bg-paper-2 px-3 py-1 text-[11.5px] font-semibold text-darkDelegation hover:border-darkDelegation" data-project-say={one}>
              {t(`projects.status.${one}`)}
            </button>
          ))}
        </div>
      ) : null}
      {error ? (
        <p className="mt-5 text-[13px] text-red-700" role="alert">
          {refusal(error)}
        </p>
      ) : !whole ? (
        <div className="mt-10 flex items-center justify-center gap-2 text-[12.5px] text-zinc-500">
          <Spinner />
          {t(row.repo ? 'projects.reading.github' : 'projects.reading')}
        </div>
      ) : (
        <>
          <div className="mt-4 grid grid-cols-1 gap-3.5 @3xl:grid-cols-2">
            <Files project={whole} />
            <Plan project={whole} />
            <Waiting project={whole} />
            <Health project={whole} />
            {whole.noteList.length ? (
              <Card title={t('projects.notes')} data="notes" wide>
                <div className="flex flex-wrap gap-1.5 pt-0.5">
                  {whole.noteList.slice(0, 12).map((note) => (
                    <button key={note.path} type="button" onClick={() => openNote(note.path, true)} title={note.path} className="max-w-64 truncate rounded-full border border-zinc-200 px-2.5 py-1 text-[11.5px] text-zinc-600 hover:border-darkDelegation hover:text-darkDelegation" data-project-note={note.path}>
                      {note.title}
                    </button>
                  ))}
                  {whole.noteList.length > 12 ? <span className="self-center text-[11.5px] text-zinc-500">{t('projects.more', { count: whole.noteList.length - 12 })}</span> : null}
                </div>
              </Card>
            ) : null}
          </div>
          <Ask project={whole} />
        </>
      )}
    </div>
  );
}

function Folders() {
  const t = useT();
  const toast = useApp((state) => state.toast);
  const folders = useProjects((state) => state.list?.folders) ?? [];
  const rule = useProjects((state) => state.rule);
  const projects = useProjects((state) => state.list?.projects);
  const missing = withoutRule(projects ?? []);
  const writeAll = async () => {
    const done = await useProjects.getState().ruleProjects(missing.map((one) => one.key));
    toast({ tone: 'success', title: t('projects.rule.written.count', { count: done }), detail: t('projects.rule.commit') });
  };
  const run = async (work: () => Promise<void>, failed: Key) => {
    try {
      await work();
    } catch (err) {
      toast({ tone: 'error', title: t(failed), detail: messageOf(err) });
    }
  };
  return (
    <div className="mt-4 border-t border-zinc-100 pt-3">
      <h3 className="px-1 text-[10px] font-black uppercase tracking-widest text-zinc-500">{t('projects.folders')}</h3>
      {folders.length ? null : <p className="px-1 pt-1 text-[11.5px] leading-relaxed text-zinc-500">{t('projects.folders.why')}</p>}
      <ul className="pt-1">
        {folders.map((folder) => (
          <li key={folder} className="group flex items-center gap-1 rounded-md px-1 py-0.5 text-[11.5px] text-zinc-600">
            <span className="min-w-0 flex-1 truncate" title={folder}>
              {folder}
            </span>
            <button type="button" onClick={() => void run(() => useProjects.getState().removeFolder(folder), 'projects.folders.failed')} aria-label={t('projects.folders.remove', { folder })} title={t('projects.folders.remove', { folder })} className="rounded p-0.5 text-zinc-400 hover:bg-zinc-100 hover:text-darkDelegation" data-projects-remove-folder>
              <X size={12} />
            </button>
          </li>
        ))}
      </ul>
      <Button className="mt-1.5 h-8 w-full" onClick={() => void run(() => useProjects.getState().addFolder(), 'projects.folders.failed')} data-projects-add-folder>
        <FolderPlus size={13} />
        {t('projects.folders.add')}
      </Button>
      {rule ? (
        <div className="mt-3" title={rule.file}>
          <Switch checked={rule.on} onChange={(on) => void run(() => useProjects.getState().setRule(on), 'projects.rule.failed')} label={t('projects.rule')} hint={t('projects.rule.hint')} data-projects-rule={rule.on} />
          {rule.outdated ? (
            <Button className="mt-1 h-8 w-full" onClick={() => void run(() => useProjects.getState().setRule(true), 'projects.rule.failed')}>
              {t('projects.rule.update')}
            </Button>
          ) : null}
        </div>
      ) : null}
      {missing.length ? (
        <div className="mt-3 px-1" data-projects-rule-missing={missing.length}>
          <p className="text-[11.5px] leading-relaxed text-zinc-500">{t('projects.rule.missing', { count: missing.length })}</p>
          <Button className="mt-1.5 h-8 w-full" onClick={() => void run(writeAll, 'projects.rule.failed')} title={missing.map((one) => one.name).join(', ')} data-projects-rule-all>
            {t('projects.rule.missing.write')}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

export function ProjectsView({ visible }: { visible: boolean }) {
  const t = useT();
  const { list, error, loading, group, whole } = useProjects();
  const row = useProjects(rowOfChosen);
  const vault = useApp((state) => state.vault.vault);
  const vaultSeq = useApp((state) => state.vaultSeq);

  useEffect(() => useProjects.getState().forget(), [vault, vaultSeq]);
  // Read whenever it is shown: a plan is ticked by whoever works in the project, not here.
  useEffect(() => {
    if (visible) void useProjects.getState().refresh();
  }, [visible, vault, vaultSeq]);

  const projects = list?.projects ?? [];
  const rows = inGroup(projects, group);
  return (
    <div className="flex h-full min-h-0" data-projects-view>
      <aside className="flex w-80 shrink-0 flex-col border-r border-zinc-100">
        <div className="flex items-center gap-2 px-4 pb-2 pt-4">
          <h1 className="text-[22px] font-bold leading-none text-darkDelegation [font-family:var(--font-display)]">{t('projects.title')}</h1>
          <button type="button" onClick={() => void useProjects.getState().refresh()} disabled={loading} aria-label={t('projects.refresh')} title={t('projects.refresh')} data-projects-refresh className="ml-auto rounded-md p-1.5 text-zinc-400 hover:bg-zinc-100 hover:text-darkDelegation">
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
          </button>
        </div>
        <div className="px-3 pb-2">
          <Segments options={GROUPS.map((one) => ({ id: one, label: `${t(`projects.group.${one}`)} ${inGroup(projects, one).length}` }))} chosen={group} onChoose={(one) => useProjects.getState().setGroup(one)} label={t('projects.title')} data="projects-group" />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-4 pt-1">
          {error ? (
            <p className="px-1 text-[12.5px] text-red-700" role="alert" data-projects-error>
              {refusal(error)}
            </p>
          ) : !list ? (
            <div className="flex justify-center py-8">
              <Spinner />
            </div>
          ) : rows.length ? (
            rows.map((one) => <ListRow key={one.key} one={one} current={one.key === row?.key} onChoose={() => void useProjects.getState().choose(one.key)} />)
          ) : (
            <p className="px-1 py-3 text-[12.5px] leading-relaxed text-zinc-500">{t(projects.length ? 'projects.none.here' : 'projects.none')}</p>
          )}
          {list ? <Folders /> : null}
        </div>
      </aside>
      <div className="min-w-0 flex-1 overflow-y-auto">
        {list ? <RuleAsk /> : null}
        {row ? (
          <Detail key={row.key} row={row} whole={whole?.key === row.key ? whole : null} />
        ) : list ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 p-8 text-center">
            <MapIcon size={28} className="text-zinc-400" />
            <p className="max-w-sm text-[13px] leading-relaxed text-zinc-500">{t('projects.empty')}</p>
          </div>
        ) : null}
      </div>
    </div>
  );
}
