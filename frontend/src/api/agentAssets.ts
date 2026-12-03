import { projectClient } from './client';
import type { MCPClient, MCPClientStatus, Skill } from './types';

export interface AgentSkillRow {
	name: string;
	description: string;
}

export interface AgentSkillDetail extends AgentSkillRow {
	markdown: string;
}

export interface FileEntry {
	name: string;
	path: string;
	type: 'file' | 'directory';
	size: number | null;
}

export interface UploadEntry {
	path: string;
	file: File;
}

export interface ImportSkipped {
	kind: 'skill' | 'mcp' | 'file';
	name: string;
	reason: string;
}

export interface ImportResult {
	agent_id: string;
	name: string;
	rules_imported: boolean;
	skills: number;
	mcps: number;
	references: number;
	skipped: ImportSkipped[];
}

export interface ImportManifest {
	name: string;
	rules: boolean;
	skills: string[];
	mcps: MCPClient[];
	references: string[];
}

function uploadForm(manifest: Record<string, unknown>, entries: UploadEntry[]): FormData {
	const form = new FormData();
	form.append(
		'manifest',
		JSON.stringify({
			...manifest,
			entries: entries.map((entry) => ({ path: entry.path, size: entry.file.size })),
		}),
	);
	for (const entry of entries) form.append('files', entry.file, 'file');
	return form;
}

export const agentAssetsApi = {
	skills: (agentId: string) =>
		projectClient.get<{ skills: AgentSkillRow[] }>(`/agents/${agentId}/skills`),
	skillDetail: (agentId: string, name: string) =>
		projectClient.get<AgentSkillDetail>(
			`/agents/${agentId}/skills/${encodeURIComponent(name)}`,
		),
	uploadSkill: (agentId: string, files: File[], replace = false) =>
		projectClient.upload<{ name: string }>(
			`/agents/${agentId}/skills/upload${replace ? '?replace=true' : ''}`,
			uploadForm(
				{},
				files.map((file) => ({ path: file.webkitRelativePath || file.name, file })),
			),
			{ silent: true },
		),
	deleteSkill: (agentId: string, name: string) =>
		projectClient.delete(`/agents/${agentId}/skills/${encodeURIComponent(name)}`),
	mcps: (agentId: string) => projectClient.get<{ mcps: MCPClient[] }>(`/agents/${agentId}/mcps`),
	mcpStatus: (agentId: string) =>
		projectClient.get<{
			mcps: Array<Pick<MCPClientStatus, 'name' | 'is_healthy' | 'tools' | 'error'>>;
		}>(`/agents/${agentId}/mcps/status`),
	addMcp: (agentId: string, client: MCPClient) =>
		projectClient.post(`/agents/${agentId}/mcps`, client, undefined, { silent: true }),
	updateMcp: (agentId: string, name: string, client: MCPClient) =>
		projectClient.patch(
			`/agents/${agentId}/mcps/${encodeURIComponent(name)}`,
			client,
			undefined,
			{
				silent: true,
			},
		),
	deleteMcp: (agentId: string, name: string) =>
		projectClient.delete(`/agents/${agentId}/mcps/${encodeURIComponent(name)}`),
	mcpSecrets: (agentId: string, name: string) =>
		projectClient.get<{ client: MCPClient }>(
			`/agents/${agentId}/mcps/${encodeURIComponent(name)}/secrets`,
		),
	files: (agentId: string, path = '') =>
		projectClient.get<{ path: string; entries: FileEntry[] }>(
			`/agents/${agentId}/files`,
			path ? { path } : undefined,
		),
	fileContent: (agentId: string, path: string) =>
		projectClient.get<{ path: string; content: string }>(
			`/agents/${agentId}/files/content`,
			{ path },
			{ silent: true },
		),
	saveFile: (agentId: string, path: string, content: string) =>
		projectClient.put(`/agents/${agentId}/files/content?path=${encodeURIComponent(path)}`, {
			content,
		}),
	importDirectory: (manifest: ImportManifest, entries: UploadEntry[]) =>
		projectClient.upload<ImportResult>('/agents/import', uploadForm({ ...manifest }, entries), {
			silent: true,
		}),
};

export type { Skill };
