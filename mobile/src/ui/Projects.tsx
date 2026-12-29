import { type ReactNode, useCallback, useEffect, useState } from 'react';
import { Browser } from '@capacitor/browser';
import {
  Archive,
  ArrowLeft,
  ChevronRight,
  CircleCheck,
  CircleDot,
  CircleMinus,
  CircleX,
  Download,
  ExternalLink,
  FolderGit2,
  GitCommitHorizontal,
  GitPullRequest,
  GitPullRequestDraft,
  Hourglass,
  Lock,
  RefreshCw,
  Tag,
} from 'lucide-react';
import { GITHUB_APP, GithubError } from '../lib/github';
import { type Project, type ProjectList, type ProjectStatus, type Run, type Share, ago, keptShares, listProjects, missingPermissions, projectStatus, readShares, runState } from '../lib/projects';
import type { Item, Phase, Roadmap } from '../lib/roadmap';
import { canUpdate } from '../lib/update';
import { Banner, Button, Spinner } from './kit';
import { InstallProject } from './InstallProject';

/**
 * The person's projects on GitHub, followed from the phone (lib/projects): the list, newest push first, each with how
 * far its plan is, and for one project the plan itself (YOL-HARITASI.md), its CI, last release, open pull requests and issues, and last commits. Read only; a tap opens the thing on
 * GitHub. Code is written elsewhere: here the person sees where each project stands.
 */

const open = (url: string) => void Browser.open({ url });

/** Where the App's owner adds the read permissions a part needs. */
const PERMISSIONS_URL = `https://github.com/settings/apps/${GITHUB_APP.slug}/permissions`;

function problem(err: unknown): string {
  if (err instanceof GithubError) {
    if (err.status === 0) return 'GitHub’a ulaşılamadı: internet bağlantını kontrol et.';
    if (err.status === 401) return 'GitHub oturumu düştü: Ayarlar’dan çıkıp yeniden giriş yap.';
    if (/rate limit/i.test(err.message)) return 'GitHub bu saat için istek sınırına geldi; biraz sonra yeniden dene.';
    return `GitHub: ${err.message}`;
  }
  return err instanceof Error ? err.message : 'Projeler okunamadı.';
}

function RunIcon({ run }: { run: Pick<Run, 'status' | 'conclusion'> }) {
  const state = runState(run);
  if (state === 'ok') return <CircleCheck size={18} className="shrink-0 text-good" />;
  if (state === 'failed') return <CircleX size={18} className="shrink-0 text-bad" />;
  if (state === 'running') return <CircleDot size={18} className="shrink-0 animate-pulse text-warn" />;
  return <CircleMinus size={18} className="shrink-0 text-dim" />;
}

function Chip({ children, tone = 'muted' }: { children: ReactNode; tone?: 'muted' | 'menekse' | 'bad' }) {
  const colours = tone === 'menekse' ? 'bg-menekse/12 text-menekse' : tone === 'bad' ? 'bg-bad/12 text-bad' : 'bg-panel-2 text-muted';
  return <span className={`flex items-center gap-1 rounded-full px-2 py-0.5 ${colours}`}>{children}</span>;
}

function Section({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <section>
      <p className="label mb-2 text-muted">
        {title}
        {count === undefined ? '' : ` · ${count}`}
      </p>
      {children}
    </section>
  );
}

function Rows({ children }: { children: ReactNode }) {
  return <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-paper-2">{children}</ul>;
}

function Row({ url, icon, title, below }: { url: string; icon: ReactNode; title: ReactNode; below?: ReactNode }) {
  return (
    <li>
      <button type="button" onClick={() => open(url)} className="flex w-full items-start gap-3 px-3.5 py-3 text-left active:bg-panel-2">
        <span className="mt-0.5">{icon}</span>
        <span className="min-w-0 flex-1">
          <span className="block break-words text-[14.5px] leading-snug">{title}</span>
          {below ? <span className="mt-1 block text-[12px] text-muted">{below}</span> : null}
        </span>
      </button>
    </li>
  );
}

/** How much of a plan is done, as a bar with the number beside it. */
function Progress({ percent, className = '' }: { percent: number; className?: string }) {
  return (
    <span className={`flex items-center gap-2 ${className}`} role="img" aria-label={`Yüzde ${percent} bitti`}>
      <span className="h-2 flex-1 overflow-hidden rounded-full bg-panel-2">
        <span className="block h-full rounded-full bg-gold" style={{ width: `${percent}%` }} />
      </span>
      <span className="w-10 shrink-0 text-right text-[13px] font-semibold tabular-nums">%{percent}</span>
    </span>
  );
}

function PlanItem({ item }: { item: Item }) {
  const Icon = item.state === 'done' ? CircleCheck : item.state === 'dropped' ? CircleMinus : item.waits ? Hourglass : CircleDot;
  const colour = item.state === 'done' ? 'text-good' : item.state === 'active' || item.waits ? 'text-warn' : 'text-dim';
  const below = [item.steps ? `${item.steps[0]}/${item.steps[1]} adım` : '', item.day ?? '', item.waits ? `bekliyor: ${item.waits}` : ''].filter(Boolean).join(' · ');
  return (
    <li className="flex items-start gap-2.5 px-3.5 py-2.5">
      <Icon size={17} className={`mt-0.5 shrink-0 ${colour}`} />
      <span className="min-w-0 flex-1">
        <span className={`block break-words text-[14px] leading-snug ${item.state === 'done' || item.state === 'dropped' ? 'text-muted' : ''}`}>{item.text}</span>
        {below ? <span className="mt-0.5 block text-[12px] text-muted">{below}</span> : null}
      </span>
    </li>
  );
}

/** One part of the plan, folded: what is left first, then what is done. */
function PlanPart({ phase, open: opened }: { phase: Pick<Phase, 'name' | 'items'> & { note: string }; open: boolean }) {
  const left = (item: Item) => (item.state === 'open' || item.state === 'active' ? 0 : 1);
  return (
    <details className="group overflow-hidden rounded-xl border border-line bg-paper-2" open={opened}>
      <summary className="flex list-none items-center gap-2 px-3.5 py-3 active:bg-panel-2">
        <ChevronRight size={16} className="shrink-0 text-dim transition-transform group-open:rotate-90" />
        <span className="min-w-0 flex-1 break-words text-[14.5px] font-semibold">{phase.name || 'İşler'}</span>
        <span className="shrink-0 text-[12.5px] text-muted tabular-nums">{phase.note}</span>
      </summary>
      <ul className="divide-y divide-line border-t border-line">
        {[...phase.items]
          .sort((a, b) => left(a) - left(b))
          .slice(0, 80)
          .map((item, at) => (
            <PlanItem key={at} item={item} />
          ))}
      </ul>
    </details>
  );
}

const PLAN_STATES: Record<string, string> = { bekliyor: 'Beklemede', bitti: 'Bitti', birakildi: 'Bırakıldı' };

function Plan({ plan }: { plan: Roadmap }) {
  // The part the next work is in stands open; where all that is left waits on someone, the first unfinished one.
  const upNext = plan.phases.findIndex((one) => one.items.some((item) => item.text === plan.next && item.state !== 'done'));
  const current = upNext >= 0 ? upNext : plan.phases.findIndex((one) => one.done < one.total);
  const waiting = plan.phases.flatMap((one) => one.items).filter((one) => one.waits && (one.state === 'open' || one.state === 'active'));
  const problems = plan.problems.filter((one) => one.state === 'open' || one.state === 'active');
  return (
    <section className="space-y-2.5" data-plan>
      <p className="label text-muted">
        Yol haritası · {plan.done}/{plan.total}
        {PLAN_STATES[plan.state] ? ` · ${PLAN_STATES[plan.state]}` : ''}
      </p>
      {plan.percent === null ? null : <Progress percent={plan.percent} />}
      {plan.goal ? <p className="text-[13.5px] leading-snug text-muted">{plan.goal}</p> : null}
      {plan.now ? <p className="break-words text-[14px] leading-snug" data-plan-now>{plan.now}</p> : null}
      {plan.next ? (
        <div className="rounded-xl border border-gold/60 bg-gold/15 px-3.5 py-3">
          <p className="label text-muted">Sırada</p>
          <p className="mt-1 break-words text-[15px] leading-snug font-semibold">{plan.next}</p>
        </div>
      ) : null}
      {plan.phases.map((one, at) => (
        <PlanPart key={at} phase={{ ...one, note: `${one.done}/${one.total}` }} open={at === current} />
      ))}
      {waiting.length ? <PlanPart phase={{ name: 'Birini ya da bir şeyi bekleyen', items: waiting, note: String(waiting.length) }} open={false} /> : null}
      {plan.releases.length ? <PlanPart phase={{ name: 'Sürümler', items: plan.releases.map((one) => ({ ...one, state: 'done' as const })), note: String(plan.releases.length) }} open={false} /> : null}
      {problems.length ? <PlanPart phase={{ name: 'Açık sorunlar', items: problems, note: String(problems.length) }} open={false} /> : null}
      {plan.later.length ? <PlanPart phase={{ name: 'Sonra', items: plan.later, note: String(plan.later.length) }} open={false} /> : null}
    </section>
  );
}

const megabytes = (size: number) => `${(size / 1_048_576).toLocaleString('tr-TR', { maximumFractionDigits: size < 10_485_760 ? 1 : 0 })} MB`;

function Detail({ project, onBack }: { project: Project; onBack: () => void }) {
  const [status, setStatus] = useState<ProjectStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (fresh = false) => {
      setLoading(true);
      setError(null);
      try {
        setStatus(await projectStatus(project, { fresh }));
      } catch (err) {
        setError(problem(err));
      }
      setLoading(false);
    },
    [project],
  );
  useEffect(() => void load(), [load]);

  const missing = status ? missingPermissions(status.missing) : [];
  const failed = status?.runs.filter((run) => runState(run) === 'failed').length ?? 0;

  return (
    <div className="space-y-5 px-4 pt-3 pb-6">
      <div className="flex items-start gap-2">
        <button type="button" onClick={onBack} className="-ml-2 shrink-0 rounded-lg p-2 active:bg-panel-2" aria-label="Geri">
          <ArrowLeft size={22} />
        </button>
        <div className="min-w-0 flex-1 pt-1">
          <p className="font-display text-[22px] leading-tight break-words">{project.name}</p>
          <p className="truncate text-[12px] text-muted">{project.fullName}</p>
        </div>
        <button type="button" onClick={() => void load(true)} disabled={loading} className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-muted active:bg-panel-2" aria-label="Yenile">
          {loading ? <Spinner size={18} /> : <RefreshCw size={18} />}
        </button>
      </div>

      {project.description ? <p className="text-[14.5px] leading-snug">{project.description}</p> : null}

      {error ? <Banner tone="bad">{error}</Banner> : null}
      {!status && loading ? (
        <div className="flex justify-center py-10">
          <Spinner size={24} />
        </div>
      ) : null}

      {missing.length ? (
        <div className="space-y-2">
          <Banner tone="warn">
            GitHub bazı bölümleri vermedi. Cortex Kasa uygulamasına şu izinler için “Read-only” eklenmeli: {missing.join(', ')}.
          </Banner>
          <Button className="w-full" onClick={() => open(PERMISSIONS_URL)}>
            <ExternalLink size={16} /> Uygulamanın izinlerini aç
          </Button>
        </div>
      ) : null}

      {status ? (
        <>
          {status.roadmap && (status.roadmap.total + status.roadmap.later.length + status.roadmap.problems.length + status.roadmap.releases.length > 0 || status.roadmap.now) ? <Plan plan={status.roadmap} /> : null}

          {status.runs.length ? (
            <Section title={failed ? `CI · ${failed} kırmızı` : 'CI'}>
              <Rows>
                {status.runs.map((run) => (
                  <Row key={run.workflow} url={run.url} icon={<RunIcon run={run} />} title={run.workflow} below={`${run.branch} · ${ago(run.createdAt)}`} />
                ))}
              </Rows>
            </Section>
          ) : null}

          {status.release ? (
            <Section title="Son sürüm">
              <Rows>
                <Row
                  url={status.release.url}
                  icon={<Tag size={18} className="shrink-0 text-warn" />}
                  title={status.release.name && status.release.name !== status.release.tag ? `${status.release.tag} · ${status.release.name}` : status.release.tag}
                  below={`${status.release.prerelease ? 'ön sürüm · ' : ''}${ago(status.release.publishedAt)}`}
                />
                {status.release.installers.map((one) =>
                  // Cortex itself is brought up to date in Ayarlar.
                  canUpdate && one.apk && status.release && status.project.fullName.toLowerCase() !== 'gunduztolga/cortex' ? (
                    <InstallProject key={one.name} repo={status.project.fullName} tag={status.release.tag} name={one.name} size={megabytes(one.size)} apk={one.apk} />
                  ) : (
                    <Row key={one.name} url={one.url} icon={<Download size={18} className="shrink-0 text-menekse" />} title={one.name} below={`indir · ${megabytes(one.size)}`} />
                  ),
                )}
              </Rows>
            </Section>
          ) : null}

          {status.missing.includes('pulls') ? null : (
            <Section title="Açık PR’lar" count={status.pulls.length}>
              {status.pulls.length ? (
                <Rows>
                  {status.pulls.map((pull) => (
                    <Row
                      key={pull.number}
                      url={pull.url}
                      icon={pull.draft ? <GitPullRequestDraft size={18} className="shrink-0 text-dim" /> : <GitPullRequest size={18} className="shrink-0 text-good" />}
                      title={`#${pull.number} ${pull.title}`}
                      below={`${pull.draft ? 'taslak · ' : ''}${pull.branch} · ${ago(pull.updatedAt)}`}
                    />
                  ))}
                </Rows>
              ) : (
                <p className="text-[13.5px] text-muted">Açık PR yok.</p>
              )}
            </Section>
          )}

          {status.missing.includes('issues') ? null : (
            <Section title="Açık konular" count={status.issues.length}>
              {status.issues.length ? (
                <Rows>
                  {status.issues.map((issue) => (
                    <Row
                      key={issue.number}
                      url={issue.url}
                      icon={<CircleDot size={18} className="shrink-0 text-good" />}
                      title={`#${issue.number} ${issue.title}`}
                      below={[...issue.labels.slice(0, 3), ago(issue.updatedAt)].join(' · ')}
                    />
                  ))}
                </Rows>
              ) : (
                <p className="text-[13.5px] text-muted">Açık konu yok.</p>
              )}
            </Section>
          )}

          {status.commits.length ? (
            <Section title="Son commitler">
              <Rows>
                {status.commits.map((commit) => (
                  <Row
                    key={commit.sha}
                    url={commit.url}
                    icon={<GitCommitHorizontal size={18} className="shrink-0 text-dim" />}
                    title={commit.message}
                    below={[commit.sha.slice(0, 7), commit.author, ago(commit.date)].filter(Boolean).join(' · ')}
                  />
                ))}
              </Rows>
            </Section>
          ) : project.empty ? (
            <p className="text-[13.5px] text-muted">Bu depo boş: henüz bir şey gönderilmemiş.</p>
          ) : null}
        </>
      ) : null}

      <Button className="w-full" onClick={() => open(project.url)}>
        <ExternalLink size={16} /> GitHub’da aç
      </Button>
      <p className="text-center text-[12.5px] text-dim">Pyn’e de sorabilirsin: “{project.name} ne durumda?”</p>
    </div>
  );
}

/** The project list, or one project when `selected` names it. */
export function Projects({ vault, selected, onSelect }: { vault: string | null; selected: string | null; onSelect: (name: string | null) => void }) {
  const [list, setList] = useState<ProjectList | null>(null);
  const [shares, setShares] = useState<Record<string, Share>>(keptShares);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (fresh = false) => {
      setLoading(true);
      setError(null);
      try {
        const read = await listProjects(vault, { fresh });
        setList(read);
        setLoading(false);
        await readShares(read.projects, setShares);
      } catch (err) {
        setError(problem(err));
        setLoading(false);
      }
    },
    [vault],
  );
  useEffect(() => void load(), [load]);

  const project = selected ? list?.projects.find((one) => one.fullName === selected) : undefined;
  if (project) return <Detail project={project} onBack={() => onSelect(null)} />;

  const manage = () => open(list?.manageUrl ?? `https://github.com/apps/${GITHUB_APP.slug}/installations/new`);

  return (
    <div className="space-y-4 px-4 pt-3 pb-6">
      <div className="flex items-center justify-between">
        <p className="label text-muted">{list ? `${list.projects.length} proje · GitHub` : 'GitHub'}</p>
        <button type="button" onClick={() => void load(true)} disabled={loading} className="flex h-10 w-10 items-center justify-center rounded-lg text-muted active:bg-panel-2" aria-label="Yenile">
          {loading ? <Spinner size={18} /> : <RefreshCw size={18} />}
        </button>
      </div>

      {error ? <Banner tone="bad">{error}</Banner> : null}
      {!list && loading ? (
        <div className="flex justify-center py-10">
          <Spinner size={24} />
        </div>
      ) : null}

      {list && !list.projects.length ? (
        <div className="flex flex-col items-center gap-2 px-4 py-10 text-center">
          <FolderGit2 size={34} className="text-menekse" />
          <p className="mt-2 font-display text-[22px]">Henüz proje görünmüyor</p>
          <p className="text-[14px] text-muted">
            Cortex Kasa uygulaması şimdilik yalnız kasanın deposunu görüyor. GitHub’da “Repository access” bölümünden takip etmek istediğin depoları (ya da “All repositories”) seç.
          </p>
        </div>
      ) : null}

      {list?.projects.length ? (
        <Rows>
          {list.projects.map((one) => (
            <li key={one.fullName}>
              <button type="button" onClick={() => onSelect(one.fullName)} className="flex w-full items-start gap-3 px-3.5 py-3 text-left active:bg-panel-2">
                <span className="mt-0.5">{one.archived ? <Archive size={19} className="shrink-0 text-dim" /> : <FolderGit2 size={19} className="shrink-0 text-menekse" />}</span>
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold break-words">{one.name}</span>
                  {one.description ? <span className="mt-0.5 line-clamp-2 block text-[13.5px] text-muted">{one.description}</span> : null}
                  {typeof shares[one.fullName]?.percent === 'number' ? (
                    <>
                      <Progress percent={shares[one.fullName].percent ?? 0} className="mt-1.5" />
                      {shares[one.fullName].next ? <span className="mt-1 line-clamp-2 block text-[13px]">Sırada: {shares[one.fullName].next}</span> : null}
                    </>
                  ) : null}
                  <span className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[12px]">
                    {one.pushedAt && !one.empty ? <Chip>{ago(one.pushedAt)}</Chip> : null}
                    {one.empty ? <Chip>boş</Chip> : null}
                    {one.archived ? <Chip>arşiv</Chip> : null}
                    {one.openCount ? <Chip tone="menekse">{one.openCount} açık</Chip> : null}
                    {one.language ? <Chip>{one.language}</Chip> : null}
                    {one.private ? (
                      <Chip>
                        <Lock size={11} /> özel
                      </Chip>
                    ) : null}
                  </span>
                </span>
                <ChevronRight size={16} className="mt-1 shrink-0 text-dim" />
              </button>
            </li>
          ))}
        </Rows>
      ) : null}

      {list ? (
        <Button className="w-full" onClick={manage}>
          <ExternalLink size={16} /> Görünen depoları GitHub’da seç
        </Button>
      ) : null}
    </div>
  );
}
