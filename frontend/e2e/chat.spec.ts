import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

import {
	addCredential,
	addMcp,
	agentIdByName,
	createAgent,
	createUser,
	expect,
	input,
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

const MODEL_KEY = 'AIW-FAKE-MODEL-KEY-93be17';

test('AC-05 凭证、小眼睛、自定义模型与一次流式对话', async ({ page }) => {
	const svc = await services();
	await createUser('e2e-chat5');
	await login(page, 'e2e-chat5');
	await addCredential(page, '测试模型', svc.model_url, MODEL_KEY);
	await expect(page.getByText('••••••••')).toBeVisible();
	await expect(page.getByText(MODEL_KEY)).toHaveCount(0);
	await shot(page, 'credentials-masked');
	const secretRequest = page.waitForRequest(/\/api\/credentials\/[^/]+\/secret$/);
	await page.getByRole('button', { name: '显示密钥' }).click();
	await secretRequest;
	await expect(page.getByText(MODEL_KEY)).toBeVisible();
	await shot(page, 'credentials-visible');
	await page.getByRole('button', { name: '隐藏密钥' }).click();
	await expect(page.getByText(MODEL_KEY)).toHaveCount(0);
	const listed = await (await page.request.get('/api/credentials')).text();
	expect(listed).not.toContain(MODEL_KEY);

	await createAgent(page, '对话智能体', '所有回复以【运营】开头');
	await newSession(page);
	await page.locator('#tour-llm-select').click();
	await expect(page.getByRole('menuitem', { name: /Responses API/ }).first()).toBeVisible();
	await page.getByLabel('自定义模型名').fill('my-custom-model');
	await page.getByRole('button', { name: '使用' }).click();
	await expect(page.locator('#tour-llm-select')).toContainText('my-custom-model');

	await scriptModel([
		[{ type: 'text', text: '', chunks: ['【运营】前半段', '，后半段完成'], pause_ms: 2000 }],
	]);
	await send(page, '你好');
	await expect(messages(page)).toContainText('【运营】前半段');
	expect(await messages(page).textContent()).not.toContain('后半段完成');
	await expect(messages(page)).toContainText('【运营】前半段，后半段完成');
	const requests = (await modelRequests()) as { model: string }[];
	expect(requests[0].model).toBe('my-custom-model');
});

test('AC-12/AC-16 工具步骤卡片、Markdown、规则进入模型且无确认入口', async ({ page }) => {
	const svc = await services();
	await createUser('e2e-chat12');
	await login(page, 'e2e-chat12');
	await addCredential(page, '工具模型', svc.model_url, MODEL_KEY);
	await createAgent(page, '工具智能体', '工具测试规则全文');
	const agentId = await agentIdByName(page, '工具智能体');

	await openPanel(page, 'MCP');
	await addMcp(page, {
		mcpServers: {
			test: { url: svc.mcp_url, headers: { Authorization: `Bearer ${svc.mcp_secret}` } },
		},
	});
	await expect(page.getByRole('button', { name: '1 个工具' })).toBeVisible({ timeout: 15000 });

	const workdir = join(svc.data_dir, 'workspaces', agentId);
	mkdirSync(workdir, { recursive: true });
	writeFileSync(join(workdir, 'probe.txt'), '工作目录内容', 'utf8');
	await newSession(page);
	await scriptModel([
		[{ type: 'function_call', name: 'mcp__test__http_echo', arguments: {} }],
		[
			{
				type: 'function_call',
				name: 'Read',
				arguments: { file_path: join(workdir, 'probe.txt') },
			},
		],
		[{ type: 'text', text: '# 工具标题\n\n- 列表项甲\n- 列表项乙\n\n工具最终回复' }],
	]);
	await send(page, '执行工具');
	const log = messages(page);
	await expect(log.getByText('工具最终回复')).toBeVisible({ timeout: 15000 });
	await expect(log.getByRole('heading', { name: '工具标题', level: 1 })).toBeVisible();
	await expect(log.getByRole('listitem')).toHaveText(['列表项甲', '列表项乙']);
	expect(await log.textContent()).not.toContain('"type"');

	await log.getByText('读取 1 个文件，调用 1 次 MCP').click();
	await expect(log).toContainText('http_echo');
	await expect(log).toContainText('probe.txt');
	await shot(page, 'chat-tool-steps');
	await log.getByText('http_echo').first().click();
	await expect(log).toContainText('http-ok');
	await log.getByText('probe.txt').first().click();
	await expect(log).toContainText('工作目录内容');
	await shot(page, 'chat-tool-step-expanded');

	await expect(page.getByText(/权限模式|允许一次|始终允许|拒绝/)).toHaveCount(0);
	await expect(input(page)).toBeEnabled();

	const raw = JSON.stringify(await modelRequests());
	expect(raw).toContain('工具测试规则全文');
	expect(raw).toContain('你的工作目录是');
	expect(raw).not.toContain('README.md');
	expect(raw).toContain('mcp__test__http_echo');
	for (const blocked of [
		'TeamCreate',
		'AgentCreate',
		'ScheduleCreate',
		'ScheduleList',
		'AskUser',
	]) {
		expect(raw).not.toContain(blocked);
	}
});

test('AC-16 修改规则后新会话使用新规则', async ({ page }) => {
	const svc = await services();
	await createUser('e2e-rules');
	await login(page, 'e2e-rules');
	await addCredential(page, '规则模型', svc.model_url, MODEL_KEY);
	await createAgent(page, '规则智能体', '所有回复以【运营】开头');
	await newSession(page);
	await scriptModel([[{ type: 'text', text: '【运营】旧回复' }]]);
	await send(page, '任务一');
	await expect(messages(page)).toContainText('【运营】旧回复');
	expect(JSON.stringify(await modelRequests())).toContain('所有回复以【运营】开头');

	await page.getByRole('button', { name: '更多操作' }).first().click();
	await page.getByRole('menuitem', { name: '设置' }).click();
	const dialog = page.getByRole('dialog');
	await expect(dialog.getByRole('textbox', { name: '规则' })).toHaveValue(
		'所有回复以【运营】开头',
	);
	await expect(dialog).toContainText(
		'智能体在每个会话里都会遵守这里的内容。修改后从下一条消息起生效。',
	);
	await expect(dialog.getByText('邀请配置')).toHaveCount(0);
	await dialog.getByRole('textbox', { name: '规则' }).fill('所有回复以【测试】开头');
	await shot(page, 'agent-dialog');
	await dialog.getByRole('button', { name: '保存' }).click();
	await expect(dialog).toBeHidden();

	await newSession(page);
	await scriptModel([[{ type: 'text', text: '【测试】新回复' }]]);
	await send(page, '任务二');
	await expect(messages(page)).toContainText('【测试】新回复');
	const raw = JSON.stringify(await modelRequests());
	expect(raw).toContain('所有回复以【测试】开头');
	expect(raw).not.toContain('所有回复以【运营】开头');
	expect(raw).not.toContain('README.md');
});

test('AC-18 会话状态、中断、重命名与删除', async ({ page }) => {
	const svc = await services();
	await createUser('e2e-sessionops');
	await login(page, 'e2e-sessionops');
	await addCredential(page, '会话模型', svc.model_url, MODEL_KEY);
	await createAgent(page, '会话智能体', '会话规则');

	await newSession(page);
	await scriptModel([[{ type: 'text', text: '另一个会话的回复' }]]);
	await send(page, '另一个会话');
	await expect(messages(page)).toContainText('另一个会话的回复');
	const other = page.getByRole('listitem').filter({ hasText: '另一个会话' });
	await expect(other).toBeVisible();

	await newSession(page);
	await scriptModel([
		[
			{
				type: 'function_call',
				name: 'Bash',
				arguments: { command: 'sleep 20', description: '耗时命令' },
			},
		],
		[{ type: 'text', text: '不应出现' }],
	]);
	await send(page, '耗时会话');
	// A session keeps its timestamp name until its first reply ends.
	const running = page
		.getByRole('listitem')
		.filter({ has: page.getByTestId('session-status') })
		.filter({ hasNotText: '另一个会话' });
	await expect(running.getByTestId('session-status')).toHaveText('运行中', { timeout: 10000 });
	await expect(other.getByTestId('session-status')).toHaveText('空闲');

	await page.getByRole('button', { name: '停止当前回复' }).click();
	await expect(running.getByTestId('session-status')).toHaveText('空闲', { timeout: 15000 });
	await scriptModel([[{ type: 'text', text: '中断后继续' }]]);
	await send(page, '继续');
	await expect(messages(page)).toContainText('中断后继续', { timeout: 15000 });
	expect(await messages(page).textContent()).not.toContain('不应出现');

	await other.hover();
	await other.getByRole('button', { name: '更多操作' }).click();
	await page.getByRole('menuitem', { name: '重命名' }).click();
	const rename = page.getByRole('dialog');
	await rename.getByRole('textbox').fill('改名后的会话');
	await rename.getByRole('button', { name: '确认' }).click();
	await expect(rename).toBeHidden();
	const renamed = page.getByRole('listitem').filter({ hasText: '改名后的会话' });
	await expect(renamed).toBeVisible();

	await renamed.getByRole('button', { name: '改名后的会话' }).click();
	const deletedUrl = page.url();
	await renamed.hover();
	await renamed.getByRole('button', { name: '更多操作' }).click();
	await page.getByRole('menuitem', { name: '删除' }).click();
	await page.getByRole('dialog').getByRole('button', { name: '删除' }).click();
	await expect(renamed).toHaveCount(0);
	const deletedId = deletedUrl.split('/').pop()!;
	const agentId = await agentIdByName(page, '会话智能体');
	const gone = await page.request.get(
		`/api/as/sessions/${deletedId}/messages?agent_id=${agentId}`,
	);
	expect(gone.status()).toBe(404);
});
