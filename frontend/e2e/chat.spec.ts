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
	await page.getByRole('button', { name: '隐藏密钥' }).click();
	await expect(page.getByText(MODEL_KEY)).toHaveCount(0);
	const listed = await (await page.request.get('/api/credentials')).text();
	expect(listed).not.toContain(MODEL_KEY);

	await createAgent(page, '对话智能体', '所有回复以【运营】开头');
	await newSession(page);
	await page.locator('#tour-llm-select').click();
	await expect(page.getByRole('menuitem', { name: /Responses API/ })).toHaveCount(0);
	await page.getByRole('menuitem', { name: 'my-custom-model', exact: true }).click();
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

	const previousUrl = page.url();
	await renamed.getByRole('button', { name: '改名后的会话' }).click();
	await expect(page).not.toHaveURL(previousUrl);
	const deletedUrl = page.url();
	await renamed.hover();
	await renamed.getByRole('button', { name: '更多操作' }).click();
	await page.getByRole('menuitem', { name: '删除' }).click();
	await page.getByRole('dialog').getByRole('button', { name: '删除' }).click();
	await expect(page.getByRole('dialog')).toBeHidden();
	await expect(renamed).toHaveCount(0);
	const deletedId = deletedUrl.split('/').pop()!;
	const agentId = await agentIdByName(page, '会话智能体');
	const gone = await page.request.get(
		`/api/as/sessions/${deletedId}/messages?agent_id=${agentId}`,
	);
	expect(gone.status()).toBe(404);
});

test('目录控制同名选模、思考档位、附件和失效会话恢复', async ({ page }) => {
	const svc = await services();
	await createUser('e2e-catalog-chat');
	await login(page, 'e2e-catalog-chat');
	const model = {
		id: 'shared',
		label: '研究模型',
		image_input: true,
		context_size: 1000000,
		output_size: 128000,
		reasoning_levels: [{ key: 'high', api_value: 'deep' }],
	};
	const createEndpoint = async (name: string, row: typeof model) => {
		const response = await page.request.post('/api/credentials', {
			data: {
				name,
				base_url: svc.model_url,
				api_key: 'fake-catalog-chat-key',
				models: [row],
			},
		});
		expect(response.status()).toBe(201);
		return ((await response.json()) as { credential_id: string }).credential_id;
	};
	const a = await createEndpoint('研究接口', model);
	await createEndpoint('文本接口', { ...model, label: '文本模型', image_input: false });
	const edit = async (models: object[]) => {
		const list = await page.request.get('/api/credentials');
		const { credentials } = (await list.json()) as {
			credentials: { id: string; updated_at: string }[];
		};
		const res = await page.request.patch('/api/credentials/' + a, {
			data: { models, expected_updated_at: credentials.find((c) => c.id === a)!.updated_at },
		});
		expect(res.status()).toBe(200);
	};
	await createAgent(page, '目录助手', '测试规则');
	await newSession(page);
	const select = page.locator('#tour-llm-select');
	const choose = async (label: string) => {
		await select.click();
		await page.getByRole('menuitem', { name: label, exact: true }).click();
		await expect(select).toHaveText(label);
	};
	const settings = page.getByRole('button', { name: '模型设置' });
	const level = page.getByLabel('思考深度');
	const chooseLevel = async (key: string) => {
		await settings.click();
		await level.click();
		await page.getByRole('menuitemradio', { name: key, exact: true }).click();
		await page.keyboard.press('Escape');
		await expect(input(page)).toBeEnabled();
	};
	await choose('研究模型');
	await settings.click();
	const temperature = page.getByLabel('温度');
	await temperature.fill('0.4');
	const saved = page.waitForResponse(
		(r) => r.request().method() === 'PATCH' && r.url().includes('/sessions/'),
	);
	await temperature.press('Tab');
	expect((await saved).ok()).toBeTruthy();
	await page.keyboard.press('Escape');
	await chooseLevel('high');
	await page.reload();
	await settings.click();
	await expect(level).toHaveText('high');
	await page.keyboard.press('Escape');
	await newSession(page);
	await expect(select).toHaveText('研究模型');
	await settings.click();
	await expect(level).toHaveText('high');
	await page.keyboard.press('Escape');
	await scriptModel([[{ type: 'text', text: '目录回复' }]]);
	await send(page, '测试自定义思考深度');
	await expect(messages(page)).toContainText('目录回复');
	expect((await modelRequests())[0]).toMatchObject({
		model: 'shared',
		reasoning: { effort: 'deep' },
		max_output_tokens: 128000,
		temperature: 0.4,
	});

	// A pending image stays visible until removed or a capable model is selected.
	await page
		.locator('input[type=file][multiple]')
		.last()
		.setInputFiles({
			name: 'test.png',
			mimeType: 'image/png',
			buffer: Buffer.from(
				'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j9xkAAAAASUVORK5CYII=',
				'base64',
			),
		});
	await choose('文本模型');
	await expect(page.getByRole('alert').filter({ hasText: '当前模型不支持此附件' })).toBeVisible();
	await choose('研究模型');
	await expect(page.getByRole('alert').filter({ hasText: '当前模型不支持此附件' })).toHaveCount(
		0,
	);
	await settings.click();
	await expect(level).toHaveText('接口默认');
	await page.keyboard.press('Escape');
	await chooseLevel('high');
	await edit([{ ...model, reasoning_levels: null }]);
	await page.reload();
	await expect(input(page)).toBeDisabled();
	await expect(messages(page)).toContainText('目录回复');
	await chooseLevel('接口默认');
	await edit([]);
	await page.reload();
	await expect(input(page)).toBeDisabled();
	await expect(select).toHaveText('shared');
	await choose('文本模型');
	await expect(input(page)).toBeEnabled();
	for (const event of ['paste', 'drop']) {
		await input(page).evaluate((element, kind) => {
			const transfer = new DataTransfer();
			transfer.items.add(new File(['test'], kind + '.png', { type: 'image/png' }));
			element.dispatchEvent(
				kind === 'paste'
					? new ClipboardEvent('paste', {
							clipboardData: transfer,
							bubbles: true,
							cancelable: true,
						})
					: new DragEvent('drop', {
							dataTransfer: transfer,
							bubbles: true,
							cancelable: true,
						}),
			);
		}, event);
		await expect(page.getByText(event + '.png', { exact: true })).toHaveCount(0);
	}
	await scriptModel([[{ type: 'text', text: '已恢复' }]]);
	await send(page, '继续');
	await expect(messages(page)).toContainText('已恢复');
	expect((await modelRequests())[0]).not.toHaveProperty('reasoning');
});

test('目录读取失败可重试，空目录会话可从聊天入口添加首个模型', async ({ page }) => {
	await createUser('e2e-catalog-empty-chat');
	await login(page, 'e2e-catalog-empty-chat');
	await createAgent(page, '空目录助手', '测试规则');
	await page.getByRole('button', { name: '新会话' }).click();
	const configure = page.getByRole('button', { name: '配置模型后即可对话' });
	await expect(configure).toBeVisible();
	const writes: string[] = [];
	page.on('request', (request) => {
		if (request.method() === 'PATCH' && request.url().includes('/sessions/'))
			writes.push(request.url());
	});
	const path = '**/api/credentials';
	await page.route(path, (route) => route.abort('failed'));
	await page.reload();
	const retry = page.getByRole('status').getByRole('button', { name: /重新加载/ });
	await expect(retry).toBeVisible();
	await expect(input(page)).toBeDisabled();
	await page.unroute(path);
	await retry.click();
	await expect(configure).toBeVisible();
	expect(writes).toHaveLength(0);
	await configure.click();
	const dialog = page.getByRole('dialog');
	await dialog.getByLabel('名称', { exact: true }).fill('新接口');
	await dialog.getByLabel('密钥').fill('fake-empty-catalog-key');
	await dialog.getByRole('button', { name: '添加模型' }).click();
	await dialog.getByLabel('模型 ID').fill('first-model');
	await dialog.getByRole('button', { name: '创建', exact: true }).click();
	await expect(page.locator('#tour-llm-select')).toHaveText('first-model');
	await expect(input(page)).toBeEnabled();
	expect(writes).toHaveLength(1);
});

test('首次聊天选模直接创建会话并启用输入框', async ({ page }) => {
	await createUser('e2e-first-selection');
	await login(page, 'e2e-first-selection');
	const picker = page.locator('#tour-llm-select');
	await expect(picker).toBeDisabled();
	await expect(page.getByText('请先在左侧创建或选择智能体，再选择模型开始对话。')).toBeVisible();
	await createAgent(page, '首聊助手', '测试规则');
	const { model_url } = await services();
	const response = await page.request.post('/api/credentials', {
		data: {
			name: '测试接口',
			api_key: 'fake-first-selection-key',
			base_url: model_url,
			models: [{ id: 'first' }, { id: 'chosen', label: '选中的模型' }],
		},
	});
	expect(response.ok()).toBeTruthy();
	await page.reload();
	await picker.click();
	await page.getByRole('menuitem', { name: '选中的模型', exact: true }).click();
	await expect(picker).toHaveText('选中的模型');
	await expect(input(page)).toBeEditable();
	await input(page).click();
	await expect(input(page)).toBeFocused();
	const agent = await agentIdByName(page, '首聊助手');
	const list = await page.request.get('/api/as/sessions/', { params: { agent_id: agent } });
	const { sessions } = (await list.json()) as {
		sessions: { session: { id: string; config: { chat_model_config: { model: string } } } }[];
	};
	expect(sessions).toHaveLength(1);
	expect(sessions[0].session.config.chat_model_config.model).toBe('chosen');
	await expect(page).toHaveURL(new RegExp(sessions[0].session.id + '$'));
	await page.reload();
	await expect(picker).toHaveText('选中的模型');
	await scriptModel([[{ type: 'text', text: '首聊成功' }]]);
	await send(page, '你好');
	await expect(messages(page)).toContainText('首聊成功');
	expect((await modelRequests())[0]).toMatchObject({ model: 'chosen' });
});
