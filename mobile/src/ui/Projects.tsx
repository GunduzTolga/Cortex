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
  ExternalLink,
  FolderGit2,
  GitCommitHorizontal,
  GitPullRequest,
  GitPullRequestDraft,
  Lock,
  RefreshCw,
  Tag,
} from 'lucide-react';
import { GITHUB_APP, GithubError } from '../lib/github';
import { type Project, type ProjectList, type ProjectStatus, type Run, ago, listProjects, missingPermissions, projectStatus, runState } from '../lib/projects';
import { Banner, Button, Spinner } from './kit';

/**
 * The person's projects on GitHub, followed from the phone (lib/projects): the list, newest push first, and for one
 * project its CI, last release, open pull requests and issues, and last commits. Read only; a tap opens the thing on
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
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (fresh = false) => {
      setLoading(true);
      setError(null);
      try {
        setList(await listProjects(vault, { fresh }));
      } catch (err) {
        setError(problem(err));
      }
      setLoading(false);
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
