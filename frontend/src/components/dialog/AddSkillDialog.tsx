import { CircleAlert, FolderUp, PlusCircle } from 'lucide-react';
import { useRef, useState } from 'react';
import type { ReactNode } from 'react';

import { ApiError } from '@/api/client';
import { Alert, AlertDescription } from '@/components/ui/alert.tsx';
import { Button } from '@/components/ui/button.tsx';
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
import {
	Item,
	ItemContent,
	ItemDescription,
	ItemGroup,
	ItemMedia,
	ItemTitle,
} from '@/components/ui/item.tsx';
import { Spinner } from '@/components/ui/spinner.tsx';
import { useTranslation } from '@/i18n/useI18n';

interface Props {
	children: ReactNode;
	/**
	 * Upload a picked folder as a skill.
	 *
	 * @param files - The folder's files, carrying `webkitRelativePath`.
	 * @param replace - Replace the skill of the same name when it exists.
	 */
	onUpload: (files: File[], replace?: boolean) => Promise<void>;
}

/**
 * Adds a skill to an agent by picking a folder off disk.
 *
 * A folder whose skill name is already taken is not rejected outright:
 * the dialog asks (C-07) and re-sends with `replace` on confirmation.
 */
export function AddSkillDialog({ children, onUpload }: Props) {
	const { t } = useTranslation();
	const [open, setOpen] = useState(false);
	const [files, setFiles] = useState<File[]>([]);
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);
	const [replaceName, setReplaceName] = useState<string | null>(null);
	const input = useRef<HTMLInputElement>(null);

	const close = () => {
		setOpen(false);
		setFiles([]);
		setError(null);
		setReplaceName(null);
	};

	const handleUpload = async (replace: boolean) => {
		setBusy(true);
		setError(null);
		try {
			await onUpload(files, replace);
			close();
		} catch (e) {
			if (e instanceof ApiError && e.status === 409 && e.code === 'skill_exists') {
				setReplaceName(existingSkillName(e.detail));
			} else {
				setReplaceName(null);
				setError((e as Error).message);
			}
		} finally {
			setBusy(false);
		}
	};

	// The picked folder's own name, which is what the skill installs as.
	const root = files[0]?.webkitRelativePath.split('/')[0] ?? '';

	return (
		<Dialog open={open} onOpenChange={(next) => (next ? setOpen(true) : close())}>
			<DialogTrigger asChild>{children}</DialogTrigger>
			<DialogContent className="sm:max-w-2xl">
				<DialogHeader>
					<DialogTitle>{t('panel.skill.add')}</DialogTitle>
					<DialogDescription>{t('panel.skill.addDescription')}</DialogDescription>
				</DialogHeader>

				<div className="h-80 overflow-y-auto scroll-fade">
					<input
						ref={input}
						type="file"
						className="hidden"
						data-testid="skill-folder-input"
						// Non-standard but supported everywhere; React
						// has no typing for it, hence the cast.
						{...({
							webkitdirectory: '',
							directory: '',
						} as Record<string, string>)}
						onChange={(e) => {
							setFiles(Array.from(e.target.files ?? []));
							setError(null);
							setReplaceName(null);
							e.target.value = '';
						}}
					/>
					{files.length === 0 ? (
						<Empty className="border-none py-10">
							<EmptyHeader>
								<EmptyMedia variant="icon">
									<FolderUp />
								</EmptyMedia>
								<EmptyTitle>{t('panel.skill.pickFolderTitle')}</EmptyTitle>
								<EmptyDescription>
									{t('panel.skill.pickFolderDescription')}
								</EmptyDescription>
							</EmptyHeader>
							<Button onClick={() => input.current?.click()}>
								<FolderUp />
								{t('panel.skill.pickFolder')}
							</Button>
						</Empty>
					) : (
						<ItemGroup className="gap-1">
							<Item variant="muted">
								<ItemMedia>
									<FolderUp />
								</ItemMedia>
								<ItemContent>
									<ItemTitle>
										<span className="font-medium">{root}</span>
									</ItemTitle>
									<ItemDescription>
										{t('panel.skill.fileCount', {
											count: files.length,
										})}
									</ItemDescription>
								</ItemContent>
								<Button
									variant="ghost"
									size="sm"
									disabled={busy}
									onClick={() => input.current?.click()}
								>
									{t('panel.skill.pickAnother')}
								</Button>
							</Item>
							{files.map((file) => (
								<Item key={file.webkitRelativePath} size="sm">
									<ItemContent>
										<ItemTitle>
											<span className="truncate font-mono text-xs">
												{file.webkitRelativePath}
											</span>
										</ItemTitle>
									</ItemContent>
									<span className="shrink-0 text-xs text-muted-foreground">
										{formatBytes(file.size)}
									</span>
								</Item>
							))}
						</ItemGroup>
					)}
				</div>

				{replaceName !== null && (
					<Alert role="alertdialog">
						<CircleAlert />
						<AlertDescription>{t('copy.c07', { name: replaceName })}</AlertDescription>
					</Alert>
				)}
				{error && (
					<Alert variant="destructive">
						<CircleAlert />
						<AlertDescription className="whitespace-pre-wrap">{error}</AlertDescription>
					</Alert>
				)}

				<DialogFooter>
					<Button variant="ghost" onClick={close} disabled={busy}>
						{t('common.cancel')}
					</Button>
					{replaceName !== null ? (
						<Button
							variant="destructive"
							onClick={() => void handleUpload(true)}
							disabled={busy}
						>
							{busy && <Spinner />}
							{t('panel.skill.replace')}
						</Button>
					) : (
						<Button
							onClick={() => void handleUpload(false)}
							disabled={files.length === 0 || busy}
						>
							{busy ? <Spinner /> : <PlusCircle />}
							{t('common.add')}
						</Button>
					)}
				</DialogFooter>
			</DialogContent>
		</Dialog>
	);
}

/** Reads the clashing skill's name out of the 409 detail. */
function existingSkillName(detail: string): string {
	try {
		return String((JSON.parse(detail) as { name?: unknown }).name ?? '');
	} catch {
		return '';
	}
}

/** Renders a byte count at the largest unit that keeps it readable. */
function formatBytes(bytes: number): string {
	if (bytes < 1024) return `${bytes} B`;
	if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
	return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
