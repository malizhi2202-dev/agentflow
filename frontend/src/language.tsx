import { useSyncExternalStore } from 'react';

const key = 'agentflow.language';
const listeners = new Set<() => void>();
let language = 'zh-CN';
try {
  if (localStorage.getItem(key) === 'en') language = 'en';
} catch { /* Storage may be disabled. */ }
document.documentElement.lang = language;

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

function setLanguage(value: string) {
  language = value;
  document.documentElement.lang = value;
  try { localStorage.setItem(key, value); } catch { /* Keep the session preference. */ }
  listeners.forEach(listener => listener());
}

const chinese = (zh: string, _en: string) => zh;
const english = (_zh: string, en: string) => en;

export function useTranslation() {
  return useSyncExternalStore(subscribe, () => language) === 'en' ? english : chinese;
}

export function LanguageSelect() {
  const t = useTranslation();
  return (
    <select className="btn btn-sm" aria-label={t('界面语言', 'Language')}
      value={language} onChange={event => setLanguage(event.target.value)}>
      <option value="zh-CN">中文</option>
      <option value="en">English</option>
    </select>
  );
}
