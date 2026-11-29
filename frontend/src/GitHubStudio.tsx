import { useEffect, useState, type ReactNode } from 'react';
import { ArrowDownToLine, ArrowLeft, ArrowRight, BookMarked, Check, ExternalLink, FileJson2, GitBranch, GitCommitHorizontal, GitPullRequest, Github, KeyRound, LockKeyhole, RefreshCw, Unplug } from 'lucide-react';
import { request } from './api';
import type { Architecture } from './model';
import './github-studio.css';

type Translate = (english: string, turkish: string) => string;
type Status = { connected: boolean; authenticated: boolean; configured: boolean; login: string | null; can_export: boolean; install_url: string | null };
type Installation = { id: number; name: string };
type Repository = Installation & { branch: string; private: boolean };
type Page<T> = { items: T[]; has_more: boolean };
type Commit = { sha: string; subject: string; author: string; date: string };
type Summary = { name: string; nodes: number; edges: number };
type Preview = { id: string; path: string; branch: string; base: string; base_sha: string; repository: string; before: Summary | null; after: Summary; architecture: Architecture };
type Props = { architecture: Architecture | null; onImport?: (graph: Architecture) => void | Promise<void>;
  onSync?: (graph: Architecture) => void | Promise<void>; locale?: string };

function useRead<T>(path: string, revision = 0): { data?: T; error?: string } {
  const key = path + ':' + revision;
  const [value, setValue] = useState<{ key: string; data?: T; error?: string }>({ key: '' });
  useEffect(() => {
    let current = true;
    request<T>(path).then(data => { if (current) setValue({ key, data }); })
      .catch((failure: Error) => { if (current) setValue({ key, error: failure.message }); });
    return () => { current = false; };
  }, [key, path]);
  return value.key === key ? value : {};
}

function Notice({ children, error = false }: { children: ReactNode; error?: boolean }) {
  return <p className={'gh-notice' + (error ? ' gh-error' : '')} role={error ? 'alert' : 'status'}>{children}</p>;
}

function Pages({ page, hasMore, setPage, t }: { page: number; hasMore: boolean; setPage: (value: number) => void; t: Translate }) {
  if (page === 1 && !hasMore) return null;
  return <div className="gh-pages"><button type="button" className="icon-button" aria-label={t('Previous page','Önceki sayfa')} disabled={page === 1} onClick={() => setPage(page - 1)}><ArrowLeft size={16}/></button>
    <span>{t('Page','Sayfa')} {page}</span><button type="button" className="icon-button" disabled={!hasMore} aria-label={t('Next page','Sonraki sayfa')} onClick={() => setPage(page + 1)}><ArrowRight size={16}/></button></div>;
}

export function GitHubStudio({ architecture, onImport, onSync, locale = 'en' }: Props) {
  const t: Translate = (en, tr) => locale === 'tr' ? tr : en;
  const [revision, refresh] = useState(0);
  const status = useRead<Status>('/github/status', revision);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const callbackResult = new URLSearchParams(window.location.search).get('connection');
  async function connect() {
    setBusy(true); setError('');
    try {
      if (status.data?.connected) {
        await request('/github/connection', 'DELETE');
        refresh(x => x + 1);
      } else {
        const result = await request<{ url: string }>('/github/authorize', 'POST');
        window.location.assign(result.url);
      }
    } catch (failure) { setError((failure as Error).message); }
    finally { setBusy(false); }
  }
  const state = status.data;
  return <div className="gh-studio">
    <section className="surface gh-account">
      <div className="gh-brand"><Github size={29}/></div><div className="gh-account-copy"><h2>{state?.connected ? state.login : t('GitHub connection','GitHub bağlantısı')}</h2>
      <p>{state?.connected ? t('GitHub App connected for this session.','Bu oturum için GitHub App bağlı.') : t('Access repositories selected for the workspace GitHub App.','Çalışma alanının GitHub App uygulaması için seçili depolara erişin.')}</p></div>
      {state?.configured && state.authenticated && <button type="button" className={'button ' + (state.connected ? 'secondary' : 'primary')} disabled={busy} onClick={() => void connect()}>
        {state.connected ? <Unplug size={15}/> : <Github size={15}/>} {state.connected ? t('Disconnect','Bağlantıyı kes') : t('Connect GitHub','GitHub’a bağlan')}</button>}
    </section>
    {(status.error || error) && <Notice error>{status.error || error} <button type="button" className="button subtle" onClick={() => { setError(''); refresh(x => x + 1); }}>{t('Retry','Tekrar dene')}</button></Notice>}
    {!state && !status.error && <Notice>{t('Checking connection…','Bağlantı kontrol ediliyor…')}</Notice>}
    {state && !state.connected && <section className="surface gh-setup">
      <KeyRound size={22}/><div><h3>{!state.configured ? t('Configure the GitHub App','GitHub App yapılandırması') :
        !state.authenticated ? t('Enable workspace accounts','Çalışma alanı hesaplarını etkinleştirin') : t('Authorize your account','Hesabınızı yetkilendirin')}</h3>
      <p>{!state.configured ? t('Set the GitHub App client ID, client secret and callback URL on the API server.','API sunucusunda GitHub App istemci kimliğini, istemci sırrını ve geri dönüş adresini ayarlayın.') :
        !state.authenticated ? t('Set ARCHFORGE_AUTH_MODE=accounts on the API server, then sign in to link your GitHub account.','API sunucusunda ARCHFORGE_AUTH_MODE=accounts ayarını etkinleştirin, ardından GitHub hesabınızı bağlamak için oturum açın.') :
        t('Install the app on selected repositories, then connect your GitHub account.','Uygulamayı seçili depolara yükleyip GitHub hesabınızı bağlayın.')}</p>
      {!state.configured && <code>/api/github/callback</code>}
      {state.install_url && <a className="gh-link" href={state.install_url} target="_blank" rel="noreferrer">{t('Manage installation','Kurulumu yönet')} <ExternalLink size={13}/></a>}
      </div></section>}
    {(callbackResult === 'failed' || callbackResult === 'cancelled') && !state?.connected && <Notice>{t('GitHub authorization did not complete. You can connect again.','GitHub yetkilendirmesi tamamlanmadı. Yeniden bağlanabilirsiniz.')}</Notice>}
    {state?.connected && <RepositoryBrowser t={t} status={state} architecture={architecture} onImport={onImport} onSync={onSync} locale={locale}/>}
  </div>;
}
export default GitHubStudio;

function RepositoryBrowser({ t, status, ...props }: Props & { t: Translate; status: Status }) {
  const [page, setPage] = useState(1);
  const [selected, choose] = useState(0);
  const installs = useRead<Page<Installation>>('/github/installations?page=' + page);
  const installation = installs.data?.items.find(item => item.id === selected) ?? installs.data?.items[0];
  return <>
    <div className="surface gh-install"><label>{t('Installation','Kurulum')} <select disabled={!installation} value={installation?.id ?? ''} onChange={event => choose(Number(event.target.value))}>
      {installs.data?.items.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <Pages t={t} page={page} hasMore={!!installs.data?.has_more} setPage={setPage}/>
      {status.install_url && <a className="gh-link" href={status.install_url} target="_blank" rel="noreferrer">{t('Manage access','Erişimi yönet')} <ExternalLink size={13}/></a>}
    </div>
    {installs.error && <Notice error>{installs.error}</Notice>}
    {installs.data && !installation && <Notice>{t('Install the GitHub App on a repository to see it here.','Bir deponun burada görünmesi için GitHub App uygulamasını depoya yükleyin.')}</Notice>}
    {installation && <RepositoryList key={installation.id} t={t} installation={installation.id} canExport={status.can_export} {...props}/>}
  </>;
}

function RepositoryList({ installation, t, canExport, ...props }: Props & { installation: number; t: Translate; canExport: boolean }) {
  const [page, setPage] = useState(1);
  const [selected, choose] = useState(0);
  const [revision, refresh] = useState(0);
  const prefix = '/github/installations/' + installation + '/repositories';
  const repositories = useRead<Page<Repository>>(prefix + '?page=' + page, revision);
  const repository = repositories.data?.items.find(item => item.id === selected) ?? repositories.data?.items[0];
  return <div className="gh-columns"><section className="surface gh-list"><div className="gh-heading"><h3><BookMarked size={17}/>{t('Repositories','Depolar')}</h3>
    <button type="button" className="icon-button" aria-label={t('Refresh repositories','Depoları yenile')} onClick={() => refresh(x => x + 1)}><RefreshCw size={14}/></button></div>
    {repositories.error && <Notice error>{repositories.error}</Notice>}
    {!repositories.data && !repositories.error && <Notice>{t('Loading repositories…','Depolar yükleniyor…')}</Notice>}
    {repositories.data?.items.map(item => <button className="gh-repo" type="button" key={item.id} aria-pressed={item.id === repository?.id} onClick={() => choose(item.id)}>
      <span>{item.name}</span>{item.private && <LockKeyhole aria-label={t('Private','Özel')} size={13}/>}</button>)}
    {repositories.data?.items.length === 0 && <Notice>{t('No repositories are available on this page.','Bu sayfada erişilebilir depo yok.')}</Notice>}
    <Pages t={t} page={page} hasMore={!!repositories.data?.has_more} setPage={setPage}/></section>
    {repository && <RepositoryDetail key={repository.id + '-' + revision} t={t} repository={repository} canExport={canExport} prefix={prefix + '/' + repository.id} page={page} {...props}/>}
  </div>;
}

function RepositoryDetail({ repository, prefix, page, architecture, onImport, onSync, canExport, locale, t }:
  Props & { repository: Repository; prefix: string; page: number; canExport: boolean; t: Translate }) {
  const commits = useRead<Commit[]>(prefix + '/commits?page=' + page);
  const [remote, setRemote] = useState<Architecture | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [result, setResult] = useState<{ number: number; url: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [sync, setSync] = useState(false);
  async function action(fn: () => Promise<void>) {
    setBusy(true); setError('');
    try { await fn(); } catch (failure) { setError((failure as Error).message); } finally { setBusy(false); }
  }
  return <div className="gh-detail"><section className="surface gh-file"><div className="gh-heading"><h3><FileJson2 size={17}/>archforge/architecture.json</h3></div>
    <div className="gh-file-body"><p className="gh-meta">{repository.name} <GitBranch size={13}/>{repository.branch}</p>
    <div className="button-row"><button type="button" className="button secondary" disabled={busy} onClick={() => void action(async () => {
      setPreview(null); setResult(null); setRemote(null); setSync(false); setRemote(await request<Architecture>(prefix + '/architecture?page=' + page));
    })}><ArrowDownToLine size={15}/>{t('Preview import','İçe aktarımı incele')}</button>
    {canExport && <button type="button" className="button primary" disabled={busy || !architecture} onClick={() => void action(async () => {
      setRemote(null); setPreview(null); setResult(null);
      setPreview(await request<Preview>(prefix + '/preview?page=' + page, 'POST', architecture));
    })}><GitPullRequest size={15}/>{t('Review export','Dışa aktarımı incele')}</button>}</div>
    {busy && <Notice>{t('Working…','İşleniyor…')}</Notice>}
    {error && <Notice error>{error}</Notice>}
    {remote && <div className="gh-review"><h4>{remote.name}</h4><p>{remote.nodes.length} {t('components','bileşen')} · {remote.edges.length} {t('connections','bağlantı')}</p>
      <details><summary>{t('View architecture JSON','Mimari JSON dosyasını görüntüle')}</summary><pre>{JSON.stringify(remote, null, 2)}</pre></details>
      {canExport && <div className="button-row">{onImport && <button type="button" className="button primary" disabled={busy} onClick={() => void action(async () => { await onImport(remote); })}>{t('Import as new project','Yeni proje olarak aktar')}</button>}
      {onSync && architecture && <button type="button" className="button secondary" disabled={busy} onClick={() => setSync(true)}>{t('Sync current project','Mevcut projeyi eşitle')}</button>}</div>}
      {sync && onSync && <div className="gh-confirm"><p>{t('Replace the current architecture with this imported version?','Mevcut mimari bu sürümle değiştirilsin mi?')} <strong>{architecture?.name}</strong></p>
        <div className="button-row"><button type="button" className="button secondary" disabled={busy} onClick={() => setSync(false)}>{t('Cancel','Vazgeç')}</button>
        <button type="button" className="button primary" disabled={busy} onClick={() => void action(async () => { await onSync(remote); setSync(false); })}>{t('Confirm sync','Eşitlemeyi onayla')}</button></div></div>}
    </div>}
    {preview && !result && <div className="gh-review"><h4>{t('Review pull request','Çekme isteğini incele')}</h4>
      <p>{t('Confirmation commits this file on a new branch and opens a pull request.','Onay, dosyayı yeni bir dala kaydeder ve bir çekme isteği açar.')}</p>
      <dl><dt>{t('Repository','Depo')}</dt><dd>{preview.repository}</dd><dt>{t('New branch','Yeni dal')}</dt><dd>{preview.branch}</dd>
      <dt>{t('Base','Hedef')}</dt><dd>{preview.base} · {preview.base_sha.slice(0, 7)}</dd>
      <dt>{t('Current file','Mevcut dosya')}</dt><dd>{preview.before ? preview.before.name + ' · ' + preview.before.nodes + ' / ' + preview.before.edges : t('New file','Yeni dosya')}</dd>
      <dt>{t('Export','Dışa aktarım')}</dt><dd>{preview.after.name} · {preview.after.nodes} {t('components','bileşen')} · {preview.after.edges} {t('connections','bağlantı')}</dd></dl>
      <details><summary>{t('View outgoing JSON','Gönderilecek JSON dosyasını görüntüle')}</summary><pre>{JSON.stringify(preview.architecture, null, 2)}</pre></details>
      <div className="button-row"><button type="button" className="button secondary" disabled={busy} onClick={() => setPreview(null)}>{t('Cancel','Vazgeç')}</button>
      <button type="button" className="button primary" disabled={busy} onClick={() => void action(async () => {
        setResult(await request('/github/publish', 'POST', { preview_id: preview.id, confirm: true }));
      })}><GitPullRequest size={15}/>{t('Confirm and open pull request','Onayla ve çekme isteği aç')}</button></div>
    </div>}
    {result && <a className="gh-link" target="_blank" rel="noreferrer" href={result.url}><Check size={16}/>{t('View pull request','Çekme isteğini görüntüle')} #{result.number} <ExternalLink size={13}/></a>}
    </div></section>
    <section className="surface gh-history"><div className="gh-heading"><h3><GitCommitHorizontal size={18}/>{t('Recent commits','Son commit’ler')}</h3></div>
    {commits.error && <Notice error>{commits.error}</Notice>}
    {commits.data?.map(item => <div className="gh-commit" key={item.sha}><span className="gh-commit-dot"/><div><a href={'https://github.com/' + repository.name + '/commit/' + item.sha} target="_blank" rel="noreferrer">{item.subject || item.sha.slice(0, 7)}</a>
      <p>{item.author} · {new Date(item.date).toLocaleDateString(locale === 'tr' ? 'tr-TR' : 'en-US')}</p></div><code>{item.sha.slice(0, 7)}</code></div>)}
    {!commits.error && !commits.data && <Notice>{t('Loading history…','Geçmiş yükleniyor…')}</Notice>}
    {commits.data?.length === 0 && <Notice>{t('This branch has no commits.','Bu dalda henüz commit yok.')}</Notice>}
    </section></div>;
}
