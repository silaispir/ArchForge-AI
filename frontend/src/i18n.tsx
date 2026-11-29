import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { turkish } from './locales/tr';

export type Locale = 'en' | 'tr';
export type Translate = (text: string, values?: Record<string, string | number>) => string;

const languageContext = createContext<{
  locale: Locale;
  formatLocale: string;
  setLocale: (locale: Locale) => void;
  t: Translate;
}>({ locale: 'en', formatLocale: 'en-US', setLocale: () => {}, t: (text, values) => interpolate(text, values) });

function interpolate(text: string, values?: Record<string, string | number>) {
  return values ? text.replace(/\{(\w+)\}/g, (match, key: string) => String(values[key] ?? match)) : text;
}

export function translate(locale: Locale, text: string, values?: Record<string, string | number>) {
  return interpolate(locale === 'tr' && Object.hasOwn(turkish, text) ? turkish[text] : text, values);
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [locale, setLocale] = useState<Locale>(() => localStorage.getItem('archforge-language') === 'tr' ? 'tr' : 'en');
  useEffect(() => {
    document.documentElement.lang = locale;
    localStorage.setItem('archforge-language', locale);
  }, [locale]);
  const value = useMemo(() => ({
    locale, formatLocale: locale === 'tr' ? 'tr-TR' : 'en-US', setLocale,
    t: (text: string, values?: Record<string, string | number>) => translate(locale, text, values),
  }), [locale]);
  return <languageContext.Provider value={value}>{children}</languageContext.Provider>;
}

export const useI18n = () => useContext(languageContext);
