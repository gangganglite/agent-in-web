import { CircleAlert, FolderUp, PlusCircle } from 'lucide-react';
import { useRef, useState } from 'react';
import type { ReactNode } from 'react';

import type { MCPClient } from '@/api';
import {
	agentAssetsApi,
	type ImportResult,
	type ImportSkipped,
	type UploadEntry,
} from '@/api/agentAssets';
import { Alert, AlertDescription } from '@/components/ui/alert.tsx';
import { Badge } from '@/components/ui/badge.tsx';
import { Button } from '@/components/ui/button.tsx';
import { Checkbox } from '@/components/ui/checkbox.tsx';
import {
	Dialog,
	DialogContent,
	DialogDescription,
	DialogFooter,
	DialogHeader,
	DialogTitle,
	DialogTrigger,
} from '@/components/ui/dialog.tsx';
import {
	Empty,
	EmptyDescription,
	EmptyHeader,
	EmptyMedia,
	EmptyTitle,
} from '@/components/ui/empty.tsx';
import { Field, FieldLabel } from '@/components/ui/field.tsx';
import { Input } from '@/components/ui/input.tsx';
import { Spinner } from '@/components/ui/spinner.tsx';
import { useTranslation } from '@/i18n/useI18n';
import { scanDirectory, type ScanResult } from '@/lib/importScan';

interface Props {
	children: ReactNode;
	/** Names of the agents that already exist, for the C-04 check. */
	existingNames: string[];
	/**
	 * Called after an agent has been created.
	 *
	 * @param agentId - The new agent's id.
	 */
	onImported: (agentId: string) => void | Promise<void>;
}

/** A checkbox row of the preview. */
function Row({
	id,
	checked,
	disabled,
	onChange,
	children,
}: {
	id: string;
	checked: boolean;
	disabled?: boolean;
	onChange: (checked: boolean) => void;
	children: ReactNode;
}) {
	return (
		<div className="flex items-center gap-x-2 py-0.5">
			<Checkbox
				id={id}
				checked={checked}
				disabled={disabled}
				onCheckedChange={(value) => onChange(value === true)}
			/>
			<label htmlFor={id} className="flex min-w-0 flex-wrap items-center gap-x-2 text-sm">
				{children}
			</label>
		</div>
	);
}

/**
 * Imports an operations directory as a new agent (UI-02).
 *
 * Everything up to the final confirmation happens in the browser: the
 * folder is classified by `scanDirectory`, and only what the user leaves
 * ticked is uploaded. Cancelling sends nothing.
 */
export function ImportDirectoryDialog({ children, existingNames, onImported }: Props) {
	const { t } = useTranslation();
	const [open, setOpen] = useState(false);
	const [scan, setScan] = useState<ScanResult | null>(null);
	const [scanning, setScanning] = useState(false);
	const [empty, setEmpty] = useState(false);
	const [name, setName] = useState('');
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);
	const [result, setResult] = useState<ImportResult | null>(null);
	const input = useRef<HTMLInputElement>(null);

	const reset = () => {
		setScan(null);
		setScanning(false);
		setEmpty(false);
		setName('');
		setError(null);
		setResult(null);
	};

	const close = () => {
		setOpen(false);
		reset();
	};

	const handlePick = async (files: File[]) => {
		reset();
		if (files.length === 0) return;
		setScanning(true);
		const folderName = files[0].webkitRelativePath.split('/')[0] ?? '';
		const scanned = await scanDirectory(
			folderName,
			files.map((file) => ({
				path: file.webkitRelativePath.split('/').slice(1).join('/'),
				file,
			})),
		);
		setScanning(false);
		const recognised =
			scanned.rules !== null ||
			scanned.skills.length > 0 ||
			scanned.mcps.length > 0 ||
			scanned.references.length > 0 ||
			scanned.skipped.some((item) => item.kind === 'mcp');
		if (!recognised) {
			setEmpty(true);
			return;
		}
		setScan(scanned);
		setName(folderName);
	};

	const trimmed = name.trim();
	const duplicate = existingNames.includes(trimmed);

	const handleImport = async () => {
		if (!scan) return;
		setBusy(true);
		setError(null);
		const entries: UploadEntry[] = [];
		const rules = scan.rules?.checked ?? false;
		if (scan.rules && rules) entries.push({ path: 'AGENTS.md', file: scan.rules.file });
		const skills = scan.skills.filter((skill) => skill.checked);
		for (const skill of skills) {
			skill.files.forEach((file, index) => entries.push({ path: skill.paths[index], file }));
		}
		const references = scan.references.filter((reference) => reference.checked);
		for (const reference of references) {
			entries.push({ path: reference.path, file: reference.file });
		}
		try {
			const imported = await agentAssetsApi.importDirectory(
				{
					name: trimmed,
					rules,
					skills: skills.map((skill) => skill.dir),
					mcps: scan.mcps
						.filter((mcp) => mcp.checked)
						.map((mcp) => mcp.client as unknown as MCPClient),
					references: references.map((reference) => reference.path),
				},
				entries,
			);
			setResult(imported);
			await onImported(imported.agent_id);
		} catch (e) {
			const reason = (e as Error).message;
			// The server already words a failed import as C-11.
			setError(reason.startsWith('导入没有完成') ? reason : t('copy.c11', { reason }));
		} finally {
			setBusy(false);
		}
	};

	const skippedLines: ImportSkipped[] = result
		? [
				...(scan?.skipped ?? []).map((item) => ({
					kind: item.kind,
					name: item.name,
					reason: t(`import.reason.${item.reason}`),
				})),
				...result.skipped,
			]
		: [];

	const update = (mutate: (draft: ScanResult) => void) => {
		setScan((current) => {
			if (!current) return current;
			const draft: ScanResult = {
				...current,
				rules: current.rules ? { ...current.rules } : null,
				skills: current.skills.map((skill) => ({ ...skill })),
				mcps: current.mcps.map((mcp) => ({ ...mcp })),
				references: current.references.map((reference) => ({ ...reference })),
			};
			mutate(draft);
			return draft;
		});
	};

	const validSkills = scan?.skills.filter((skill) => !skill.invalidReason).length ?? 0;

	return (
		<Dialog open={open} onOpenChange={(next) => (next ? setOpen(true) : close())}>
			<DialogTrigger asChild>{children}</DialogTrigger>
			<DialogContent className="sm:max-w-2xl">
				<DialogHeader>
					<DialogTitle>{t('import.title')}</DialogTitle>
					<DialogDescription>{t('import.intro')}</DialogDescription>
				</DialogHeader>

				<input
					ref={input}
					type="file"
					className="hidden"
					data-testid="import-folder-input"
					{...({ webkitdirectory: '', directory: '' } as Record<string, string>)}
					onChange={(e) => {
						const files = Array.from(e.target.files ?? []);
						e.target.value = '';
						void handlePick(files);
					}}
				/>

				<div className="max-h-[60vh] min-h-40 overflow-y-auto scroll-fade">
					{result ? (
						<div className="flex flex-col gap-y-3 text-sm" data-testid="import-result">
							<p>
								{t('copy.c10', {
									name: result.name,
									rules: result.rules_imported
										? t('import.rulesImported')
										: t('import.rulesNotImported'),
									skills: result.skills,
									mcps: result.mcps,
									references: result.references,
								})}
							</p>
							{skippedLines.length > 0 && (
								<div>
									<p>{t('import.skipped')}</p>
									{skippedLines.map((item, index) => (
										<p
											key={`${item.kind}:${item.name}:${index}`}
											className="text-muted-foreground"
										>
											{item.name}：{item.reason}
										</p>
									))}
								</div>
							)}
						</div>
					) : scanning ? (
						<div className="flex items-center justify-center gap-x-2 py-10 text-sm text-muted-foreground">
							<Spinner />
							{t('import.scanning')}
						</div>
					) : !scan ? (
						<Empty className="border-none py-6">
							<EmptyHeader>
								<EmptyMedia variant="icon">
									<FolderUp />
								</EmptyMedia>
								<EmptyTitle>{t('import.pick')}</EmptyTitle>
								<EmptyDescription>{t('copy.c13')}</EmptyDescription>
							</EmptyHeader>
							{empty && (
								<Alert variant="destructive">
									<CircleAlert />
									<AlertDescription>{t('copy.c05')}</AlertDescription>
								</Alert>
							)}
							<Button onClick={() => input.current?.click()}>
								<FolderUp />
								{t('import.pick')}
							</Button>
						</Empty>
					) : (
						<div className="flex flex-col gap-y-4" data-testid="import-preview">
							<div className="flex items-center justify-between gap-x-2 text-sm">
								<span className="min-w-0 truncate">
									{t('import.selected', { name: scan.folderName })}
								</span>
								<Button
									variant="ghost"
									size="sm"
									disabled={busy}
									onClick={() => input.current?.click()}
								>
									{t('import.pickAnother')}
								</Button>
							</div>

							<Field data-invalid={duplicate || undefined}>
								<FieldLabel htmlFor="import-agent-name">
									{t('import.name')}
								</FieldLabel>
								<Input
									id="import-agent-name"
									value={name}
									aria-invalid={duplicate || undefined}
									onChange={(e) => setName(e.target.value)}
								/>
								{duplicate && (
									<p role="alert" className="text-sm text-destructive">
										{t('copy.c04')}
									</p>
								)}
							</Field>

							<section>
								<h4 className="text-sm font-medium">{t('import.rules')}</h4>
								{scan.rules ? (
									<Row
										id="import-rules"
										checked={scan.rules.checked}
										onChange={(checked) =>
											update((draft) => {
												if (draft.rules) draft.rules.checked = checked;
											})
										}
									>
										{t('import.rulesFound', { count: scan.rules.chars })}
									</Row>
								) : (
									<p className="text-sm text-muted-foreground">
										{t('import.rulesMissing')}
									</p>
								)}
							</section>

							<section>
								<h4 className="text-sm font-medium">
									{t('import.skills')}{' '}
									<span className="font-normal text-muted-foreground">
										{t('import.skillsSummary', {
											valid: validSkills,
											invalid: scan.skills.length - validSkills,
										})}
									</span>
								</h4>
								{scan.skills.length === 0 && (
									<p className="text-sm text-muted-foreground">
										{t('import.none')}
									</p>
								)}
								{scan.skills.map((skill, index) => (
									<Row
										key={skill.dir}
										id={`import-skill-${index}`}
										checked={skill.checked}
										disabled={!!skill.invalidReason}
										onChange={(checked) =>
											update((draft) => {
												draft.skills[index].checked = checked;
											})
										}
									>
										<span className="font-mono">{skill.name || skill.dir}</span>
										{skill.invalidReason ? (
											<span className="text-destructive">
												{t(`import.reason.${skill.invalidReason}`)}
											</span>
										) : (
											<span className="line-clamp-1 text-muted-foreground">
												{skill.description}
											</span>
										)}
									</Row>
								))}
							</section>

							<section>
								<h4 className="text-sm font-medium">{t('import.mcps')}</h4>
								{scan.mcps.length === 0 && (
									<p className="text-sm text-muted-foreground">
										{t('import.none')}
									</p>
								)}
								{scan.mcps.map((mcp, index) => (
									<Row
										key={String(mcp.client.name)}
										id={`import-mcp-${index}`}
										checked={mcp.checked}
										onChange={(checked) =>
											update((draft) => {
												draft.mcps[index].checked = checked;
											})
										}
									>
										<span className="font-mono">{String(mcp.client.name)}</span>
										<span className="text-muted-foreground">
											{mcp.kind === 'http'
												? t('import.mcpHttp')
												: t('import.mcpStdio')}
										</span>
									</Row>
								))}
							</section>

							<section>
								<h4 className="text-sm font-medium">{t('import.references')}</h4>
								{scan.references.length === 0 && (
									<p className="text-sm text-muted-foreground">
										{t('import.none')}
									</p>
								)}
								{scan.references.map((reference, index) => (
									<Row
										key={reference.path}
										id={`import-reference-${index}`}
										checked={reference.checked}
										onChange={(checked) =>
											update((draft) => {
												draft.references[index].checked = checked;
											})
										}
									>
										<span className="break-all font-mono">
											{reference.path}
										</span>
										{reference.looksLikeCredential && (
											<Badge variant="outline" className="text-amber-600">
												{t('import.credentialLike')}
											</Badge>
										)}
									</Row>
								))}
							</section>

							{scan.skipped.length > 0 && (
								<section className="text-sm text-muted-foreground">
									<p>{t('import.skipped')}</p>
									{scan.skipped.map((item, index) => (
										<p key={`${item.kind}:${item.name}:${index}`}>
											{item.name}：{t(`import.reason.${item.reason}`)}
										</p>
									))}
								</section>
							)}

							<p className="text-sm text-muted-foreground">{t('copy.c13')}</p>
						</div>
					)}
				</div>

				{error && (
					<Alert variant="destructive">
						<CircleAlert />
						<AlertDescription className="whitespace-pre-wrap">{error}</AlertDescription>
					</Alert>
				)}

				<DialogFooter>
					{result ? (
						<Button onClick={close}>{t('import.done')}</Button>
					) : (
						<>
							<Button variant="ghost" onClick={close} disabled={busy}>
								{t('common.cancel')}
							</Button>
							<Button
								onClick={() => void handleImport()}
								disabled={!scan || !trimmed || duplicate || busy}
							>
								{busy ? <Spinner /> : <PlusCircle />}
								{busy ? t('import.importing') : t('import.submit')}
							</Button>
						</>
					)}
				</DialogFooter>
			</DialogContent>
		</Dialog>
	);
}
