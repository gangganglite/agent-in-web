import { BotMessageSquare, KeyRound, Languages, LogOut } from 'lucide-react';
import { useNavigate, useLocation } from 'react-router-dom';

import { projectClient } from '@/api/client';
import AgentScope from '@/assets/images/agentscope_mono.svg?react';
import {
	Sidebar,
	SidebarContent,
	SidebarFooter,
	SidebarGroup,
	SidebarGroupContent,
	SidebarHeader,
	SidebarMenu,
	SidebarMenuButton,
	SidebarMenuItem,
} from '@/components/ui/sidebar';
import i18n from '@/i18n';
import { useTranslation } from '@/i18n/useI18n';

export function AppSidebar() {
	const navigate = useNavigate();
	const location = useLocation();
	const { t } = useTranslation();

	const handleToggleLanguage = () => {
		const next = i18n.language.startsWith('zh') ? 'en' : 'zh';
		void i18n.changeLanguage(next);
	};

	const logout = async () => {
		await projectClient.post('/auth/logout', undefined, undefined, { silent: true });
		window.dispatchEvent(new CustomEvent('aiw-unauthorized'));
	};

	return (
		<Sidebar
			collapsible="none"
			className="w-[calc(var(--sidebar-width-icon)+1px)]! bg-transparent"
		>
			<SidebarHeader>
				<div className="mt-2 flex size-8 items-center justify-center rounded-full bg-primary">
					<AgentScope className="size-5 items-center justify-center rounded-lg text-primary-foreground" />
				</div>
			</SidebarHeader>
			<SidebarContent>
				<SidebarGroup>
					<SidebarGroupContent>
						<SidebarMenu>
							<SidebarMenuItem>
								<SidebarMenuButton
									tooltip={{ children: t('common.chat'), hidden: false }}
									aria-label={t('common.chat')}
									isActive={
										location.pathname === '/chat' ||
										location.pathname.startsWith('/chat/')
									}
									onClick={() => navigate('/chat')}
									className="justify-center"
								>
									<BotMessageSquare />
								</SidebarMenuButton>
							</SidebarMenuItem>
							<SidebarMenuItem>
								<SidebarMenuButton
									tooltip={{ children: t('common.credential'), hidden: false }}
									aria-label={t('common.credential')}
									isActive={location.pathname === '/credential'}
									onClick={() => navigate('/credential')}
									className="justify-center"
								>
									<KeyRound />
								</SidebarMenuButton>
							</SidebarMenuItem>
						</SidebarMenu>
					</SidebarGroupContent>
				</SidebarGroup>
			</SidebarContent>
			<SidebarFooter>
				<SidebarMenu>
					<SidebarMenuItem>
						<SidebarMenuButton
							tooltip={{
								children: i18n.language.startsWith('zh')
									? t('common.switchToEn')
									: t('common.switchToZh'),
								hidden: false,
							}}
							aria-label={
								i18n.language.startsWith('zh')
									? t('common.switchToEn')
									: t('common.switchToZh')
							}
							onClick={handleToggleLanguage}
							className="justify-center"
						>
							<Languages />
						</SidebarMenuButton>
					</SidebarMenuItem>
					<SidebarMenuItem>
						<SidebarMenuButton
							tooltip={{ children: t('common.logout'), hidden: false }}
							aria-label={t('common.logout')}
							onClick={() => void logout()}
							className="justify-center"
						>
							<LogOut />
						</SidebarMenuButton>
					</SidebarMenuItem>
				</SidebarMenu>
			</SidebarFooter>
		</Sidebar>
	);
}
