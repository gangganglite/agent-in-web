import { CircleAlert, Loader2 } from 'lucide-react';
import { useRef, useState } from 'react';

import { ApiError, projectClient } from '@/api/client';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Field, FieldGroup, FieldLabel } from '@/components/ui/field';
import { Input } from '@/components/ui/input';
import { useTranslation } from '@/i18n/useI18n';

export function LoginPage({ onComplete }: { onComplete: () => void }) {
	const { t } = useTranslation();
	const [username, setUsername] = useState('');
	const [password, setPassword] = useState('');
	const [checking, setChecking] = useState(false);
	const [errorMsg, setErrorMsg] = useState('');
	const passwordRef = useRef<HTMLInputElement>(null);

	const submit = async (event: React.FormEvent) => {
		event.preventDefault();
		setChecking(true);
		setErrorMsg('');
		try {
			await projectClient.post('/auth/login', { username, password }, undefined, {
				silent: true,
			});
			onComplete();
		} catch (error) {
			if (error instanceof ApiError && (error.status === 401 || error.status === 423)) {
				setErrorMsg(error.detail);
			} else {
				setErrorMsg(t('login.c03'));
			}
			setPassword('');
			window.setTimeout(() => passwordRef.current?.focus(), 0);
		} finally {
			setChecking(false);
		}
	};

	return (
		<div className="flex h-screen items-center justify-center bg-canvas">
			<Card className="w-full max-w-sm">
				<CardHeader>
					<CardTitle>{t('login.title')}</CardTitle>
					<CardDescription>{t('login.description')}</CardDescription>
				</CardHeader>
				<CardContent>
					<form onSubmit={submit}>
						<FieldGroup>
							<Field>
								<FieldLabel htmlFor="login-username">
									{t('login.username')}
								</FieldLabel>
								<Input
									id="login-username"
									value={username}
									onChange={(event) => setUsername(event.target.value)}
									required
								/>
							</Field>
							<Field>
								<FieldLabel htmlFor="login-password">
									{t('login.password')}
								</FieldLabel>
								<Input
									id="login-password"
									ref={passwordRef}
									type="password"
									value={password}
									onChange={(event) => setPassword(event.target.value)}
									required
								/>
							</Field>
							{errorMsg && (
								<Alert variant="destructive" role="alert">
									<CircleAlert />
									<AlertDescription>{errorMsg}</AlertDescription>
								</Alert>
							)}
							<Button type="submit" className="w-full" disabled={checking}>
								{checking && <Loader2 className="size-3.5 animate-spin" />}
								{checking ? t('login.loggingIn') : t('login.submit')}
							</Button>
						</FieldGroup>
					</form>
				</CardContent>
			</Card>
		</div>
	);
}
