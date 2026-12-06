import { ChevronDown, PlusCircle, Ban } from 'lucide-react';

import type { ChatModelConfig } from '@/api';
import { Button } from '@/components/ui/button';
import {
	DropdownMenu,
	DropdownMenuContent,
	DropdownMenuGroup,
	DropdownMenuItem,
	DropdownMenuLabel,
	DropdownMenuSeparator,
	DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { modelConfig, lookupModel, useAvailableModels } from '@/hooks/useAvailableModels';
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
	const { credentials, loading, error, refetch } = useAvailableModels();
	const { t } = useTranslation();
	const card = lookupModel(credentials, value);
	const displayLabel =
		card?.label ||
		value?.model ||
		(loading ? t('llm-select.loading') : (placeholder ?? t('llm-select.placeholder')));
	const groups = credentials.filter((c) => c.data.models.length);
	return (
		<DropdownMenu>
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
				{error ? (
					<DropdownMenuItem onSelect={() => void refetch()}>
						{t('catalog.reloadFailed')} {t('catalog.reload')}
					</DropdownMenuItem>
				) : loading ? (
					<DropdownMenuLabel>{t('llm-select.loading')}</DropdownMenuLabel>
				) : groups.length === 0 ? (
					<DropdownMenuLabel>{t('catalog.emptyChat')}</DropdownMenuLabel>
				) : (
					groups.map((credential) => (
						<DropdownMenuGroup key={credential.id}>
							<DropdownMenuLabel>{credentialLabel(credential)}</DropdownMenuLabel>
							{credential.data.models.map((model) => (
								<DropdownMenuItem
									key={model.id}
									onSelect={() => onChange?.(modelConfig(credential, model))}
								>
									{model.label || model.id}
								</DropdownMenuItem>
							))}
						</DropdownMenuGroup>
					))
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
