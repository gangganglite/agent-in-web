import { CircleAlert, Loader2, Save } from 'lucide-react';
import { useEffect, useState } from 'react';

import type { CredentialView } from '@/api';
import { Button } from '@/components/ui/button';
import {
	Dialog,
	DialogContent,
	DialogHeader,
	DialogTitle,
	DialogDescription,
	DialogFooter,
} from '@/components/ui/dialog';
import { Field, FieldGroup, FieldLabel, FieldDescription } from '@/components/ui/field';
import { Input } from '@/components/ui/input';
import { useCredentials } from '@/hooks/useCredentials';
import { useTranslation } from '@/i18n/useI18n';

interface Props {
	open: boolean;
	onOpenChange: (open: boolean) => void;
	credential: CredentialView;
	onUpdated?: () => void;
}

export function EditCredentialDialog({ open, onOpenChange, credential, onUpdated }: Props) {
	const { update } = useCredentials();
	const { t } = useTranslation();
	const [name, setName] = useState('');
	const [baseUrl, setBaseUrl] = useState('');
	const [apiKey, setApiKey] = useState('');
	const [submitting, setSubmitting] = useState(false);

	useEffect(() => {
		if (!open) return;
		setName(String(credential.data.name ?? ''));
		setBaseUrl(String(credential.data.base_url ?? ''));
		setApiKey('');
	}, [open, credential]);

	const submit = async () => {
		setSubmitting(true);
		try {
			await update(credential.id, {
				data: { name, base_url: baseUrl, ...(apiKey ? { api_key: apiKey } : {}) },
			});
			onOpenChange(false);
			onUpdated?.();
		} finally {
			setSubmitting(false);
		}
	};

	return (
		<Dialog open={open} onOpenChange={onOpenChange}>
			<DialogContent className="!w-[500px] !max-w-[500px]">
				<DialogHeader>
					<DialogTitle>{t('dialog-credential-edit.title')}</DialogTitle>
					<DialogDescription>{t('dialog-credential-edit.description')}</DialogDescription>
				</DialogHeader>
				<FieldGroup>
					<Field>
						<FieldLabel htmlFor="edit-credential-name">
							{t('credential.fields.name')}
						</FieldLabel>
						<Input
							id="edit-credential-name"
							value={name}
							onChange={(e) => setName(e.target.value)}
						/>
					</Field>
					<Field>
						<FieldLabel htmlFor="edit-credential-base-url">
							{t('credential.fields.baseUrl')}
						</FieldLabel>
						<Input
							id="edit-credential-base-url"
							value={baseUrl}
							onChange={(e) => setBaseUrl(e.target.value)}
						/>
					</Field>
					<Field>
						<FieldLabel htmlFor="edit-credential-api-key">
							{t('credential.fields.apiKey')}
						</FieldLabel>
						<Input
							id="edit-credential-api-key"
							type="password"
							value={apiKey}
							onChange={(e) => setApiKey(e.target.value)}
						/>
						<FieldDescription>{t('credential.secretUnchangedHint')}</FieldDescription>
					</Field>
				</FieldGroup>
				<DialogFooter>
					<Button
						variant="ghost"
						onClick={() => onOpenChange(false)}
						disabled={submitting}
					>
						<CircleAlert className="size-3.5" />
						{t('common.cancel')}
					</Button>
					<Button onClick={() => void submit()} disabled={submitting || !name}>
						{submitting ? (
							<Loader2 className="size-3.5 animate-spin" />
						) : (
							<Save className="size-3.5" />
						)}
						{submitting ? t('common.saving') : t('common.save')}
					</Button>
				</DialogFooter>
			</DialogContent>
		</Dialog>
	);
}
