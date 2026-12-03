import { FileX, PlusCircle, Search, SearchX, Trash } from 'lucide-react';
import { useState } from 'react';

import type { Skill } from '@/api';
import { AddSkillDialog } from '@/components/dialog/AddSkillDialog.tsx';
import { DeleteDialog } from '@/components/dialog/DeleteDialog.tsx';
import { PanelEmpty } from '@/components/panel/PanelEmpty';
import { Avatar, AvatarFallback } from '@/components/ui/avatar.tsx';
import { Button } from '@/components/ui/button';
import {
	Dialog,
	DialogContent,
	DialogDescription,
	DialogHeader,
	DialogTitle,
} from '@/components/ui/dialog';
import { InputGroup, InputGroupAddon, InputGroupInput } from '@/components/ui/input-group';
import {
	Item,
	ItemActions,
	ItemContent,
	ItemDescription,
	ItemMedia,
	ItemTitle,
} from '@/components/ui/item';
import { useTranslation } from '@/i18n/useI18n.ts';

interface SkillPanelProps {
	/** The skills equipped in the workspace. */
	skills: Skill[];
	/** Whether the skill list is still loading. */
	loading?: boolean;
	/**
	 * Upload a picked folder as a skill.
	 *
	 * @param files - The folder's files, carrying `webkitRelativePath`.
	 * @param replace - Replace the same-named skill when it exists.
	 */
	onUpload: (files: File[], replace?: boolean) => Promise<void>;
	/**
	 * Remove a skill by name.
	 *
	 * @param name - The skill name to remove.
	 */
	onRemove: (name: string) => Promise<void>;
	/**
	 * Fetch the full `SKILL.md` of one skill.
	 *
	 * @param name - The skill name.
	 */
	onLoadMarkdown: (name: string) => Promise<string>;
}

/**
 * Pure content body for the Skill dock panel: a search box, the list
 * of equipped skills, and an "Add Skill" action. Holds only local UI
 * state (search text, delete confirmation target); all data arrives
 * via props so it owns no data fetching.
 *
 * Renders without its own header/border — the surrounding `Panel`
 * chrome (from `PanelDock`) provides those.
 *
 * @param skills - The skills to list.
 * @param loading - Whether the list is loading.
 * @param onUpload - Folder-upload callback.
 * @param onRemove - Remove-skill callback.
 * @param onLoadMarkdown - Loads the full `SKILL.md` for the detail view.
 * @returns The skill panel body.
 */
export function SkillPanel({
	skills,
	loading = false,
	onUpload,
	onRemove,
	onLoadMarkdown,
}: SkillPanelProps) {
	const { t } = useTranslation();
	const [search, setSearch] = useState('');
	const [deleteOpen, setDeleteOpen] = useState(false);
	const [deleteTarget, setDeleteTarget] = useState<string | null>(null);
	const [detail, setDetail] = useState<{
		name: string;
		description: string;
		markdown: string | null;
	} | null>(null);

	const openDetail = async (skill: Skill) => {
		setDetail({ name: skill.name, description: skill.description, markdown: null });
		try {
			const markdown = await onLoadMarkdown(skill.name);
			setDetail((current) =>
				current?.name === skill.name ? { ...current, markdown } : current,
			);
		} catch {
			setDetail((current) => (current?.name === skill.name ? null : current));
		}
	};

	const filtered = search
		? skills.filter((s) => s.name.toLowerCase().includes(search.toLowerCase()))
		: skills;

	return (
		<div className="flex flex-col flex-1 min-h-0 gap-y-2">
			<span className="text-muted-foreground text-sm">{t('panel.skill.description')}</span>
			<InputGroup>
				<InputGroupInput
					placeholder={t('panel.skill.searchPlaceholder')}
					value={search}
					onChange={(e) => setSearch(e.target.value)}
				/>
				<InputGroupAddon align="inline-end">
					<Search />
				</InputGroupAddon>
			</InputGroup>

			{loading ? (
				<div className="flex flex-1 items-center justify-center">
					<p className="text-muted-foreground text-sm">{t('panel.loading')}</p>
				</div>
			) : filtered.length === 0 ? (
				<PanelEmpty
					icon={search ? SearchX : FileX}
					title={search ? t('panel.search.emptyTitle') : t('panel.skill.emptyTitle')}
					description={
						search
							? t('panel.search.emptyDescription', { query: search })
							: t('panel.skill.emptyDescription')
					}
				/>
			) : (
				<div className="flex flex-col flex-1 min-h-0 overflow-y-auto scroll-fade gap-y-2">
					{filtered.map((skill) => {
						return (
							<Item key={skill.name} variant="outline" className="group/skill">
								<ItemMedia>
									<Avatar className="rounded-md">
										<AvatarFallback className="rounded-md">
											{skill.name.slice(0, 1).toUpperCase()}
										</AvatarFallback>
									</Avatar>
								</ItemMedia>
								<ItemContent>
									<ItemTitle>
										<button
											type="button"
											className="truncate font-medium hover:underline"
											onClick={() => void openDetail(skill)}
										>
											{skill.name}
										</button>
									</ItemTitle>
									<ItemDescription className="line-clamp-2">
										{skill.description}
									</ItemDescription>
								</ItemContent>
								<ItemActions>
									{/* Only on hover: deleting is rare, and a
									    button on every row competes with the
									    content for attention. */}
									<Button
										variant="secondary"
										size="icon-sm"
										className="opacity-0 transition-opacity group-hover/skill:opacity-100 focus-visible:opacity-100"
										onClick={() => {
											setDeleteTarget(skill.name);
											setDeleteOpen(true);
										}}
										title={t('common.delete')}
									>
										<Trash className="size-3" />
									</Button>
								</ItemActions>
							</Item>
						);
					})}
				</div>
			)}

			<AddSkillDialog onUpload={onUpload}>
				<Button variant="default">
					<PlusCircle />
					{t('panel.skill.add')}
				</Button>
			</AddSkillDialog>

			<DeleteDialog
				open={deleteOpen}
				onOpenChange={setDeleteOpen}
				title={t('common.deleteTitle', {
					entity: t('dialog-mcp-delete.skillEntity'),
					name: deleteTarget ?? '',
				})}
				description={t('dialog-mcp-delete.skillDescription')}
				onConfirm={async () => {
					if (deleteTarget) await onRemove(deleteTarget);
				}}
			/>

			<Dialog open={detail !== null} onOpenChange={(next) => !next && setDetail(null)}>
				<DialogContent className="sm:max-w-3xl">
					<DialogHeader>
						<DialogTitle>{detail?.name}</DialogTitle>
						<DialogDescription>{detail?.description}</DialogDescription>
					</DialogHeader>
					{detail?.markdown === null ? (
						<p className="text-sm text-muted-foreground">{t('panel.loading')}</p>
					) : (
						<pre
							data-testid="skill-markdown"
							className="max-h-[65vh] overflow-auto whitespace-pre-wrap rounded-md bg-muted p-3 font-mono text-xs"
						>
							{detail?.markdown}
						</pre>
					)}
				</DialogContent>
			</Dialog>
		</div>
	);
}
