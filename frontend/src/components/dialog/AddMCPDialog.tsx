import { PlusCircle } from 'lucide-react';
import { useState } from 'react';
import type { ReactNode } from 'react';

import type { MCPClient } from '@/api';
import { MCPConfigForm } from '@/components/dialog/MCPConfigForm.tsx';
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
import { Spinner } from '@/components/ui/spinner.tsx';
import { useTranslation } from '@/i18n/useI18n';

/** Ties the footer's submit button to the form in the body. */
const CONFIG_FORM_ID = 'add-mcp-config-form';

interface Props {
	children: ReactNode;
	onAdd: (mcps: MCPClient[]) => Promise<void>;
}

/**
 * Adds MCPs to an agent by pasting a configuration.
 *
 * The body is a fixed height and the footer sits outside it, matching
 * the other add dialogs.
 */
export function AddMCPDialog({ children, onAdd }: Props) {
	const { t } = useTranslation();
	const [open, setOpen] = useState(false);
	const [busy, setBusy] = useState(false);

	const close = () => setOpen(false);

	return (
		<Dialog open={open} onOpenChange={(next) => (next ? setOpen(true) : close())}>
			<DialogTrigger asChild>{children}</DialogTrigger>
			<DialogContent className="sm:max-w-2xl">
				<DialogHeader>
					<DialogTitle>{t('panel.mcp.add')}</DialogTitle>
					<DialogDescription>{t('panel.mcp.addDescription')}</DialogDescription>
				</DialogHeader>

				<div className="h-80 overflow-y-auto scroll-fade">
					<MCPConfigForm
						formId={CONFIG_FORM_ID}
						onAdd={onAdd}
						onDone={close}
						onBusyChange={setBusy}
					/>
				</div>

				<DialogFooter>
					<Button variant="ghost" onClick={close}>
						{t('common.cancel')}
					</Button>
					<Button type="submit" form={CONFIG_FORM_ID} disabled={busy}>
						{busy ? <Spinner /> : <PlusCircle />}
						{t('common.add')}
					</Button>
				</DialogFooter>
			</DialogContent>
		</Dialog>
	);
}
