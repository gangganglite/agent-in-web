import { existsSync, mkdirSync, mkdtempSync, readdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import type { Page } from '@playwright/test';

import {
	addCredential,
	addMcp,
	agentIdByName,
	createAgent,
	createUser,
	expect,
	login,
	messages,
	modelRequests,
	newSession,
	openPanel,
	scriptModel,
	selectAgent,
	send,
	services,
	shot,
	test,
} from './helpers';

const MODEL_KEY = 'AIW-FAKE-MODEL-KEY-93be17';
const ENV_SECRET = 'AIW-FAKE-ENV-KEY-c41e08';
const QUERY_SECRET = 'AIW-FAKE-QUERY-KEY-5d2c44';
const BACKEND = join(process.cwd(), '../backend');

function skillFolder(root: string, folder: string, files: Record<string, string>): string {
	const dir = join(root, folder);
	for (const [name, content] of Object.entries(files)) {
		mkdirSync(join(dir, name, '..'), { recursive: true });
		writeFileSync(join(dir, name), content, 'utf8');
	}
	return dir;
}

async function uploadSkill(page: Page, folder: string) {
	await page.getByRole('button', { name: '添加技能' }).click();
	const dialog = page.getByRole('dialog');
	await page.getByTestId('skill-folder-input').setInputFiles(folder);
	await dialog.getByRole('button', { name: '添加', exact: true }).click();
	return dialog;
}

function toolNames(request: unknown): string[] {
	const tools = (request as { tools?: { name?: string }[] }).tools ?? [];
	return tools.map((tool) => tool.name ?? '');
}

test('AC-10 技能全文、上传、无效拒绝、替换、删除并进入模型提示', async ({ page }) => {
	const svc = await services();
	const root = mkdtempSync(join(tmpdir(), 'aiw-skills-'));
	const s1Text = '---\nname: s1\ndescription: 第一个技能的描述甲\n---\n# S1 第一版\n';
	const s1 = skillFolder(root, 's1', { 'SKILL.md': s1Text, 'references/old.txt': '旧文件' });
	const s2 = skillFolder(root, 's2', {
		'SKILL.md': '---\nname: s2\ndescription: 第二个技能的描述乙\n---\n# S2\n',
	});
	const invalid = skillFolder(root, 'not-a-skill', { 'readme.txt': '没有技能文件' });
	const s1NewText = '---\nname: s1\ndescription: 第一个技能的描述丙\n---\n# S1 第二版\n';
	const s1New = skillFolder(root, 's1-new', {
		'SKILL.md': s1NewText,
		'references/new.txt': '新文件',
	});

	await createUser('e2e-skills');
	await login(page, 'e2e-skills');
	await addCredential(page, '技能模型', svc.model_url, MODEL_KEY);
	await createAgent(page, '技能智能体', '技能规则');
	const agentId = await agentIdByName(page, '技能智能体');
	const skillsDir = join(svc.data_dir, 'workspaces', agentId, 'skills', agentId);
	await openPanel(page, '技能');

	await expect(await uploadSkill(page, s1)).toBeHidden();
	await page.getByRole('button', { name: 's1', exact: true }).click();
	await expect(page.getByTestId('skill-markdown')).toHaveText(s1Text.trimEnd());
	await page.keyboard.press('Escape');

	await expect(await uploadSkill(page, s2)).toBeHidden();
	await expect(page.getByRole('button', { name: 's2', exact: true })).toBeVisible();
	await shot(page, 'skills-panel');

	const rejected = await uploadSkill(page, invalid);
	await expect(rejected.getByRole('alert')).toHaveText('无法添加：文件夹根目录没有 SKILL.md');
	await rejected.getByRole('button', { name: '取消' }).click();
	await expect(page.getByRole('button', { name: 'not-a-skill' })).toHaveCount(0);

	const replacing = await uploadSkill(page, s1New);
	await expect(replacing.getByRole('alertdialog')).toHaveText(
		'已有名为“s1”的技能。替换后，旧技能的全部文件会被删除。',
	);
	await expect(replacing.getByRole('button', { name: '取消' })).toBeVisible();
	await shot(page, 'skill-replace-confirm');
	await replacing.getByRole('button', { name: '替换' }).click();
	await expect(replacing).toBeHidden();
	await page.getByRole('button', { name: 's1', exact: true }).click();
	await expect(page.getByTestId('skill-markdown')).toHaveText(s1NewText.trimEnd());
	await page.keyboard.press('Escape');
	const s1Dirs = readdirSync(skillsDir).filter((name) => !name.startsWith('.') && name !== 's2');
	expect(s1Dirs).toHaveLength(1);
	expect(existsSync(join(skillsDir, s1Dirs[0], 'references/new.txt'))).toBe(true);
	expect(existsSync(join(skillsDir, s1Dirs[0], 'references/old.txt'))).toBe(false);

	const s2Row = page
		.getByRole('button', { name: 's2', exact: true })
		.locator('xpath=ancestor::*[@data-slot="item"][1]');
	await s2Row.hover();
	await s2Row.getByRole('button', { name: '删除' }).click();
	await page.getByRole('dialog').getByRole('button', { name: '确认' }).click();
	await expect(page.getByRole('button', { name: 's2', exact: true })).toHaveCount(0);

	await newSession(page);
	await scriptModel([[{ type: 'text', text: '我有技能 s1' }]]);
	await send(page, '你有哪些技能');
	await expect(messages(page)).toContainText('我有技能 s1');
	const raw = JSON.stringify(await modelRequests());
	expect(raw).toContain('第一个技能的描述丙');
	expect(raw).not.toContain('第一个技能的描述甲');
	expect(raw).not.toContain('第二个技能的描述乙');
});

test('AC-11/AC-17 MCP 清单、密钥、小眼睛、隔离、删除智能体', async ({ page }) => {
	const svc = await services();
	await createUser('e2e-mcps');
	await login(page, 'e2e-mcps');
	await addCredential(page, 'MCP 模型', svc.model_url, MODEL_KEY);
	await createAgent(page, '智能体B', 'B 的规则');
	await createAgent(page, '智能体A', 'A 的规则全文');
	const agentA = await agentIdByName(page, '智能体A');
	const workdirA = join(svc.data_dir, 'workspaces', agentA);
	await openPanel(page, 'MCP');

	const remote = {
		mcpServers: {
			remote: {
				url: `${svc.mcp_url}?token=${QUERY_SECRET}`,
				headers: { Authorization: `Bearer ${svc.mcp_secret}` },
			},
		},
	};
	const local = {
		mcpServers: {
			local: {
				command: join(BACKEND, '.venv/bin/python'),
				args: [join(BACKEND, 'tests/support/mcp_stdio_server.py')],
				env: { AIW_TEST_MCP_ENV: ENV_SECRET },
			},
		},
	};
	await expect(await addMcp(page, remote)).toBeHidden();
	await expect(await addMcp(page, local)).toBeHidden({ timeout: 30000 });
	const configs = page.getByTestId('mcp-config');
	await expect(configs).toHaveCount(2);
	await expect(page.getByRole('button', { name: '1 个工具' })).toBeVisible({ timeout: 30000 });
	await expect(page.getByRole('button', { name: '2 个工具' })).toBeVisible({ timeout: 30000 });
	await expect(page.getByTitle('连接正常')).toHaveCount(2);
	await expect(configs.nth(0)).toContainText('token=••••••••');
	await expect(configs.nth(0)).toContainText('Authorization••••••••');
	await expect(configs.nth(1)).toContainText('AIW_TEST_MCP_ENV••••••••');
	const body = (await page.locator('body').textContent()) ?? '';
	for (const secret of [svc.mcp_secret, ENV_SECRET, QUERY_SECRET]) {
		expect(body).not.toContain(secret);
	}
	const listed = await (await page.request.get(`/api/agents/${agentA}/mcps`)).text();
	for (const secret of [svc.mcp_secret, ENV_SECRET, QUERY_SECRET]) {
		expect(listed).not.toContain(secret);
	}
	await shot(page, 'mcp-panel');

	await page.getByRole('button', { name: '显示密钥' }).first().click();
	await expect(configs.nth(0)).toContainText(`Bearer ${svc.mcp_secret}`);
	await expect(configs.nth(0)).toContainText(`token=${QUERY_SECRET}`);
	await page.getByRole('button', { name: '隐藏密钥' }).click();
	await expect(configs.nth(0)).not.toContainText(svc.mcp_secret);

	const duplicate = await addMcp(page, remote);
	await expect(duplicate.getByRole('alert')).toHaveText('已有名为“remote”的 MCP，请先删除或改名');
	await duplicate.getByRole('button', { name: '取消' }).click();
	await expect(configs).toHaveCount(2);

	// Saving with every secret left blank keeps the MCP connected.
	await page.getByRole('button', { name: '编辑' }).first().click();
	let edit = page.getByRole('dialog');
	await expect(edit).toContainText('正在运行的会话可能受影响。');
	await expect(edit.getByLabel('Authorization 的值')).toHaveValue('');
	await shot(page, 'mcp-edit');
	await edit.getByLabel('保持连接').check();
	await edit.getByRole('button', { name: '保存' }).click();
	await expect(edit).toBeHidden();
	await expect(page.getByTitle('连接正常')).toHaveCount(2, { timeout: 30000 });

	await page.getByRole('button', { name: '编辑' }).first().click();
	edit = page.getByRole('dialog');
	await edit.getByLabel('网址').fill(`${svc.mcp_url}-unavailable?token=••••••••`);
	await edit.getByRole('button', { name: '保存' }).click();
	await expect(edit).toBeHidden();
	await expect(page.getByTitle('无法连接')).toHaveCount(1, { timeout: 30000 });
	const failure = page.getByRole('alert').filter({ hasText: '无法连接' });
	await expect(failure).toBeVisible();
	expect(((await failure.textContent()) ?? '').length).toBeGreaterThan('无法连接'.length);
	for (const secret of [svc.mcp_secret, QUERY_SECRET]) {
		await expect(failure).not.toContainText(secret);
	}
	await shot(page, 'mcp-panel-unhealthy');

	await newSession(page);
	await scriptModel([
		[{ type: 'function_call', name: 'mcp__local__stdio_echo', arguments: {} }],
		[{ type: 'text', text: 'A 的第一次回复' }],
	]);
	await send(page, 'A 会话一');
	await expect(messages(page)).toContainText('A 的第一次回复', { timeout: 30000 });
	let requests = await modelRequests();
	expect(toolNames(requests[0])).toContain('mcp__local__stdio_echo');
	expect(JSON.stringify(requests[1])).toContain('stdio-ok');
	const sessionA = page.url().split('/').pop()!;

	await newSession(page);
	await scriptModel([[{ type: 'text', text: 'A 的第二次回复' }]]);
	await send(page, 'A 会话二');
	await expect(messages(page)).toContainText('A 的第二次回复', { timeout: 30000 });
	expect(toolNames((await modelRequests())[0])).toContain('mcp__local__stdio_echo');

	await selectAgent(page, '智能体B');
	await expect(page.getByTestId('mcp-config')).toHaveCount(0);
	await openPanel(page, '技能');
	await expect(page.getByText('暂无技能')).toBeVisible();
	await openPanel(page, '文件');
	await expect(page.getByTestId('files-panel')).toContainText('这个目录是空的');
	await expect(page.getByText('A 会话一')).toHaveCount(0);
	await newSession(page);
	await scriptModel([[{ type: 'text', text: 'B 的回复' }]]);
	await send(page, 'B 会话');
	await expect(messages(page)).toContainText('B 的回复', { timeout: 30000 });
	requests = await modelRequests();
	expect(toolNames(requests[0]).filter((name) => name.startsWith('mcp__'))).toEqual([]);
	const rawB = JSON.stringify(requests);
	expect(rawB).toContain('B 的规则');
	expect(rawB).not.toContain('A 的规则全文');

	await selectAgent(page, '智能体A');
	const localRow = page
		.getByTestId('mcp-config')
		.nth(1)
		.locator('xpath=ancestor::*[@data-slot="item"][1]');
	await localRow.getByRole('button', { name: '删除' }).click();
	const confirm = page.getByRole('dialog');
	await expect(confirm).toContainText('正在运行的会话可能受影响。');
	await confirm.getByRole('button', { name: '确认' }).click();
	await expect(page.getByTestId('mcp-config')).toHaveCount(1);
	await newSession(page);
	await scriptModel([[{ type: 'text', text: 'A 的第三次回复' }]]);
	await send(page, 'A 会话三');
	await expect(messages(page)).toContainText('A 的第三次回复', { timeout: 30000 });
	expect(toolNames((await modelRequests())[0])).not.toContain('mcp__local__stdio_echo');
	expect(existsSync(join(workdirA, '.mcp'))).toBe(false);

	await page.getByRole('button', { name: '更多操作' }).first().click();
	await page.getByRole('menuitem', { name: '删除智能体' }).click();
	const remove = page.getByRole('dialog');
	await expect(remove).toContainText(
		'删除“智能体A”后，它的规则、技能、MCP、会话和工作目录里的文件都会被删除，无法恢复。',
	);
	await shot(page, 'agent-delete-confirm');
	await remove.getByRole('button', { name: '删除' }).click();
	await expect(remove).toBeHidden();
	await expect(page.getByTestId('agent-select')).toHaveText('智能体B');
	expect(existsSync(workdirA)).toBe(false);
	const gone = await page.request.get(`/api/as/sessions/${sessionA}/messages?agent_id=${agentA}`);
	expect(gone.status()).toBe(404);
	await expect(page.getByRole('listitem').filter({ hasText: 'B 会话' })).toBeVisible();
	const agents = (await (await page.request.get('/api/as/agent/')).json()) as {
		agents: { data: { name: string } }[];
	};
	expect(agents.agents.map((agent) => agent.data.name)).toEqual(['智能体B']);
});
