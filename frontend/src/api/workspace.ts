import { client } from './client';
import type { WorkspaceStatus } from './types';

/**
 * Workspace API — only the read-only status probe is used: skills, MCPs
 * and files are managed per agent through `agentAssetsApi`.
 */
export const workspaceApi = {
	/**
	 * Where the session is pointed, plus the git state of that place.
	 *
	 * `silent` because this is fetched on the UI's own schedule: git
	 * being unavailable is an ordinary answer, not something to raise a
	 * toast over.
	 */
	status: (agentId: string, sessionId: string) =>
		client.get<WorkspaceStatus>(
			'/workspace/status',
			{ agent_id: agentId, session_id: sessionId },
			{ silent: true },
		),
};
