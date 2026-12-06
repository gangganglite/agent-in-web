import { useEffect, useState } from 'react';

import { modelDraft, serializeCatalog } from './modelCatalogDraft';
import { ModelCatalogEditor, type CatalogError } from './ModelCatalogEditor';
import { credentialApi, type CredentialView } from '@/api';
import { ApiError } from '@/api/client';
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
import { formatApiErrorForAlert } from '@/lib/api-error';

interface Props {
	open: boolean;
	onOpenChange: (open: boolean) => void;
	credential?: CredentialView;
	onChange?: (id: string) => void;
}

export function CredentialDialog({ open, ...props }: Props) {
	return open ? <CredentialForm key={props.credential?.id ?? 'new'} {...props} /> : null;
}

function CredentialForm({ credential, onOpenChange, onChange }: Omit<Props, 'open'>) {
	const { t } = useTranslation();
	const { create, update } = useCredentials();
	const [name, setName] = useState(credential?.data.name ?? '');
	const [baseUrl, setBaseUrl] = useState(credential?.data.base_url ?? '');
	const [apiKey, setApiKey] = useState('');
	const [version, setVersion] = useState(credential?.updated_at ?? '');
	const [rows, setRows] = useState(() => (credential?.data.models ?? []).map(modelDraft));
	const [error, setError] = useState<CatalogError>();
	const [notice, setNotice] = useState('');
	const [busy, setBusy] = useState(false);
	const [conflict, setConflict] = useState(false);

	useEffect(() => {
		if (error) document.getElementById(`model-${error.uid}-${error.field}`)?.focus();
	}, [error]);

	const reload = async () => {
		if (!credential) return;
		setBusy(true);
		try {
			const { credentials } = await credentialApi.list();
			const latest = credentials.find((c) => c.id === credential.id);
			if (!latest) {
				setNotice(t('catalog.deleted'));
				return;
			}
			setName(latest.data.name);
			setBaseUrl(latest.data.base_url ?? '');
			setApiKey('');
			setVersion(latest.updated_at);
			setRows(latest.data.models.map(modelDraft));
			setError(undefined);
			setNotice('');
			setConflict(false);
			onChange?.(latest.id);
		} catch {
			setNotice(t('catalog.reloadFailed'));
		} finally {
			setBusy(false);
		}
	};

	const submit = async () => {
		const result = serializeCatalog(rows);
		if ('error' in result) {
			const problem = result.error;
			if (problem.field !== 'id')
				setRows(
					rows.map((row) => (row.uid === problem.uid ? { ...row, expanded: true } : row)),
				);
			setError(problem);
			return;
		}
		const fields = { name: name.trim(), base_url: baseUrl.trim(), models: result.models };
		setBusy(true);
		setNotice('');
		try {
			let id: string;
			if (credential) {
				await update(credential.id, {
					data: {
						...fields,
						expected_updated_at: version,
						...(apiKey.trim() ? { api_key: apiKey } : {}),
					},
				});
				id = credential.id;
			} else {
				const created = await create({ data: { ...fields, api_key: apiKey } });
				id = created.credential_id;
			}
			onOpenChange(false);
			onChange?.(id);
		} catch (e) {
			if (e instanceof ApiError && e.status === 409) {
				setConflict(true);
				setNotice(t('catalog.conflict'));
			} else if (e instanceof ApiError && e.status === 422) {
				setNotice(formatApiErrorForAlert(e));
			} else {
				setNotice(
					e instanceof ApiError && e.status === 404
						? t('catalog.deleted')
						: t('catalog.saveFailed'),
				);
			}
		} finally {
			setBusy(false);
		}
	};
	const prefix = credential ? 'dialog-credential-edit' : 'dialog-credential-create';
	return (
		<Dialog
			open
			onOpenChange={(v) => {
				if (!busy) onOpenChange(v);
			}}
		>
			<DialogContent className="flex max-h-[90dvh] flex-col sm:max-w-2xl">
				<DialogHeader>
					<DialogTitle>{t(prefix + '.title')}</DialogTitle>
					<DialogDescription>{t(prefix + '.description')}</DialogDescription>
				</DialogHeader>
				<form
					className="flex min-h-0 flex-col gap-4"
					onSubmit={(e) => {
						e.preventDefault();
						if (!busy && !conflict) void submit();
					}}
				>
					<div className="min-h-0 overflow-y-auto">
						<fieldset disabled={busy} className="grid min-w-0 gap-5 px-1 py-1">
							<FieldGroup>
								<Field>
									<FieldLabel htmlFor="credential-name">
										{t('credential.fields.name')}
									</FieldLabel>
									<Input
										id="credential-name"
										value={name}
										onChange={(e) => setName(e.target.value)}
										required
									/>
								</Field>
								<Field>
									<FieldLabel htmlFor="credential-url">
										{t('credential.fields.baseUrl')}
									</FieldLabel>
									<Input
										id="credential-url"
										value={baseUrl}
										onChange={(e) => setBaseUrl(e.target.value)}
									/>
								</Field>
								<Field>
									<FieldLabel htmlFor="credential-key">
										{t('credential.fields.apiKey')}
									</FieldLabel>
									<Input
										type="password"
										id="credential-key"
										value={apiKey}
										onChange={(e) => setApiKey(e.target.value)}
										required={!credential}
									/>
									{credential && (
										<FieldDescription>
											{t('credential.secretUnchangedHint')}
										</FieldDescription>
									)}
								</Field>
							</FieldGroup>
							<ModelCatalogEditor
								rows={rows}
								error={error}
								onChange={(next) => {
									setRows(next);
									setError(undefined);
								}}
							/>
						</fieldset>
					</div>
					{notice && (
						<div
							role="alert"
							className="flex flex-wrap items-center gap-2 text-sm text-destructive"
						>
							{notice}
							{conflict && (
								<Button
									type="button"
									size="sm"
									variant="outline"
									disabled={busy}
									onClick={() => void reload()}
								>
									{t('catalog.reload')}
								</Button>
							)}
						</div>
					)}
					<DialogFooter>
						<Button
							type="button"
							variant="ghost"
							disabled={busy}
							onClick={() => onOpenChange(false)}
						>
							{t('common.cancel')}
						</Button>
						<Button
							type="submit"
							disabled={
								busy || conflict || !name.trim() || (!credential && !apiKey.trim())
							}
						>
							{credential
								? t(busy ? 'common.saving' : 'common.save')
								: t(busy ? 'common.creating' : 'common.create')}
						</Button>
					</DialogFooter>
				</form>
			</DialogContent>
		</Dialog>
	);
}
