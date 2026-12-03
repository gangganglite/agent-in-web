import { CircleAlert, Eye, EyeOff, Plus, Save, Trash } from 'lucide-react';
import { useState } from 'react';

import type { MCPClient, MCPClientStatus } from '@/api';
import { Alert, AlertDescription } from '@/components/ui/alert.tsx';
import { Button } from '@/components/ui/button.tsx';
import { Checkbox } from '@/components/ui/checkbox.tsx';
import {
	Dialog,
	DialogContent,
	DialogDescription,
	DialogFooter,
	DialogHeader,
	DialogTitle,
} from '@/components/ui/dialog.tsx';
import {
	Field,
	FieldContent,
	FieldDescription,
	FieldGroup,
	FieldLabel,
	FieldSet,
} from '@/components/ui/field.tsx';
import { Input } from '@/components/ui/input.tsx';
import { Spinner } from '@/components/ui/spinner.tsx';
import { Textarea } from '@/components/ui/textarea.tsx';
import { useTranslation } from '@/i18n/useI18n';

interface SecretRow {
	id: number;
	key: string;
	/** Empty means "keep the stored value". */
	value: string;
}

interface Props {
	/** The MCP being edited, as listed (secrets masked). */
	mcp: MCPClientStatus;
	onOpenChange: (open: boolean) => void;
	onSave: (name: string, client: MCPClient) => Promise<void>;
	/** Fetches the same MCP with its secrets in clear text. */
	onLoadSecrets: (name: string) => Promise<MCPClient>;
}

let nextRowId = 0;

function toRows(record: Record<string, string> | null | undefined): SecretRow[] {
	return Object.keys(record ?? {}).map((key) => ({ id: nextRowId++, key, value: '' }));
}

/**
 * Edits one MCP of an agent.
 *
 * Secrets — header values, environment values, URL query values — are
 * never sent to the browser with the list. They stay blank here, which
 * the server reads as "keep the stored value"; the eye button fetches
 * them on demand and drops them again when toggled off.
 */
export function EditMCPDialog({ mcp, onOpenChange, onSave, onLoadSecrets }: Props) {
	const { t } = useTranslation();
	const config = mcp.mcp_config;
	const isHttp = config.type === 'http_mcp';
	const [url, setUrl] = useState(isHttp ? config.url : '');
	const [command, setCommand] = useState(isHttp ? '' : config.command);
	const [args, setArgs] = useState(isHttp ? '' : (config.args ?? []).join('\n'));
	const [rows, setRows] = useState<SecretRow[]>(() =>
		toRows(isHttp ? config.headers : config.env),
	);
	const [keepAlive, setKeepAlive] = useState(mcp.is_stateful);
	const [revealed, setRevealed] = useState(false);
	const [maskedUrl] = useState(isHttp ? config.url : '');
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);

	const toggleReveal = async () => {
		if (revealed) {
			setRows((current) => current.map((row) => ({ ...row, value: '' })));
			if (isHttp) setUrl(maskedUrl);
			setRevealed(false);
			return;
		}
		setError(null);
		try {
			const full = await onLoadSecrets(mcp.name);
			const stored =
				full.mcp_config.type === 'http_mcp'
					? (full.mcp_config.headers ?? {})
					: (full.mcp_config.env ?? {});
			setRows((current) =>
				current.map((row) => ({ ...row, value: row.value || (stored[row.key] ?? '') })),
			);
			if (full.mcp_config.type === 'http_mcp' && url === maskedUrl) {
				setUrl(full.mcp_config.url);
			}
			setRevealed(true);
		} catch (e) {
			setError((e as Error).message);
		}
	};

	const handleSave = async () => {
		setBusy(true);
		setError(null);
		const secrets: Record<string, string> = {};
		for (const row of rows) {
			const key = row.key.trim();
			if (key) secrets[key] = row.value;
		}
		const client: MCPClient = isHttp
			? {
					name: mcp.name,
					is_stateful: keepAlive,
					stream_progress: mcp.stream_progress,
					mcp_config: { ...config, url: url.trim(), headers: secrets },
				}
			: {
					name: mcp.name,
					is_stateful: true,
					stream_progress: mcp.stream_progress,
					mcp_config: {
						...config,
						command: command.trim(),
						args: args
							.split('\n')
							.map((line) => line.trim())
							.filter(Boolean),
						env: secrets,
					},
				};
		try {
			await onSave(mcp.name, client);
			onOpenChange(false);
		} catch (e) {
			setError((e as Error).message);
		} finally {
			setBusy(false);
		}
	};

	return (
		<Dialog open onOpenChange={onOpenChange}>
			<DialogContent className="sm:max-w-2xl">
				<DialogHeader>
					<DialogTitle>{t('panel.mcp.editTitle', { name: mcp.name })}</DialogTitle>
					<DialogDescription>{t('panel.mcp.runningHint')}</DialogDescription>
				</DialogHeader>

				<div className="max-h-[60vh] overflow-y-auto scroll-fade">
					<FieldSet>
						<FieldGroup>
							{isHttp ? (
								<Field>
									<FieldLabel htmlFor="mcp-edit-url">
										{t('panel.mcp.url')}
									</FieldLabel>
									<Input
										id="mcp-edit-url"
										className="font-mono"
										value={url}
										onChange={(e) => setUrl(e.target.value)}
									/>
									<FieldDescription>{t('panel.mcp.urlHint')}</FieldDescription>
								</Field>
							) : (
								<>
									<Field>
										<FieldLabel htmlFor="mcp-edit-command">
											{t('panel.mcp.command')}
										</FieldLabel>
										<Input
											id="mcp-edit-command"
											className="font-mono"
											value={command}
											onChange={(e) => setCommand(e.target.value)}
										/>
									</Field>
									<Field>
										<FieldLabel htmlFor="mcp-edit-args">
											{t('panel.mcp.args')}
										</FieldLabel>
										<Textarea
											id="mcp-edit-args"
											className="font-mono"
											rows={3}
											value={args}
											onChange={(e) => setArgs(e.target.value)}
										/>
										<FieldDescription>
											{t('panel.mcp.argsHint')}
										</FieldDescription>
									</Field>
								</>
							)}

							<Field>
								<div className="flex items-center justify-between">
									<FieldLabel>
										{isHttp ? t('panel.mcp.headers') : t('panel.mcp.env')}
									</FieldLabel>
									<Button
										type="button"
										variant="ghost"
										size="icon-sm"
										aria-label={
											revealed ? t('copy.c14.hide') : t('copy.c14.show')
										}
										title={revealed ? t('copy.c14.hide') : t('copy.c14.show')}
										onClick={() => void toggleReveal()}
									>
										{revealed ? <EyeOff /> : <Eye />}
									</Button>
								</div>
								<div className="flex flex-col gap-y-2">
									{rows.map((row) => (
										<div key={row.id} className="flex items-center gap-x-2">
											<Input
												className="w-2/5 font-mono"
												aria-label={t('panel.mcp.secretKey')}
												value={row.key}
												onChange={(e) =>
													setRows((current) =>
														current.map((item) =>
															item.id === row.id
																? { ...item, key: e.target.value }
																: item,
														),
													)
												}
											/>
											<Input
												className="flex-1 font-mono"
												aria-label={t('panel.mcp.secretValue', {
													key: row.key,
												})}
												placeholder="••••••••"
												autoComplete="off"
												value={row.value}
												onChange={(e) =>
													setRows((current) =>
														current.map((item) =>
															item.id === row.id
																? { ...item, value: e.target.value }
																: item,
														),
													)
												}
											/>
											<Button
												type="button"
												variant="ghost"
												size="icon-sm"
												aria-label={t('common.delete')}
												onClick={() =>
													setRows((current) =>
														current.filter(
															(item) => item.id !== row.id,
														),
													)
												}
											>
												<Trash />
											</Button>
										</div>
									))}
									<Button
										type="button"
										variant="outline"
										size="sm"
										className="self-start"
										onClick={() =>
											setRows((current) => [
												...current,
												{ id: nextRowId++, key: '', value: '' },
											])
										}
									>
										<Plus />
										{t('common.add')}
									</Button>
								</div>
								<FieldDescription>{t('panel.mcp.secretHint')}</FieldDescription>
							</Field>

							{isHttp && (
								<Field orientation="horizontal">
									<Checkbox
										id="mcp-edit-keep-alive"
										checked={keepAlive}
										onCheckedChange={(v) => setKeepAlive(v === true)}
									/>
									<FieldContent>
										<FieldLabel htmlFor="mcp-edit-keep-alive">
											{t('dialog-mcp-create.keepAlive')}
										</FieldLabel>
										<FieldDescription>
											{t('dialog-mcp-create.keepAliveDesc')}
										</FieldDescription>
									</FieldContent>
								</Field>
							)}
						</FieldGroup>
					</FieldSet>
				</div>

				{error && (
					<Alert variant="destructive">
						<CircleAlert />
						<AlertDescription className="whitespace-pre-wrap">{error}</AlertDescription>
					</Alert>
				)}

				<DialogFooter>
					<Button variant="ghost" onClick={() => onOpenChange(false)} disabled={busy}>
						{t('common.cancel')}
					</Button>
					<Button onClick={() => void handleSave()} disabled={busy}>
						{busy ? <Spinner /> : <Save />}
						{t('common.save')}
					</Button>
				</DialogFooter>
			</DialogContent>
		</Dialog>
	);
}
