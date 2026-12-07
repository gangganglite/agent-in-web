import { cpSync, existsSync, mkdtempSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import type { Page } from '@playwright/test';

import {
	addCredential,
	agentIdByName,
	createUser,
	expect,
	login,
	messages,
	modelRequests,
	newSession,
	openPanel,
	scriptModel,
	send,
	services,
	shot,
	test,
} from './helpers';

const OPS_DIR = join(process.cwd(), 'e2e/fixtures/ops-dir');
const EMPTY_DIR = join(process.cwd(), 'e2e/fixtures/empty-dir');
const REFS_ONLY_DIR = join(process.cwd(), 'e2e/fixtures/refs-only');
const FORBIDDEN = [
	'SHOULD-NOT-UPLOAD-VENV',
	'SHOULD-NOT-UPLOAD-NM',
	'UNCHECKED-E2E-CONTENT',
	'AIW-FAKE-COOKIE',
	'RESERVED-SKILLS',
];

function treeContains(root: string, needle: string): boolean {
	for (const entry of readdirSync(root, { withFileTypes: true })) {
		const path = join(root, entry.name);
		if (entry.isDirectory()) {
			if (treeContains(path, needle)) return true;
		} else if (entry.isFile() && readFileSync(path).includes(needle)) {
			return true;
		}
	}
	return false;
}

async function pickFolder(page: Page, folder: string) {
	await page.getByRole('button', { name: '导入运营目录' }).click();
	await page.getByTestId('import-folder-input').setInputFiles(folder);
}

function countImportRequests(page: Page): { bodies: string[] } {
	const seen = { bodies: [] as string[] };
	page.on('request', (request) => {
		if (request.method() === 'POST' && request.url().includes('/api/agents/import')) {
			seen.bodies.push(request.postData() ?? '');
		}
	});
	return seen;
}

test('AC-06/AC-07/AC-08/AC-09/AC-25 导入预览、筛选上传、结果、重名与文件面板', async ({ page }) => {
	const svc = await services();
	// A private copy, so the source `AGENTS.md` can be edited after the import.
	const source = join(mkdtempSync(join(tmpdir(), 'aiw-ops-')), 'ops-dir');
	cpSync(OPS_DIR, source, { recursive: true });
	const rules = readFileSync(join(source, 'AGENTS.md'), 'utf8');
	const configPath = join(source, '.codex/config.toml');
	const backend = join(process.cwd(), '../backend');
	const config = readFileSync(configPath, 'utf8')
		.replace('http://127.0.0.1:9/mcp', svc.mcp_url)
		.replace('AIW-FAKE-E2E-MCP', svc.mcp_secret)
		.replace(
			'command = "python3"',
			`command = ${JSON.stringify(join(backend, '.venv/bin/python'))}`,
		)
		.replace('"server.py"', JSON.stringify(join(backend, 'tests/support/mcp_stdio_server.py')));
	writeFileSync(configPath, config);

	await createUser('e2e-import');
	await login(page, 'e2e-import');
	await addCredential(page, '导入模型', svc.model_url, 'AIW-FAKE-MODEL-KEY-93be17');
	await page.getByRole('button', { name: '对话', exact: true }).click();
	const imports = countImportRequests(page);

	await pickFolder(page, source);
	const preview = page.getByTestId('import-preview');
	await expect(preview).toContainText('已选择：ops-dir', { timeout: 15000 });
	await expect(preview).toContainText(`AGENTS.md（${[...rules].length} 字符）`);
	await expect(preview).toContainText('4 个有效，2 个无效');
	await expect(preview.getByLabel(/^missing-desc/)).toBeDisabled();
	await expect(preview.getByLabel(/^missing-md/)).toBeDisabled();
	await expect(preview).toContainText('SKILL.md 缺少 description');
	await expect(preview).toContainText('文件夹根目录没有 SKILL.md');
	await expect(preview.getByLabel(/^remote_test/)).toBeChecked();
	await expect(preview).toContainText('remote_test网络地址');
	await expect(preview).toContainText('local_test本地命令');
	await expect(preview).toContainText('disabled_one：已停用');
	await expect(preview).toContainText('env_secret：密钥来自环境变量');
	for (const name of ['work_rule/团队成员移除.md', 'work_rule/账号同步.md']) {
		await expect(preview.getByLabel(name)).toBeChecked();
	}
	await expect(preview.getByLabel('skills-lock.json')).not.toBeChecked();
	await expect(preview.getByLabel(/^cookie\.json/)).not.toBeChecked();
	await expect(preview.getByText('cookie.json').locator('..')).toContainText('疑似凭据');
	await expect(preview.getByLabel('unchecked.txt')).not.toBeChecked();
	const previewText = (await preview.textContent()) ?? '';
	for (const hidden of ['.venv', 'node_modules', '.codex', svc.mcp_secret, 'AIW-FAKE-E2E-ENV']) {
		expect(previewText).not.toContain(hidden);
	}
	await expect(preview).toContainText('未勾选的内容不会上传。');
	await shot(page, 'import-preview');
	expect(imports.bodies).toHaveLength(0);

	await page.getByLabel('智能体名称').fill('导入测试A');
	const started = Date.now();
	await page.getByRole('button', { name: '导入', exact: true }).click();
	const result = page.getByTestId('import-result');
	await expect(result).toContainText(
		'已创建智能体“导入测试A”：规则 已导入，技能 3 个，MCP 2 个，参考文件 2 个。',
		{ timeout: 60000 },
	);
	expect(Date.now() - started).toBeLessThan(60000);
	await expect(result).toContainText('已跳过：');
	await expect(result).toContainText('missing-desc：技能无效');
	await expect(result).toContainText('duplicate：技能重名');
	await shot(page, 'import-result');

	expect(imports.bodies).toHaveLength(1);
	for (const forbidden of FORBIDDEN) expect(imports.bodies[0]).not.toContain(forbidden);
	for (const forbidden of FORBIDDEN) expect(treeContains(svc.data_dir, forbidden)).toBe(false);

	await page.getByRole('button', { name: '完成' }).click();
	await expect(page.getByTestId('agent-select')).toHaveText('导入测试A');
	const agentId = await agentIdByName(page, '导入测试A');
	const workdir = join(svc.data_dir, 'workspaces', agentId);
	expect(existsSync(workdir)).toBe(true);

	const agents = (await (await page.request.get('/api/as/agent/')).json()) as {
		agents: { id: string; data: { system_prompt: string } }[];
	};
	expect(agents.agents.find((agent) => agent.id === agentId)?.data.system_prompt).toBe(rules);
	writeFileSync(join(source, 'AGENTS.md'), '本机后来改掉的规则', 'utf8');

	await openPanel(page, '技能');
	for (const skill of ['alpha', 'beta', 'duplicate']) {
		await expect(page.getByRole('button', { name: skill, exact: true })).toBeVisible();
	}
	await expect(page.getByText('missing-desc')).toHaveCount(0);
	const skillDirs = readdirSync(join(workdir, 'skills', agentId)).filter(
		(name) => !name.startsWith('.'),
	);
	expect(skillDirs.sort()).toEqual(['alpha', 'beta', 'duplicate']);
	expect(readFileSync(join(workdir, 'skills', agentId, 'alpha/references/ref.txt'))).toEqual(
		readFileSync(join(OPS_DIR, '.agents/skills/alpha/references/ref.txt')),
	);

	await openPanel(page, 'MCP');
	const mcpConfigs = page.getByTestId('mcp-config');
	await expect(mcpConfigs).toHaveCount(2);
	await expect(mcpConfigs.first()).toContainText('••••••••');
	expect((await page.locator('body').textContent()) ?? '').not.toContain('AIW-FAKE-E2E');

	await openPanel(page, '文件');
	const files = page.getByTestId('files-panel');
	await expect(files.getByRole('button', { name: 'work_rule' })).toBeVisible();
	for (const system of ['skills', 'sessions', 'data', '.mcp']) {
		await expect(files.getByRole('button', { name: system, exact: true })).toHaveCount(0);
	}
	await files.getByRole('button', { name: 'work_rule' }).click();
	await shot(page, 'files-panel');
	await files.getByRole('button', { name: '团队成员移除.md' }).click();
	const original = readFileSync(join(OPS_DIR, 'work_rule/团队成员移除.md'), 'utf8');
	await expect(files.getByTestId('file-content')).toHaveText(original.trimEnd());
	await files.getByRole('button', { name: '编辑' }).click();
	await files
		.getByRole('textbox', { name: 'work_rule/团队成员移除.md' })
		.fill('面板编辑后的规则');
	const saved = page.waitForResponse(
		(response) =>
			response.request().method() === 'PUT' && response.url().includes('/files/content'),
	);
	await files.getByRole('button', { name: '保存' }).click();
	expect((await saved).status()).toBe(200);
	await files.getByRole('button', { name: '返回' }).click();
	await files.getByRole('button', { name: '团队成员移除.md' }).click();
	await expect(files.getByTestId('file-content')).toHaveText('面板编辑后的规则');
	expect(readFileSync(join(workdir, 'work_rule/团队成员移除.md'), 'utf8')).toBe(
		'面板编辑后的规则',
	);

	await newSession(page);
	await scriptModel([
		[
			{
				type: 'function_call',
				name: 'Read',
				arguments: { file_path: join(workdir, 'work_rule/团队成员移除.md') },
			},
		],
		[{ type: 'text', text: '【运营】已读取' }],
	]);
	await send(page, '读一下移除规则');
	await expect(messages(page)).toContainText('【运营】已读取', { timeout: 15000 });
	const raw = JSON.stringify(await modelRequests());
	expect(raw).toContain('面板编辑后的规则');
	expect(raw).toContain('所有回复以【运营】开头');
	expect(raw).not.toContain('本机后来改掉的规则');
	for (const skill of ['alpha', 'beta', 'duplicate']) expect(raw).toContain(skill);

	writeFileSync(join(workdir, 'photo.png'), Buffer.from([137, 80, 78, 71, 0, 1, 2, 255]));
	await files.getByRole('button', { name: '返回' }).click();
	await files.getByRole('button', { name: '返回' }).click();
	await files.getByRole('button', { name: 'photo.png' }).click();
	await expect(page.getByText('这个文件不是文本，或超过 2 MiB，不能在这里查看。')).toBeVisible();
	await expect(files.getByRole('button', { name: '编辑' })).toHaveCount(0);
	await shot(page, 'file-binary-c15');

	await pickFolder(page, source);
	await expect(page.getByTestId('import-preview')).toContainText('已选择：ops-dir', {
		timeout: 15000,
	});
	await page.getByLabel('智能体名称').fill('导入测试A');
	await expect(page.getByRole('alert')).toHaveText('已有同名的智能体，请换一个名称');
	await expect(page.getByRole('button', { name: '导入', exact: true })).toBeDisabled();
	await page.getByRole('button', { name: '取消' }).click();
	expect(imports.bodies).toHaveLength(1);
});

test('AC-06/AC-08 空目录显示 C-05，取消不发送请求', async ({ page }) => {
	await createUser('e2e-empty-import');
	await login(page, 'e2e-empty-import');
	const imports = countImportRequests(page);
	await pickFolder(page, EMPTY_DIR);
	await expect(page.getByRole('dialog').getByRole('alert')).toHaveText(
		'这个文件夹里没有找到 AGENTS.md、技能或 MCP 配置。请确认选择的是运营目录的根目录。',
		{ timeout: 15000 },
	);
	await expect(page.getByRole('button', { name: '导入', exact: true })).toBeDisabled();
	await page.getByRole('button', { name: '取消' }).click();

	// Reference files are one of the four recognised kinds, so a folder
	// holding nothing else still reaches the preview.
	await pickFolder(page, REFS_ONLY_DIR);
	await expect(page.getByTestId('import-preview').getByLabel('notes/a.md')).toBeChecked({
		timeout: 15000,
	});
	await expect(page.getByTestId('import-preview')).toContainText('没有找到 AGENTS.md');
	await page.getByRole('button', { name: '取消' }).click();

	await pickFolder(page, OPS_DIR);
	await expect(page.getByTestId('import-preview')).toBeVisible({ timeout: 15000 });
	await page.getByRole('button', { name: '取消' }).click();
	await expect(page.getByRole('dialog')).toBeHidden();
	expect(imports.bodies).toHaveLength(0);
	const agents = (await (await page.request.get('/api/as/agent/')).json()) as {
		agents: unknown[];
	};
	expect(agents.agents).toHaveLength(0);
});

test('AC-09 导入失败显示 C-11，恢复后同名可成功', async ({ page, apiWatch }) => {
	apiWatch.allow(/^500 POST \/api\/agents\/import$/);
	const svc = await services();
	await createUser('e2e-import-failure');
	await login(page, 'e2e-import-failure');
	await pickFolder(page, OPS_DIR);
	await expect(page.getByTestId('import-preview')).toBeVisible({ timeout: 15000 });
	await page.getByLabel('智能体名称').fill('失败恢复');
	await fetch('http://127.0.0.1:8611/control/workspaces-mode/365', { method: 'POST' });
	try {
		await page.getByRole('button', { name: '导入', exact: true }).click();
		await expect(page.getByRole('dialog').getByRole('alert')).toContainText(
			'导入没有完成，未创建智能体。',
			{ timeout: 15000 },
		);
	} finally {
		await fetch('http://127.0.0.1:8611/control/workspaces-mode/448', { method: 'POST' });
	}
	const agents = (await (await page.request.get('/api/as/agent/')).json()) as {
		agents: unknown[];
	};
	expect(agents.agents).toHaveLength(0);
	expect(readdirSync(join(svc.data_dir, 'tmp'))).toEqual([]);
	await page.getByRole('button', { name: '导入', exact: true }).click();
	await expect(page.getByTestId('import-result')).toContainText('已创建智能体“失败恢复”', {
		timeout: 30000,
	});
});
