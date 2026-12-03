import type { TaskContext } from '@agentscope-ai/agentscope/state';
import {
	Activity,
	BookText,
	ChevronDown,
	FolderOpen,
	ListTodo,
	PanelRight,
	RefreshCw,
	X,
} from 'lucide-react';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';

import type { ChatModelConfig, UpdateSessionRequest } from '@/api';
import { sessionApi } from '@/api';
import MCPSvg from '@/assets/images/mcp.svg?react';
import { ChatContent } from '@/components/chat/ChatContent.tsx';
import { CreateCredentialDialog } from '@/components/dialog/CreateCredentialDialog';
import { BackgroundTasksPanel } from '@/components/panel/BackgroundTasksPanel';
import { FilesPanel } from '@/components/panel/FilesPanel';
import { McpPanel } from '@/components/panel/McpPanel';
import { PanelDock, type PanelDescriptor, type PanelKey } from '@/components/panel/PanelDock.tsx';
import { SkillPanel } from '@/components/panel/SkillPanel';
import { TaskPanel } from '@/components/panel/TaskPanel';
import { ModelParametersPopover } from '@/components/popover/ModelParametersPopover';
import { LlmSelect } from '@/components/select/LlmSelect';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
	DropdownMenu,
	DropdownMenuCheckboxItem,
	DropdownMenuContent,
	DropdownMenuItem,
	DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import {
	ResizableHandle,
	ResizablePanel,
	ResizablePanelGroup,
} from '@/components/ui/resizable.tsx';
import { Sheet, SheetClose, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { SidebarTrigger } from '@/components/ui/sidebar';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useAgentAssets } from '@/hooks/useAgentAssets';
import { useAvailableModels } from '@/hooks/useAvailableModels';
import { useBackgroundTasks } from '@/hooks/useBackgroundTasks';
import { useMessages } from '@/hooks/useMessages';
import { useSessions } from '@/hooks/useSessions';
import { useWorkspaceStatus } from '@/hooks/useWorkspaceStatus';
import { useTranslation } from '@/i18n/useI18n';

interface ChatViewportProps {
	/**
	 * The agent that owns the session being viewed. May be the
	 * user-facing leader agent or — when drilled into a team member
	 * via the URL's `:memberId` slot — a worker agent.
	 */
	agentId: string | null;
	/**
	 * The session whose messages, model config, permission mode, and
	 * workspace drive every control rendered here.
	 */
	sessionId: string | null;
	/**
	 * Optional hook invoked when a server-side change to this session
	 * or its team arrives on the SSE stream. The outer page owns the
	 * session list that backs the sidebar, so it must be told to
	 * refetch too; passing this callback wires that signal up.
	 */
	onSessionsChanged?: () => void;
}

/** Maximum number of panels stacked in a single dock column. */
const MAX_PANELS_PER_COLUMN = 2;

/** localStorage key holding the dock layout across page navigations. */
const PANEL_LAYOUT_KEY = 'chat_panel_layout';

// Typed as a full Record so adding a PanelKey without listing it here
// is a compile error rather than a silently unrestorable panel.
const KNOWN_PANELS: Record<PanelKey, true> = {
	plan: true,
	mcp: true,
	skill: true,
	background: true,
	files: true,
};

/**
 * Restore the persisted dock layout, dropping anything that is no
 * longer a known panel (keys get renamed/removed across releases).
 *
 * @returns The stored layout, or an empty one when absent or corrupt.
 */
function loadPanelLayout(): PanelKey[][] {
	try {
		const parsed: unknown = JSON.parse(localStorage.getItem(PANEL_LAYOUT_KEY) ?? '[]');
		if (!Array.isArray(parsed)) return [];
		return parsed
			.map((column: unknown) =>
				Array.isArray(column)
					? column.filter((key): key is PanelKey => key in KNOWN_PANELS)
					: [],
			)
			.filter((column) => column.length > 0);
	} catch {
		return [];
	}
}

/**
 * Insert a panel into the dock layout. Scans columns left to right and
 * appends to the first one with spare room; if every column is full a
 * new rightmost column is created. No-op when the panel is already
 * open.
 *
 * @param layout - The current column/panel arrangement.
 * @param key - The panel to open.
 * @returns A new layout array (the input is never mutated).
 */
function openPanelInLayout(layout: PanelKey[][], key: PanelKey): PanelKey[][] {
	if (layout.some((column) => column.includes(key))) return layout;
	const targetIndex = layout.findIndex((column) => column.length < MAX_PANELS_PER_COLUMN);
	if (targetIndex === -1) return [...layout, [key]];
	return layout.map((column, index) => (index === targetIndex ? [...column, key] : column));
}

/**
 * Remove a panel from the dock layout, dropping its column entirely if
 * it becomes empty.
 *
 * @param layout - The current column/panel arrangement.
 * @param key - The panel to close.
 * @returns A new layout array (the input is never mutated).
 */
function closePanelInLayout(layout: PanelKey[][], key: PanelKey): PanelKey[][] {
	return layout
		.map((column) => column.filter((panelKey) => panelKey !== key))
		.filter((column) => column.length > 0);
}

/**
 * The right-hand main panel of the chat page — every UI element that
 * operates on a single `(agentId, sessionId)` pair lives here:
 * model selector, message stream, and the skill / MCP / files panels
 * of the agent.
 *
 * Self-contained by design. The outer page passes in the
 * `(agentId, sessionId)` it wants displayed (which may be the leader
 * session or a focused team member's session) and this component
 * does the rest — fetching the session view, syncing local UI state
 * with it, and writing changes back to the same session. Switching
 * between leader and member is just a prop change; no internal
 * branching is needed.
 *
 * @param agentId - The agent to operate on. `null` while no agent is
 *   selected yet (renders an empty / disabled state).
 * @param sessionId - The session to operate on. `null` while no
 *   session is selected yet.
 * @returns The right-side main JSX of the chat page.
 */
export function ChatViewport({ agentId, sessionId, onSessionsChanged }: ChatViewportProps) {
	const { t } = useTranslation();
	const { sessions, refetch: refetchSessions, update: updateSession } = useSessions(agentId);
	const view = sessions.find((v) => v.session.id === sessionId) ?? null;
	const { groups } = useAvailableModels();

	const [selectedModel, setSelectedModel] = useState<ChatModelConfig | null>(null);
	const [credentialOpen, setCredentialOpen] = useState(false);
	const [tasksContext, setTasksContext] = useState<TaskContext | null>(null);
	const [configPending, setConfigPending] = useState(false);
	const configWrite = useRef<symbol | null>(null);
	useLayoutEffect(() => {
		setConfigPending(false);
		return () => {
			configWrite.current = null;
		};
	}, [agentId, sessionId]);
	// Dock layout: columns laid out left→right, each holding up to 2
	// panels stacked top→bottom. Open order determines placement.
	// Persisted so leaving and returning to /chat keeps the same panels.
	const [panelLayout, setPanelLayout] = useState<PanelKey[][]>(loadPanelLayout);
	const viewportRef = useRef<HTMLElement>(null);
	const [panelsInSheet, setPanelsInSheet] = useState(false);
	// Dismissing the narrow-screen overlay must preserve the desktop layout.
	const [sheetOpen, setSheetOpen] = useState(true);
	const [selectedSheetPanel, setSelectedSheetPanel] = useState<PanelKey | null>(null);

	useEffect(() => {
		const viewport = viewportRef.current;
		if (!viewport) return;
		let frame = 0;
		// Measure available chat space, including changes to the app sidebars.
		const observer = new ResizeObserver(([entry]) => {
			// Change layout in the next frame, outside the observer's delivery loop.
			window.cancelAnimationFrame(frame);
			frame = window.requestAnimationFrame(() => {
				setPanelsInSheet(entry.contentRect.width < 768);
			});
		});
		observer.observe(viewport);
		return () => {
			observer.disconnect();
			window.cancelAnimationFrame(frame);
		};
	}, []);

	const dockLayout = panelsInSheet ? [] : panelLayout;
	const sheetPanelKeys = panelLayout.flat();
	const activeSheetPanel =
		selectedSheetPanel && sheetPanelKeys.includes(selectedSheetPanel)
			? selectedSheetPanel
			: sheetPanelKeys[0];

	useEffect(() => {
		localStorage.setItem(PANEL_LAYOUT_KEY, JSON.stringify(panelLayout));
	}, [panelLayout]);

	// Auto-naming replaced the session's placeholder name. The outer
	// page shares this cached list whenever both are looking at the same
	// agent; when they are not — drilled into a team member — it needs
	// its own nudge.
	const handleSessionUpdated = useCallback(async () => {
		await refetchSessions();
		onSessionsChanged?.();
	}, [refetchSessions, onSessionsChanged]);

	// Surface the plan panel the first time a session's tasks arrive over
	// the stream, and only then — reopening it on every update would undo
	// the user closing it. `state_updated` always carries `tasks_context`,
	// hence gating on a non-empty task list rather than the field being
	// present.
	const taskPanelOpenedForRef = useRef<string | null>(null);
	const handleStateUpdated = useCallback(
		(value: Record<string, unknown>) => {
			if (value.tasks_context) {
				const incoming = value.tasks_context as TaskContext;
				setTasksContext(incoming);
				if (incoming.tasks.length > 0 && taskPanelOpenedForRef.current !== sessionId) {
					taskPanelOpenedForRef.current = sessionId;
					setPanelLayout((layout) => openPanelInLayout(layout, 'plan'));
				}
			}
		},
		[sessionId],
	);

	const {
		msgs,
		loading: messagesLoading,
		phase,
		activeReplyId,
		queuedCount,
		queuedItems,
		queueReorderDisabled,
		send,
		updateQueued,
		deleteQueued,
		steerQueued,
		moveQueued,
		reorderQueued,
		onUserConfirm,
		onClientExternalToolResult,
		onExternalExecutionResult,
		interrupt,
	} = useMessages(agentId, sessionId, {
		sessionName: view?.session.config.name,
		onStateUpdated: handleStateUpdated,
		onSessionUpdated: handleSessionUpdated,
	});
	const {
		mcps,
		loading: mcpsLoading,
		addMcps,
		updateMcp,
		removeMcp,
		loadMcpSecrets,
		skills,
		skillsLoading,
		uploadSkill,
		removeSkill,
		loadSkillMarkdown,
	} = useAgentAssets(agentId);

	// Toggle a panel open/closed from the top-bar buttons.
	const togglePanel = useCallback((key: PanelKey) => {
		setPanelLayout((layout) =>
			layout.some((column) => column.includes(key))
				? closePanelInLayout(layout, key)
				: openPanelInLayout(layout, key),
		);
	}, []);

	// Close a panel (driven by the panel's own close button).
	const closePanel = useCallback((key: PanelKey) => {
		setPanelLayout((layout) => closePanelInLayout(layout, key));
	}, []);

	const isPanelOpen = useCallback(
		(key: PanelKey) => panelLayout.some((column) => column.includes(key)),
		[panelLayout],
	);
	const backgroundOpen = isPanelOpen('background');
	const {
		data: backgroundData,
		isPending: backgroundLoading,
		error: backgroundError,
		isPaused: backgroundPaused,
		isFetching: backgroundRefreshing,
		dataUpdatedAt: backgroundUpdatedAt,
		refetch: refetchBackground,
		visible: backgroundVisible,
	} = useBackgroundTasks(
		sessionId,
		panelsInSheet ? sheetOpen && activeSheetPanel === 'background' : backgroundOpen,
	);
	const backgroundUnavailable = !!backgroundError || backgroundPaused;

	/**
	 * Persist a session config change, applying it locally only once
	 * the server accepts it.
	 *
	 * The backend rejects config writes with 409 while a chat run holds
	 * the session, so an optimistic update would leave the control
	 * showing a value the session does not have. Waiting for the
	 * response keeps the control on its previous value with no rollback
	 * bookkeeping; `client.ts` has already surfaced the error toast by
	 * the time we land in `catch`.
	 *
	 * Declared above `panels`, which is built inside `useMemo` and so
	 * must not reference a `const` declared after it.
	 *
	 * @param body - The PATCH body.
	 * @param apply - Mirrors the change into local state on success.
	 */
	const patchConfig = useCallback(
		async (body: UpdateSessionRequest, apply?: () => void) => {
			if (!sessionId || !agentId) return;
			const write = Symbol();
			configWrite.current = write;
			setConfigPending(true);
			try {
				await updateSession(sessionId, body);
				if (configWrite.current === write) apply?.();
			} catch {
				// Toast already shown; local state deliberately untouched.
			} finally {
				if (configWrite.current === write) setConfigPending(false);
			}
		},
		[sessionId, agentId, updateSession],
	);

	const { status: workspaceStatus, refetch: refetchWorkspaceStatus } = useWorkspaceStatus(
		agentId,
		sessionId,
		view?.session.config.cwd ?? null,
	);

	// A finished reply is the one moment the agent may have changed the
	// working tree, and it is why nothing polls for git status. Watching
	// `phase` rather than the REPLY_END event also covers the interrupt
	// timeout, which reaches idle without one.
	const prevPhaseRef = useRef(phase);
	useEffect(() => {
		const wasRunning = prevPhaseRef.current !== 'idle';
		prevPhaseRef.current = phase;
		if (wasRunning && phase === 'idle') void refetchWorkspaceStatus();
		// The session list shows each session's running / idle status,
		// which changes exactly when this session starts or stops a run.
		if (wasRunning !== (phase !== 'idle')) void refetchSessions();
	}, [phase, refetchWorkspaceStatus, refetchSessions]);

	// Build the panel descriptors with live data. Rebuilt on every
	// data change so the dock always renders the latest state — the
	// dock itself stays free of any data dependency.
	const panels = useMemo<Record<PanelKey, PanelDescriptor>>(
		() => ({
			background: {
				title: (
					<span className="flex items-center gap-2">
						{t('panel.background.title')}
						{backgroundData && !backgroundUnavailable && (
							<Badge variant="outline" className="tabular-nums">
								{t('panel.background.runningCount', {
									count: backgroundData.tasks.filter(
										(task) => task.status === 'running',
									).length,
								})}
							</Badge>
						)}
					</span>
				),
				icon: <Activity className="size-4" />,
				actions: (
					<Button
						variant="ghost"
						size="icon-sm"
						aria-label={t('panel.background.refresh')}
						tooltip={t('panel.background.refresh')}
						disabled={!sessionId || backgroundRefreshing}
						onClick={() => void refetchBackground()}
					>
						<RefreshCw
							className={
								backgroundRefreshing ? 'motion-safe:animate-spin' : undefined
							}
						/>
					</Button>
				),
				content: (
					<BackgroundTasksPanel
						key={sessionId}
						sessionId={sessionId}
						tasks={backgroundData?.tasks}
						loading={backgroundLoading && !backgroundUnavailable}
						error={backgroundUnavailable}
						refreshing={backgroundRefreshing}
						visible={backgroundVisible}
						updatedAt={backgroundUpdatedAt}
						onRefresh={() => void refetchBackground()}
					/>
				),
			},
			plan: {
				title: t('panel.plan.title'),
				icon: <ListTodo className="size-4" />,
				content: <TaskPanel tasksContext={tasksContext} />,
			},
			mcp: {
				title: 'MCP',
				icon: <MCPSvg className="size-4" />,
				content: (
					<McpPanel
						mcps={mcps}
						loading={mcpsLoading}
						onAdd={addMcps}
						onUpdate={updateMcp}
						onRemove={removeMcp}
						onLoadSecrets={loadMcpSecrets}
					/>
				),
			},
			skill: {
				title: t('panel.skill.title'),
				icon: <BookText className="size-4" />,
				content: (
					<SkillPanel
						skills={skills}
						loading={skillsLoading}
						onUpload={uploadSkill}
						onRemove={removeSkill}
						onLoadMarkdown={loadSkillMarkdown}
					/>
				),
			},
			files: {
				title: t('files.title'),
				icon: <FolderOpen className="size-4" />,
				content: <FilesPanel key={agentId} agentId={agentId} />,
			},
		}),
		[
			t,
			backgroundData,
			backgroundUnavailable,
			backgroundLoading,
			backgroundRefreshing,
			backgroundUpdatedAt,
			backgroundVisible,
			refetchBackground,
			tasksContext,
			mcps,
			mcpsLoading,
			addMcps,
			updateMcp,
			removeMcp,
			loadMcpSecrets,
			skills,
			skillsLoading,
			uploadSkill,
			removeSkill,
			loadSkillMarkdown,
			sessionId,
			agentId,
		],
	);

	// Safety net for a `view` that never arrives. A session created from
	// the outer page reaches this list on its own, since both mount the
	// same cached query — but not when the two are looking at different
	// agents (drilled into a team member), and not for a write that
	// happened outside either. Without a `view` every effect below
	// early-returns on `!view`, leaving the model select and friends
	// pinned to whatever the previously-viewed session had configured.
	useEffect(() => {
		if (!sessionId) return;
		if (view) return;
		refetchSessions();
	}, [sessionId, view, refetchSessions]);

	// Reset local UI state when the target session changes. Otherwise
	// the model select (and disabled-state guards on `send`) would
	// show the previous session's model during the in-flight window
	// before `view` repopulates — and an immediate send would post to
	// a session whose backend config doesn't actually have that model.
	useEffect(() => {
		setSelectedModel(null);
	}, [sessionId]);

	const selectedModelCard = useMemo(() => {
		if (!selectedModel) return null;
		const items = groups[selectedModel.type];
		if (!items) return null;
		for (const { models } of items) {
			const card = models.find(
				(m) =>
					m.name === selectedModel.model &&
					(!selectedModel.model_class || m.model_class === selectedModel.model_class),
			);
			if (card) return card;
		}
		return null;
	}, [groups, selectedModel]);

	/**
	 * Pick the first model the available-models endpoint surfaces, used
	 * as a sensible default when the current session has no model
	 * configured yet.
	 *
	 * @returns The first available `ChatModelConfig`, or `null` when
	 *   no credentials / models are configured.
	 */
	const getFirstAvailableModel = (): ChatModelConfig | null => {
		// Only the Responses implementation is supported in this release.
		for (const [type, items] of Object.entries(groups)) {
			for (const item of items) {
				const model = item.models.find((card) => card.model_class === 'openai_response');
				if (model) {
					return {
						type,
						credential_id: item.credential.id,
						model: model.name,
						model_class: model.model_class,
						parameters: {},
					};
				}
			}
		}
		return null;
	};

	// Seed tasks from the session snapshot ONCE per
	// session, then leave them to the CustomEvent(name="state_updated")
	// stream via `handleStateUpdated`.
	//
	// Seeding on every `view` change would be wrong: storage is only
	// written when a run ends, so mid-run the snapshot still holds the
	// run-start values. `view` gets a new identity on every
	// `refetchSessions()` — which `team_updated` triggers — and
	// re-seeding then would silently roll the panel back to where the
	// reply started. Clearing on `!view` still matters so switching
	// sessions cannot leak the previous session's tasks.
	const seededSessionRef = useRef<string | null>(null);
	useEffect(() => {
		if (!view) {
			seededSessionRef.current = null;
			setTasksContext(null);
			return;
		}
		if (seededSessionRef.current === view.session.id) return;
		seededSessionRef.current = view.session.id;
		const state = view.session.state as Record<string, unknown> | undefined;
		setTasksContext((state?.tasks_context as TaskContext) ?? null);
	}, [view]);

	// Sync selectedModel from the session record. If the session has no model configured yet, auto-pick
	// the first available one and persist it back so subsequent
	// reasoning has a model to call.
	//
	// Important: skip while `view` is still loading. Otherwise the
	// in-flight window between "agentId changed" and "useSessions
	// returned the new list" looks like "session has no model" and
	// we would racily auto-select + persist the first available
	// model, clobbering whatever the user had configured.
	useEffect(() => {
		if (!view) return;
		const sessionModel = view.session.config.chat_model_config;

		if (sessionModel) {
			setSelectedModel(sessionModel);
		} else {
			const firstModel = getFirstAvailableModel();
			if (firstModel) {
				setSelectedModel(firstModel);
				if (sessionId && agentId) {
					// `silent` because the user did not ask for this write —
					// surfacing a toast for a revoked credential or a network
					// blip they never triggered is pure noise.
					sessionApi
						.update(
							sessionId,
							agentId,
							{ chat_model_config: firstModel },
							{ silent: true },
						)
						.then(() => refetchSessions())
						.catch(() => {});
				}
			} else {
				setSelectedModel(null);
			}
		}
	}, [view, groups, sessionId, agentId]);

	/**
	 * Persist a model change to the session and refetch so the local
	 * view picks up the new value.
	 *
	 * @param config - New chat model config; `null` is ignored
	 *   because the primary selector does not allow clearing.
	 */
	const handleLlmChange = async (config: ChatModelConfig | null) => {
		if (!config) return;
		await patchConfig({ chat_model_config: config }, () => setSelectedModel(config));
	};

	/**
	 * Persist a parameter change on the currently selected model.
	 *
	 * @param parameters - New parameter map (model-provider specific).
	 */
	const handleParametersChange = async (parameters: Record<string, unknown>) => {
		if (!selectedModel) return;
		const updated = { ...selectedModel, parameters };
		await patchConfig({ chat_model_config: updated }, () => setSelectedModel(updated));
	};

	return (
		<>
			<main ref={viewportRef} className="flex size-full min-w-0">
				<ResizablePanelGroup orientation="horizontal">
					<ResizablePanel
						className="flex flex-1 rounded-[22px] bg-card shadow-panel"
						minSize={panelsInSheet ? '100%' : '24rem'}
					>
						<div className="flex flex-col flex-1 min-h-0 min-w-0 overflow-x-hidden p-2">
							<div className="flex flex-row gap-x-2 justify-between">
								<div
									className={
										panelsInSheet
											? 'flex min-w-0 max-w-24 self-start items-center gap-x-1'
											: 'flex min-w-0 flex-row items-center gap-x-1'
									}
								>
									<SidebarTrigger className="md:hidden" />
									{/* The open session, named opposite its own
									    settings. The sidebar is the only other
									    place the name appears, and it collapses
									    on mobile — so on a narrow screen this is
									    the only thing saying which conversation
									    is on screen.

									    Withheld until the session has something
									    in it: an untouched one is still named
									    after the timestamp it was created at,
									    and a date is worse than no title at all.
									    The first reply replaces that with a real
									    one. */}
									{msgs.length > 0 && (
										<span
											className="truncate px-2 text-sm text-muted-foreground"
											title={view?.session.config.name}
										>
											{view?.session.config.name}
										</span>
									)}
								</div>
								{/* Keep the panel menu reachable when chat space is narrow. */}
								<div
									className={
										panelsInSheet
											? 'flex min-w-0 flex-1 flex-wrap justify-end gap-1'
											: 'flex shrink-0 flex-row gap-x-1'
									}
								>
									<LlmSelect
										id="tour-llm-select"
										variant="ghost"
										className="max-w-full font-mono text-muted-foreground hover:text-foreground"
										value={selectedModel}
										onChange={handleLlmChange}
										onAddCredential={() => setCredentialOpen(true)}
										disabled={configPending}
									/>
									<ModelParametersPopover
										selectedModel={selectedModel}
										modelCard={selectedModelCard}
										onChange={handleParametersChange}
										disabled={configPending}
									/>
									<DropdownMenu>
										<DropdownMenuTrigger asChild>
											<Button
												variant="ghost"
												size="sm"
												className="gap-1 px-2"
												aria-label={t('panel.menu')}
											>
												<PanelRight />
												<ChevronDown className="size-3 text-muted-foreground" />
											</Button>
										</DropdownMenuTrigger>
										<DropdownMenuContent align="end" className="w-auto">
											{(
												[
													['background', t('panel.background.title')],
													['plan', t('panel.plan.title')],
													['mcp', 'MCP'],
													['skill', t('panel.skill.title')],
													['files', t('files.title')],
												] satisfies [PanelKey, string][]
											).map(([key, title]) =>
												panelsInSheet ? (
													<DropdownMenuItem
														key={key}
														onSelect={() => {
															setPanelLayout((layout) =>
																openPanelInLayout(layout, key),
															);
															setSelectedSheetPanel(key);
															setSheetOpen(true);
														}}
													>
														{panels[key].icon}
														{title}
													</DropdownMenuItem>
												) : (
													<DropdownMenuCheckboxItem
														key={key}
														checked={isPanelOpen(key)}
														onCheckedChange={() => togglePanel(key)}
														onSelect={(e) => e.preventDefault()}
													>
														{panels[key].icon}
														{title}
													</DropdownMenuCheckboxItem>
												),
											)}
										</DropdownMenuContent>
									</DropdownMenu>
								</div>
							</div>
							<div className="flex flex-1 justify-center min-h-0 overflow-hidden relative [--chat-content-w:48rem]">
								<ChatContent
									className={'max-w-[var(--chat-content-w)] w-full'}
									msgs={msgs}
									loading={messagesLoading}
									agentId={agentId}
									sessionId={sessionId}
									git={workspaceStatus?.git ?? null}
									onRefreshGit={refetchWorkspaceStatus}
									phase={phase}
									activeReplyId={activeReplyId}
									queuedCount={queuedCount}
									queuedItems={queuedItems}
									queueReorderDisabled={queueReorderDisabled}
									disabled={selectedModel === null}
									onSend={send}
									onUserConfirm={onUserConfirm}
									onClientExternalToolResult={onClientExternalToolResult}
									onExternalExecutionResult={onExternalExecutionResult}
									onInterrupt={interrupt}
									onUpdateQueued={updateQueued}
									onDeleteQueued={deleteQueued}
									onSteerQueued={steerQueued}
									onMoveQueued={moveQueued}
									onReorderQueued={reorderQueued}
									allowedInputTypes={(
										selectedModelCard?.input_types ?? []
									).filter(
										(t) =>
											/^(image|video|audio|text)\/.+/.test(t) ||
											t === 'application/pdf' ||
											t.startsWith('application/vnd.') ||
											t.startsWith('application/msword') ||
											t.startsWith('application/vnd.openxmlformats'),
									)}
									fileProcessor={async (file) => {
										const filePath = (file as File & { path?: string }).path;
										if (filePath) {
											return {
												id: crypto.randomUUID(),
												type: 'data' as const,
												source: {
													type: 'url' as const,
													url: `file://${filePath}`,
													media_type:
														file.type || 'application/octet-stream',
												},
												name: file.name,
												created_at: new Date().toISOString(),
											};
										}
										if (file.type === 'text/plain') {
											const text = await file.text();
											return {
												id: crypto.randomUUID(),
												type: 'text' as const,
												text: `[File: ${file.name}]\n${text}`,
												created_at: new Date().toISOString(),
											};
										}
										const buffer = await file.arrayBuffer();
										const bytes = new Uint8Array(buffer);
										let binary = '';
										for (let i = 0; i < bytes.byteLength; i++) {
											binary += String.fromCharCode(bytes[i]);
										}
										const base64 = btoa(binary);
										return {
											id: crypto.randomUUID(),
											type: 'data' as const,
											source: {
												type: 'base64' as const,
												media_type: file.type || 'application/octet-stream',
												data: base64,
											},
											name: file.name,
											created_at: new Date().toISOString(),
										};
									}}
								/>
							</div>
						</div>
					</ResizablePanel>
					{dockLayout.length > 0 && (
						<ResizableHandle withHandle className="bg-transparent w-1.5" />
					)}
					<PanelDock layout={dockLayout} panels={panels} onClosePanel={closePanel} />
				</ResizablePanelGroup>
			</main>
			{panelsInSheet && activeSheetPanel && (
				<Sheet open={sheetOpen} onOpenChange={setSheetOpen}>
					<SheetContent
						className="gap-0 data-[side=right]:w-full sm:max-w-md"
						aria-describedby={undefined}
						showCloseButton={false}
					>
						<SheetHeader className="flex-row items-center justify-between gap-2">
							<SheetTitle className="min-w-0 text-sm">
								{panels[activeSheetPanel].title}
							</SheetTitle>
							<div className="flex shrink-0 items-center gap-1">
								{panels[activeSheetPanel].actions}
								<SheetClose asChild>
									<Button
										variant="ghost"
										size="icon-sm"
										aria-label={t('common.close')}
									>
										<X />
									</Button>
								</SheetClose>
							</div>
						</SheetHeader>
						<Tabs
							value={activeSheetPanel}
							onValueChange={(key) => setSelectedSheetPanel(key as PanelKey)}
							className="min-h-0 flex-1 gap-3 px-4 pb-4"
						>
							<div className="shrink-0 overflow-x-auto">
								<TabsList>
									{sheetPanelKeys.map((key) => (
										<TabsTrigger key={key} value={key}>
											{panels[key].icon}
											{panels[key].title}
										</TabsTrigger>
									))}
								</TabsList>
							</div>
							{sheetPanelKeys.map((key) => (
								<TabsContent
									key={key}
									value={key}
									className="min-h-0 overflow-y-auto"
								>
									{panels[key].content}
								</TabsContent>
							))}
						</Tabs>
					</SheetContent>
				</Sheet>
			)}
			<CreateCredentialDialog open={credentialOpen} onOpenChange={setCredentialOpen} />
		</>
	);
}
