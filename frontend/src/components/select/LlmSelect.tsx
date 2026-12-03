import { ChevronDown, PlusCircle, Ban } from 'lucide-react';
import { useState } from 'react';

import type { ChatModelConfig } from '@/api';
import { Button } from '@/components/ui/button';
import {
	DropdownMenu,
	DropdownMenuContent,
	DropdownMenuGroup,
	DropdownMenuItem,
	DropdownMenuLabel,
	DropdownMenuPortal,
	DropdownMenuSeparator,
	DropdownMenuSub,
	DropdownMenuSubContent,
	DropdownMenuSubTrigger,
	DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Input } from '@/components/ui/input';
import { useAvailableModels } from '@/hooks/useAvailableModels';
import { useTranslation } from '@/i18n/useI18n.ts';
import { cn } from '@/lib/utils';
import { credentialLabel } from '@/utils/common';

interface Props extends Omit<React.ComponentPropsWithoutRef<typeof Button>, 'onChange' | 'value'> {
	value?: ChatModelConfig | null;
	/**
	 * Called when the user selects a model, or — when `allowClear` is true —
	 * clears the selection (in which case `null` is emitted).
	 */
	onChange?: (value: ChatModelConfig | null) => void;
	onAddCredential?: () => void;
	/** Override the trigger label shown when no model is selected. */
	placeholder?: string;
	/**
	 * When true, append a "clear selection" item to the dropdown that emits
	 * `null` via `onChange`. Used by the fallback selector.
	 */
	allowClear?: boolean;
	/** Override the label of the "clear selection" item. */
	clearLabel?: string;
}

export function LlmSelect({
	value,
	onChange,
	onAddCredential,
	placeholder,
	allowClear = false,
	clearLabel,
	className,
	...props
}: Props) {
	const { groups, loading } = useAvailableModels();
	const { t } = useTranslation();
	const [customModel, setCustomModel] = useState('');
	const [open, setOpen] = useState(false);
	// Credentials whose model list failed to load come back with an empty
	// `models` array; drop them so they don't render empty submenus
	const groupEntries = Object.entries(groups)
		.map(([type, items]) => [type, items.filter((i) => i.models.length > 0)] as const)
		.filter(([, usable]) => usable.length > 0);
	const hasOptions = groupEntries.length > 0;

	// A hand-typed model name goes to the credential of the current
	// selection, or the first usable one when nothing is selected yet.
	const applyCustomModel = () => {
		const model = customModel.trim();
		if (!model) return;
		const candidates = groupEntries.flatMap(([type, items]) =>
			items.map((item) => ({ type, credentialId: item.credential.id })),
		);
		const target =
			candidates.find((item) => item.credentialId === value?.credential_id) ?? candidates[0];
		if (!target) return;
		onChange?.({
			type: target.type,
			credential_id: target.credentialId,
			model,
			model_class: 'openai_response',
			parameters: {},
		});
		setCustomModel('');
		setOpen(false);
	};

	const handleSelect = (
		type: string,
		credentialId: string,
		model: string,
		modelClass: string,
	) => {
		onChange?.({
			type,
			credential_id: credentialId,
			model,
			model_class: modelClass,
			parameters: {},
		});
	};

	const displayLabel = (() => {
		if (!value?.model) {
			return loading ? t('llm-select.loading') : (placeholder ?? t('llm-select.placeholder'));
		}
		const items = groups[value.type];
		if (items) {
			for (const { models } of items) {
				const card = models.find(
					(m) =>
						m.name === value.model &&
						(!value.model_class || m.model_class === value.model_class),
				);
				if (card) return card.label;
			}
		}
		return value.model;
	})();

	return (
		<DropdownMenu open={open} onOpenChange={setOpen}>
			<DropdownMenuTrigger asChild>
				<Button
					variant="outline"
					size="sm"
					className={cn('justify-between gap-1 font-normal', className)}
					{...props}
				>
					<span className="truncate">{displayLabel}</span>
					<ChevronDown className="size-3.5 text-muted-foreground" />
				</Button>
			</DropdownMenuTrigger>
			<DropdownMenuContent align="start" className="min-w-48 max-h-72 overflow-y-auto">
				{!loading && !hasOptions ? (
					<div className="px-2 py-3 text-center text-sm text-muted-foreground">
						<p className="font-medium">{t('llm-select.empty.title')}</p>
						<p className="text-xs mt-1">{t('llm-select.empty.description')}</p>
					</div>
				) : (
					groupEntries.map(([type, usable], idx) => {
						const isSingle = usable.length === 1;
						return (
							<DropdownMenuGroup key={type}>
								{idx > 0 && <DropdownMenuSeparator />}
								<DropdownMenuLabel>
									{type.replace(/_credential$/, '')}
								</DropdownMenuLabel>
								{isSingle
									? usable[0].models
											.filter((m) => m.model_class === 'openai_response')
											.map((m) => (
												<DropdownMenuItem
													key={`${m.model_class}:${m.name}`}
													onSelect={() =>
														handleSelect(
															type,
															usable[0].credential.id,
															m.name,
															m.model_class,
														)
													}
												>
													{m.label}
												</DropdownMenuItem>
											))
									: usable.map(({ credential, models }) => (
											<DropdownMenuSub key={credential.id}>
												<DropdownMenuSubTrigger>
													{credentialLabel(credential)}
												</DropdownMenuSubTrigger>
												<DropdownMenuPortal>
													<DropdownMenuSubContent className="max-h-60 overflow-y-auto">
														{models
															.filter(
																(m) =>
																	m.model_class ===
																	'openai_response',
															)
															.map((m) => (
																<DropdownMenuItem
																	key={`${m.model_class}:${m.name}`}
																	onSelect={() =>
																		handleSelect(
																			type,
																			credential.id,
																			m.name,
																			m.model_class,
																		)
																	}
																>
																	{m.label}
																</DropdownMenuItem>
															))}
													</DropdownMenuSubContent>
												</DropdownMenuPortal>
											</DropdownMenuSub>
										))}
							</DropdownMenuGroup>
						);
					})
				)}

				{hasOptions && (
					// Keystrokes must not reach the menu's type-ahead.
					<form
						className="flex items-center gap-x-1 px-2 py-2"
						onKeyDown={(e) => e.stopPropagation()}
						onSubmit={(e) => {
							e.preventDefault();
							applyCustomModel();
						}}
					>
						<Input
							value={customModel}
							aria-label={t('llm-select.customModel')}
							placeholder={t('llm-select.customModel')}
							onChange={(e) => setCustomModel(e.target.value)}
						/>
						<Button type="submit" size="sm" disabled={!customModel.trim()}>
							{t('llm-select.useCustomModel')}
						</Button>
					</form>
				)}
				<DropdownMenuSeparator />
				{allowClear && (
					<DropdownMenuItem onSelect={() => onChange?.(null)} disabled={!value}>
						<Ban className="size-4" />
						<span>{clearLabel ?? t('llm-select.clear')}</span>
					</DropdownMenuItem>
				)}
				<DropdownMenuItem onSelect={onAddCredential}>
					<PlusCircle className="size-4" />
					<span>{t('llm-select.addCredential')}</span>
				</DropdownMenuItem>
			</DropdownMenuContent>
		</DropdownMenu>
	);
}
