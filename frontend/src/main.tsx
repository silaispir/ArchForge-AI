import '@fontsource-variable/inter';
import '@fontsource-variable/jetbrains-mono';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { Toaster } from 'sonner';
import App from './App';
import { AuthGate } from './Accounts';
import { ApiError } from './api';
import { LanguageProvider } from './i18n';
import './theme.css';

const queryClient = new QueryClient({ defaultOptions: { queries: {
  retry: (failures, error) => failures < 1 && (!(error instanceof ApiError) || error.status >= 500),
  refetchOnWindowFocus: false,
} } });

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={queryClient}>
    <LanguageProvider>
      <BrowserRouter>
        <AuthGate>{session => <App session={session}/>}</AuthGate>
        <Toaster position="bottom-right" closeButton toastOptions={{ className: 'arch-toast' }}/>
      </BrowserRouter>
    </LanguageProvider>
  </QueryClientProvider>,
);
