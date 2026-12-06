import { ChevronDown, ChevronRight, Plus, Trash2 } from 'lucide-react';

import {
	DEFAULT_TOKEN_LIMITS,
	defaultLevels,
	levelDraft,
	modelDraft,
	type ModelDraft,
} from './modelCatalogDraft';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { useTranslation } from '@/i18n/useI18n';

export interface CatalogError {
	uid: number;
	field: string;
	message: string;
}

interface Props {
	rows: ModelDraft[];
	onChange: (rows: ModelDraft[]) => void;
	error?: CatalogError;
}

export function ModelCatalogEditor({ rows, onChange, error }: Props) {
	const { t } = useTranslation();
	return (
		<section className="grid gap-3" aria-labelledby="catalog-title">
			<div className="flex items-center justify-between">
				<h3 id="catalog-title" className="font-medium">
					{t('catalog.title')}
				</h3>
				<Button
					type="button"
					variant="outline"
					size="sm"
					onClick={() => onChange([...rows, modelDraft()])}
				>
					<Plus />
					{t('catalog.add')}
				</Button>
			</div>
			{rows.length === 0 && <p className="text-muted-foreground">{t('catalog.empty')}</p>}
			{rows.map((row, index) => (
				<ModelRow
					key={row.uid}
					row={row}
					rowLabel={t('catalog.row', { number: index + 1 })}
					error={error}
					patch={(changes) =>
						onChange(
							rows.map((item) =>
								item.uid === row.uid ? { ...item, ...changes } : item,
							),
						)
					}
					onRemove={() => onChange(rows.filter((item) => item.uid !== row.uid))}
				/>
			))}
		</section>
	);
}

interface RowProps {
	row: ModelDraft;
	rowLabel: string;
	error?: CatalogError;
	patch: (changes: Partial<ModelDraft>) => void;
	onRemove: () => void;
}

function ModelRow({ row, rowLabel, error, patch, onRemove }: RowProps) {
	const { t } = useTranslation();
	const field = (
		key: string,
		label: string,
		value: string,
		change: (s: string) => void,
		options: { placeholder?: string; readOnly?: boolean } = {},
	) => {
		const id = `model-${row.uid}-${key}`;
		const invalid = error?.uid === row.uid && error.field === key;
		return (
			<div className="grid min-w-0 content-start gap-1.5">
				<Label htmlFor={id}>{t('catalog.' + label)}</Label>
				<Input
					id={id}
					value={value}
					onChange={(e) => change(e.target.value)}
					{...options}
					aria-invalid={invalid}
					aria-describedby={invalid ? id + '-error' : undefined}
				/>
				{invalid && (
					<p id={id + '-error'} role="alert" className="text-xs text-destructive">
						{t('catalog.' + error.message)}
					</p>
				)}
			</div>
		);
	};
	return (
		<fieldset aria-label={rowLabel} className="min-w-0 rounded-lg border p-3 space-y-3">
			<div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto] sm:items-start">
				{field('id', 'id', row.id, (id) => patch({ id }))}
				{field('label', 'label', row.label, (label) => patch({ label }))}
				<div className="flex gap-1 sm:pt-5">
					<Button
						type="button"
						size="sm"
						variant="ghost"
						aria-label={t('catalog.advanced') + ' · ' + (row.id || rowLabel)}
						aria-expanded={row.expanded}
						onClick={() => patch({ expanded: !row.expanded })}
					>
						{row.expanded ? <ChevronDown /> : <ChevronRight />}
						{t('catalog.advanced')}
					</Button>
					<Button
						type="button"
						size="icon-sm"
						variant="ghost"
						aria-label={t('catalog.remove')}
						onClick={onRemove}
					>
						<Trash2 />
					</Button>
				</div>
			</div>
			{row.originalId && row.originalId !== row.id.trim() && (
				<p className="text-xs text-muted-foreground">{t('catalog.idChanged')}</p>
			)}
			{row.expanded && (
				<div className="grid gap-4 border-t pt-3">
					<div className="grid grid-cols-2 gap-2">
						{field(
							'context_size',
							'context',
							row.context_size,
							(context_size) => patch({ context_size }),
							{ placeholder: DEFAULT_TOKEN_LIMITS.context_size },
						)}
						{field(
							'output_size',
							'output',
							row.output_size,
							(output_size) => patch({ output_size }),
							{ placeholder: DEFAULT_TOKEN_LIMITS.output_size },
						)}
					</div>
					<div className="flex items-center gap-4">
						<span>{t('credential.table.accepts')}</span>
						<Label>
							<Checkbox checked disabled />
							{t('catalog.text')}
						</Label>
						<Label>
							<Checkbox
								checked={row.image_input}
								onCheckedChange={(v) => patch({ image_input: v === true })}
							/>
							{t('catalog.image')}
						</Label>
					</div>
					<Label>
						<Switch
							checked={row.reasoning}
							onCheckedChange={(reasoning) =>
								patch({
									reasoning,
									levels:
										reasoning && !row.levels.length
											? defaultLevels()
											: row.levels,
								})
							}
						/>
						{t('catalog.reasoning')}
					</Label>
					{row.reasoning && (
						<div className="grid gap-3">
							{row.levels.map((level) => {
								const updateLevel = (change: Partial<typeof level>) =>
									patch({
										levels: row.levels.map((l) =>
											l.uid === level.uid ? { ...l, ...change } : l,
										),
									});
								return (
									<div
										className="grid grid-cols-[1fr_1fr_auto] items-start gap-2"
										key={level.uid}
									>
										{field('key-' + level.uid, 'key', level.key, (key) =>
											updateLevel(
												key.trim() === 'off'
													? { key, api_value: 'none' }
													: { key },
											),
										)}
										{field(
											'api-' + level.uid,
											'apiValue',
											level.api_value,
											(api_value) => updateLevel({ api_value }),
											{ readOnly: level.key.trim() === 'off' },
										)}
										<Button
											className="mt-5"
											type="button"
											size="icon-sm"
											variant="ghost"
											disabled={row.levels.length === 1}
											aria-label={t('catalog.removeLevel')}
											onClick={() =>
												patch({
													levels: row.levels.filter(
														(l) => l.uid !== level.uid,
													),
												})
											}
										>
											<Trash2 />
										</Button>
									</div>
								);
							})}
							<Button
								type="button"
								size="sm"
								variant="outline"
								className="justify-self-start"
								onClick={() => patch({ levels: [...row.levels, levelDraft()] })}
							>
								<Plus />
								{t('catalog.addLevel')}
							</Button>
						</div>
					)}
				</div>
			)}
		</fieldset>
	);
}
