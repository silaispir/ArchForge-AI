import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Blocks, LogOut, Users } from 'lucide-react';
import { request, setApiWorkspace } from './api';
import { useI18n } from './i18n';
import { accountTurkish } from './locales/accounts-tr';
import './accounts.css';

type Role = 'owner' | 'member' | 'viewer';
interface Space { id: string; name: string; role: Role }
interface Member { id: string; username: string; role: Role }
export interface AccountSession {
  mode: 'local' | 'accounts';
  user: { id: string; username: string } | null;
  workspace: Space | null;
  workspaces: Space[];
}

function useAccountText() {
  const { t, locale } = useI18n();
  return (text: string) => locale === 'tr' && Object.hasOwn(accountTurkish, text) ? accountTurkish[text] : t(text);
}

const changeEvent = 'archforge-account-change';
function reloadAccounts() {
  localStorage.setItem(changeEvent, String(Date.now()));
  window.location.reload();
}

export function AuthGate({ children }: { children: (session: AccountSession) => ReactNode }) {
  const [session, setSession] = useState<AccountSession>();
  const current = useRef<AccountSession | undefined>(undefined);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const t = useAccountText();
  useEffect(() => {
    let live = true;
    let loading = false;
    const refresh = async () => {
      if (loading) return;
      loading = true;
      try {
        const next = await request<AccountSession>('/auth/session');
        if (!live) return;
        const previous = current.current;
        if (previous && (previous.user?.id !== next.user?.id || previous.workspace?.id !== next.workspace?.id
            || previous.workspace?.role !== next.workspace?.role || previous.mode !== next.mode)) {
          window.location.reload();
          return;
        }
        setApiWorkspace(next.workspace?.id ?? null);
        current.current = next;
        setSession(next);
        setError('');
      } catch (failure) {
        if (live && !current.current) setError((failure as Error).message);
      } finally { loading = false; }
    };
    const check = () => { if (current.current?.mode === 'accounts') void refresh(); };
    const storage = (event: StorageEvent) => { if (event.key === changeEvent) check(); };
    void refresh();
    const timer = window.setInterval(check, 30000);
    window.addEventListener('focus', check);
    window.addEventListener('storage', storage);
    return () => {
      live = false;
      clearInterval(timer);
      window.removeEventListener('focus', check);
      window.removeEventListener('storage', storage);
    };
  }, [retry]);
  if (session) {
    if (session.mode === 'accounts' && !session.user) return <Login/>;
    return <>{children(session)}</>;
  }
  return <main className="account-gate">{error
    ? <section className="surface account-card"><p role="alert">{t(error)}</p>
      <button className="button secondary" onClick={() => setRetry(value => value + 1)}>{t('Retry')}</button></section>
    : <p role="status">{t('Loading workspace…')}</p>}</main>;
}

function Login() {
  const [signup, setSignup] = useState(false);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const { locale, setLocale } = useI18n();
  const t = useAccountText();
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      await request('/auth/' + (signup ? 'register' : 'login'), 'POST', { username, password });
      reloadAccounts();
    } catch (failure) { setError((failure as Error).message); setBusy(false); }
  }
  return <main className="account-gate">
    <section className="surface account-card" aria-labelledby="account-title">
      <div className="account-heading"><div className="brand"><span className="brand-mark"><Blocks size={20}/></span>
        <span className="brand-name">ArchForge<span>AI</span></span></div>
        <select aria-label={t('Language')} value={locale} onChange={e => setLocale(e.target.value as 'en' | 'tr')}>
          <option value="en">English</option><option value="tr">Türkçe</option></select></div>
      <h1 id="account-title">{t(signup ? 'Create an account' : 'Sign in to your workspace')}</h1>
      <form className="dialog-form" onSubmit={submit}>
        <label>{t('Username')}<input autoComplete="username" required minLength={3} maxLength={40}
          pattern="[a-zA-Z0-9][a-zA-Z0-9_.\-]*" value={username} onChange={e => setUsername(e.target.value)}/></label>
        <label>{t('Password')}<input type="password" autoComplete={signup ? 'new-password' : 'current-password'} required
          minLength={12} maxLength={128} value={password} onChange={e => setPassword(e.target.value)}/></label>
        {signup && <small>{t('Use at least 12 characters for your password.')}</small>}
        {error && <p className="error-text" role="alert">{t(error)}</p>}
        <button className="button primary" disabled={busy}>{t(signup ? 'Create account' : 'Sign in')}</button>
      </form>
      <button className="button secondary" disabled={busy} onClick={() => { setSignup(!signup); setError(''); setPassword(''); }}>
        {t(signup ? 'Sign in with an existing account' : 'Create an account')}</button>
    </section>
  </main>;
}

export function AccountControls({ session, beforeChange }: { session: AccountSession; beforeChange?: () => Promise<boolean> }) {
  const [name, setName] = useState('');
  const [username, setUsername] = useState('');
  const [role, setRole] = useState<'member' | 'viewer'>('member');
  const [members, setMembers] = useState<Member[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const t = useAccountText();
  const space = session.workspace;
  const memberPath = '/workspaces/' + space?.id + '/members';
  const loadMembers = useCallback(() => request<Member[]>(memberPath), [memberPath]);
  useEffect(() => {
    let live = true;
    if (space?.role === 'owner') loadMembers().then(rows => { if (live) setMembers(rows); })
      .catch(failure => { if (live) setError(failure.message); });
    return () => { live = false; };
  }, [space?.role, loadMembers]);
  if (!space || !session.user) return null;
  async function act(operation: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(''); setNotice('');
    try { await operation(); } catch (failure) { setError((failure as Error).message); }
    finally { setBusy(false); }
  }
  function change(path: string, body?: unknown) {
    void act(async () => {
      if (beforeChange && !await beforeChange()) {
        setError('Save or export your changes before switching accounts or workspaces.');
        return;
      }
      await request(path, 'POST', body);
      reloadAccounts();
    });
  }
  async function updateMember(event: FormEvent) {
    event.preventDefault();
    await act(async () => {
      await request(memberPath, 'PUT', { username, role });
      setMembers(await loadMembers()); setUsername(''); setNotice('Membership updated.');
    });
  }
  return <section className="surface engineering-card account-settings" aria-labelledby="account-settings-title">
    <div className="panel-heading"><div><h2 id="account-settings-title">{t('Account and workspace')}</h2>
      <p>{session.user.username} · {t(space.role)}</p></div>
      <button className="button secondary" disabled={busy} onClick={() => change('/auth/logout')}><LogOut size={15}/>{t('Sign out')}</button></div>
    <label>{t('Active workspace')}<select value={space.id} disabled={busy} onChange={e => change('/workspaces/' + e.target.value + '/select')}>
      {session.workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
    <form onSubmit={e => { e.preventDefault(); change('/workspaces', { name: name.trim() }); }}>
      <label>{t('New workspace name')}<input required value={name} maxLength={80} onChange={e => setName(e.target.value)}/></label>
      <button className="button secondary" disabled={busy || !name.trim()}>{t('Create workspace')}</button>
    </form>
    {space.role === 'owner' && <>
      <h3><Users size={16}/>{t('Workspace members')}</h3>
      <ul>{members.map(member => <li key={member.id}><span>{member.username} · {t(member.role)}</span>
        {member.role !== 'owner' && <button className="button secondary" disabled={busy} onClick={() => void act(async () => {
          await request(memberPath + '/' + member.id, 'DELETE'); setMembers(await loadMembers()); setNotice('Membership removed.');
        })}>{t('Remove member')}</button>}</li>)}</ul>
      <form onSubmit={updateMember}>
        <label>{t('Existing account username')}<input autoComplete="off" required minLength={3} maxLength={40}
          value={username} onChange={e => setUsername(e.target.value)}/></label>
        <label>{t('Role')}<select value={role} onChange={e => setRole(e.target.value as 'member' | 'viewer')}>
          <option value="member">{t('member')}</option><option value="viewer">{t('viewer')}</option></select></label>
        <button className="button secondary" disabled={busy || !username.trim()}>{t('Add or update member')}</button>
      </form>
    </>}
    {notice && <p role="status">{t(notice)}</p>}
    {error && <p className="error-text" role="alert">{t(error)}</p>}
  </section>;
}
