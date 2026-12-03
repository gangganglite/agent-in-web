import { QueryClientProvider } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { createBrowserRouter, Navigate, RouterProvider } from 'react-router-dom';
import { Toaster } from 'sonner';

import { projectClient } from '@/api/client';
import { RouteError } from '@/components/error/RouteError';
import { AppLayout } from '@/components/layout/AppLayout';
import { useTranslation } from '@/i18n/useI18n';
import { queryClient } from '@/lib/query-client';
import { ChatPage } from '@/pages/chat';
import { CredentialPage } from '@/pages/credential';
import { LoginPage } from '@/pages/login';

const router = createBrowserRouter([
	{
		element: <AppLayout />,
		errorElement: <RouteError />,
		children: [
			{
				errorElement: <RouteError />,
				children: [
					{ path: '/', element: <Navigate to="/chat" replace /> },
					{ path: '/chat/:agentId?/:sessionId?/:memberId?', element: <ChatPage /> },
					{ path: '/credential', element: <CredentialPage /> },
					{ path: '*', element: <Navigate to="/chat" replace /> },
				],
			},
		],
	},
]);

function App() {
	useTranslation();
	const [state, setState] = useState<'loading' | 'login' | 'ready'>('loading');
	useEffect(() => {
		projectClient
			.get('/auth/me', undefined, { silent: true })
			.then(() => setState('ready'))
			.catch(() => setState('login'));
		const unauthorized = () => {
			// The next person to log in must not see this account's cached data.
			queryClient.clear();
			setState('login');
		};
		window.addEventListener('aiw-unauthorized', unauthorized);
		return () => window.removeEventListener('aiw-unauthorized', unauthorized);
	}, []);

	if (state === 'loading') return null;
	if (state === 'login') {
		return (
			<>
				<LoginPage onComplete={() => setState('ready')} />
				<Toaster richColors position="top-right" />
			</>
		);
	}
	return (
		<QueryClientProvider client={queryClient}>
			<RouterProvider router={router} />
			<Toaster richColors position="top-right" />
		</QueryClientProvider>
	);
}

export default App;
