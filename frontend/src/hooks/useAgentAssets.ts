import { useCallback, useEffect, useState } from 'react';

import type { MCPClient, MCPClientStatus, Skill } from '@/api';
import { agentAssetsApi } from '@/api/agentAssets';

export function useAgentAssets(agentId: string | null) {
	const [mcps, setMcps] = useState<MCPClientStatus[]>([]);
	const [skills, setSkills] = useState<Skill[]>([]);
	const [loading, setLoading] = useState(false);
	const [skillsLoading, setSkillsLoading] = useState(false);

	const refetch = useCallback(async () => {
		if (!agentId) {
			setMcps([]);
			return;
		}
		setLoading(true);
		try {
			const [listed, status] = await Promise.all([
				agentAssetsApi.mcps(agentId),
				agentAssetsApi.mcpStatus(agentId),
			]);
			const byName = new Map(status.mcps.map((row) => [row.name, row]));
			setMcps(
				listed.mcps.map((client) => {
					const row = byName.get(client.name);
					return {
						...client,
						is_healthy: row?.is_healthy ?? false,
						tools: row?.tools ?? [],
						error: row?.error || null,
					};
				}),
			);
		} catch {
			setMcps([]);
		} finally {
			setLoading(false);
		}
	}, [agentId]);

	const refetchSkills = useCallback(async () => {
		if (!agentId) {
			setSkills([]);
			return;
		}
		setSkillsLoading(true);
		try {
			const res = await agentAssetsApi.skills(agentId);
			setSkills(
				res.skills.map((skill) => ({ ...skill, dir: '', markdown: '', updated_at: 0 })),
			);
		} catch {
			setSkills([]);
		} finally {
			setSkillsLoading(false);
		}
	}, [agentId]);

	useEffect(() => {
		void refetch();
	}, [refetch]);
	useEffect(() => {
		void refetchSkills();
	}, [refetchSkills]);

	const addMcps = useCallback(
		async (clients: MCPClient[]) => {
			if (!agentId) throw new Error('No agent selected');
			try {
				for (const mcp of clients) await agentAssetsApi.addMcp(agentId, mcp);
			} finally {
				await refetch();
			}
		},
		[agentId, refetch],
	);

	const updateMcp = useCallback(
		async (name: string, client: MCPClient) => {
			if (!agentId) throw new Error('No agent selected');
			await agentAssetsApi.updateMcp(agentId, name, client);
			await refetch();
		},
		[agentId, refetch],
	);

	const removeMcp = useCallback(
		async (name: string) => {
			if (!agentId) throw new Error('No agent selected');
			await agentAssetsApi.deleteMcp(agentId, name);
			await refetch();
		},
		[agentId, refetch],
	);

	const loadMcpSecrets = useCallback(
		async (name: string) => {
			if (!agentId) throw new Error('No agent selected');
			return (await agentAssetsApi.mcpSecrets(agentId, name)).client;
		},
		[agentId],
	);

	const uploadSkill = useCallback(
		async (files: File[], replace = false) => {
			if (!agentId) throw new Error('No agent selected');
			await agentAssetsApi.uploadSkill(agentId, files, replace);
			await refetchSkills();
		},
		[agentId, refetchSkills],
	);

	const removeSkill = useCallback(
		async (name: string) => {
			if (!agentId) throw new Error('No agent selected');
			await agentAssetsApi.deleteSkill(agentId, name);
			await refetchSkills();
		},
		[agentId, refetchSkills],
	);

	const loadSkillMarkdown = useCallback(
		async (name: string) => {
			if (!agentId) throw new Error('No agent selected');
			return (await agentAssetsApi.skillDetail(agentId, name)).markdown;
		},
		[agentId],
	);

	return {
		mcps,
		loading,
		refetch,
		addMcps,
		updateMcp,
		removeMcp,
		loadMcpSecrets,
		skills,
		skillsLoading,
		uploadSkill,
		removeSkill,
		loadSkillMarkdown,
	};
}
