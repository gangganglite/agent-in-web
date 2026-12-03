import { ArrowLeft, File, Folder, FolderOpen, Pencil, Save } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { toast } from 'sonner';

import { agentAssetsApi, type FileEntry } from '@/api/agentAssets';
import { ApiError } from '@/api/client';
import { PanelEmpty } from '@/components/panel/PanelEmpty';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { useTranslation } from '@/i18n/useI18n';

interface OpenFile {
	path: string;
	/** `null` when the file cannot be shown as text (C-15). */
	content: string | null;
	/** Why the file cannot be shown; only set when `content` is `null`. */
	reason: string | null;
}

/**
 * Content body for the Files dock panel: browse the agent's working
 * directory and view or edit its text files.
 *
 * Creating, deleting and renaming are deliberately absent, and the
 * system-managed directories never appear — the server filters them.
 *
 * @param agentId - The agent whose working directory is shown.
 * @returns The files panel body.
 */
export function FilesPanel({ agentId }: { agentId: string | null }) {
	const { t } = useTranslation();
	const [path, setPath] = useState('');
	const [entries, setEntries] = useState<FileEntry[]>([]);
	const [openFile, setOpenFile] = useState<OpenFile | null>(null);
	const [draft, setDraft] = useState<string | null>(null);
	const [loading, setLoading] = useState(false);
	const [saving, setSaving] = useState(false);

	const load = useCallback(
		async (nextPath: string) => {
			if (!agentId) return;
			setLoading(true);
			try {
				const res = await agentAssetsApi.files(agentId, nextPath);
				setEntries(res.entries);
				setPath(nextPath);
			} catch {
				setEntries([]);
			} finally {
				setLoading(false);
			}
		},
		[agentId],
	);

	useEffect(() => {
		void load('');
	}, [load]);

	const open = async (filePath: string) => {
		if (!agentId) return;
		setDraft(null);
		try {
			const res = await agentAssetsApi.fileContent(agentId, filePath);
			setOpenFile({ path: filePath, content: res.content, reason: null });
		} catch (e) {
			const reason =
				e instanceof ApiError && e.status === 415 ? t('copy.c15') : (e as Error).message;
			setOpenFile({ path: filePath, content: null, reason });
		}
	};

	const save = async () => {
		if (!agentId || !openFile || draft === null) return;
		setSaving(true);
		try {
			await agentAssetsApi.saveFile(agentId, openFile.path, draft);
			setOpenFile({ ...openFile, content: draft });
			setDraft(null);
			toast.success(t('files.saved'));
		} finally {
			setSaving(false);
		}
	};

	if (openFile) {
		return (
			<div data-testid="files-panel" className="flex min-h-0 flex-1 flex-col gap-y-2">
				<div className="flex items-center gap-x-2">
					<Button
						variant="ghost"
						size="sm"
						onClick={() => {
							setOpenFile(null);
							setDraft(null);
						}}
					>
						<ArrowLeft />
						{t('common.back')}
					</Button>
					<span
						className="min-w-0 flex-1 truncate font-mono text-xs"
						title={openFile.path}
					>
						{openFile.path}
					</span>
					{openFile.content !== null &&
						(draft === null ? (
							<Button
								size="sm"
								variant="secondary"
								onClick={() => setDraft(openFile.content)}
							>
								<Pencil />
								{t('files.edit')}
							</Button>
						) : (
							<Button
								size="sm"
								disabled={saving || draft === openFile.content}
								onClick={() => void save()}
							>
								<Save />
								{t('common.save')}
							</Button>
						))}
				</div>
				{openFile.content === null ? (
					<Alert>
						<AlertDescription>{openFile.reason}</AlertDescription>
					</Alert>
				) : draft === null ? (
					<pre
						data-testid="file-content"
						className="min-h-0 flex-1 overflow-auto whitespace-pre-wrap rounded-md bg-muted p-3 font-mono text-xs"
					>
						{openFile.content}
					</pre>
				) : (
					<Textarea
						aria-label={openFile.path}
						className="min-h-0 flex-1 resize-none font-mono text-xs"
						value={draft}
						onChange={(e) => setDraft(e.target.value)}
					/>
				)}
			</div>
		);
	}

	const parent = path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '';

	return (
		<div data-testid="files-panel" className="flex min-h-0 flex-1 flex-col gap-y-2">
			<div className="flex items-center gap-x-2">
				<Button
					variant="ghost"
					size="sm"
					disabled={!path}
					onClick={() => void load(parent)}
				>
					<ArrowLeft />
					{t('common.back')}
				</Button>
				<span className="min-w-0 truncate font-mono text-xs text-muted-foreground">
					/{path}
				</span>
			</div>
			{loading ? (
				<div className="flex flex-1 items-center justify-center">
					<p className="text-sm text-muted-foreground">{t('panel.loading')}</p>
				</div>
			) : entries.length === 0 ? (
				<PanelEmpty icon={FolderOpen} title={t('files.empty')} description="" />
			) : (
				<div className="flex min-h-0 flex-1 flex-col overflow-y-auto scroll-fade">
					{entries.map((entry) => (
						<button
							type="button"
							key={entry.path}
							className="flex w-full items-center gap-x-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-accent"
							onClick={() =>
								entry.type === 'directory'
									? void load(entry.path)
									: void open(entry.path)
							}
						>
							{entry.type === 'directory' ? (
								<Folder className="size-4 shrink-0" />
							) : (
								<File className="size-4 shrink-0" />
							)}
							<span className="truncate">{entry.name}</span>
						</button>
					))}
				</div>
			)}
		</div>
	);
}
