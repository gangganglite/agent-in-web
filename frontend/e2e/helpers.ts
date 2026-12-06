import { expect, test as base, type Page } from '@playwright/test';

export const CONTROL = 'http://127.0.0.1:8611';
export const PASSWORD = 'password123';

export interface Services {
	model_url: string;
	mcp_url: string;
	mcp_secret: string;
	data_dir: string;
}

interface ApiWatch {
	/** Whitelist an expected `STATUS METHOD /api/path` line for this test. */
	allow: (pattern: RegExp) => void;
}

/**
 * Every test fails if the page receives a 404 or 5xx from `/api/` that it
 * did not explicitly expect — proof that the upstream interface makes no
 * leftover calls to endpoints the allowlist blocks.
 */
export const test = base.extend<{ apiWatch: ApiWatch }>({
	apiWatch: [
		async ({ page }, use) => {
			const bad: string[] = [];
			const allowed: RegExp[] = [];
			page.on('response', (response) => {
				const url = new URL(response.url());
				if (!url.pathname.startsWith('/api/')) return;
				if (response.status() === 404 || response.status() >= 500) {
					bad.push(`${response.status()} ${response.request().method()} ${url.pathname}`);
				}
			});
			page.on('pageerror', (error) => bad.push(`pageerror ${error.message}`));
			await use({ allow: (pattern) => allowed.push(pattern) });
			expect(bad.filter((line) => !allowed.some((pattern) => pattern.test(line)))).toEqual(
				[],
			);
		},
		{ auto: true },
	],
});

export { expect };

export async function services(): Promise<Services> {
	const res = await fetch(`${CONTROL}/control/services`);
	return (await res.json()) as Services;
}

export async function createUser(username: string, password = PASSWORD) {
	const res = await fetch(`${CONTROL}/control/users`, {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ username, password }),
	});
	expect(res.ok).toBeTruthy();
}

export async function login(page: Page, username: string, password = PASSWORD) {
	await page.goto('/chat');
	await page.getByLabel('用户名').fill(username);
	await page.getByLabel('密码').fill(password);
	await page.getByRole('button', { name: '登录' }).click();
	await expect(page.getByRole('button', { name: '创建智能体' })).toBeVisible();
}

export async function shot(page: Page, name: string) {
	await page.screenshot({ path: `../.run/e2e-screens/${name}.png` });
}

export async function scriptModel(turns: unknown) {
	await fetch(`${CONTROL}/control/reset-model`, { method: 'POST' });
	const res = await fetch(`${CONTROL}/control/model-script`, {
		method: 'PUT',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ turns }),
	});
	expect(res.ok).toBeTruthy();
}

export async function modelRequests(): Promise<unknown[]> {
	const res = await fetch(`${CONTROL}/control/model-requests`);
	const body = (await res.json()) as { requests: unknown[] };
	return body.requests;
}

export async function addCredential(
	page: Page,
	name: string,
	baseUrl: string,
	key: string,
	model: string | null = 'my-custom-model',
) {
	await page.getByRole('button', { name: '凭证', exact: true }).click();
	await page.getByRole('button', { name: 'OpenAI Responses' }).click();
	const dialog = page.getByRole('dialog');
	await dialog.getByLabel('名称').fill(name);
	await dialog.getByLabel('接口地址').fill(baseUrl);
	await dialog.getByLabel('密钥').fill(key);
	if (model) {
		await dialog.getByRole('button', { name: '添加模型' }).click();
		await dialog.getByLabel('模型 ID').fill(model);
	}
	await dialog.getByRole('button', { name: '创建' }).click();
	await expect(dialog).toBeHidden();
	await expect(page.getByRole('button', { name, exact: true })).toBeVisible();
}

export async function createAgent(page: Page, name: string, rules: string) {
	await page.getByRole('button', { name: '对话', exact: true }).click();
	await page.getByRole('button', { name: '创建智能体' }).click();
	const dialog = page.getByRole('dialog');
	await dialog.getByRole('textbox', { name: /^名称/ }).fill(name);
	await dialog.getByRole('textbox', { name: '规则' }).fill(rules);
	await dialog.getByRole('button', { name: '创建', exact: true }).click();
	await expect(dialog).toBeHidden();
	await selectAgent(page, name);
}

export async function selectAgent(page: Page, name: string) {
	const picker = page.getByTestId('agent-select');
	if ((await picker.textContent())?.trim() !== name) {
		await picker.click();
		await page.getByRole('menuitem', { name, exact: true }).click();
	}
	await expect(picker).toHaveText(name);
}

export async function agentIdByName(page: Page, name: string): Promise<string> {
	const res = await page.request.get('/api/as/agent/');
	const body = (await res.json()) as { agents: { id: string; data: { name: string } }[] };
	const agent = body.agents.find((item) => item.data.name === name);
	expect(agent).toBeTruthy();
	return agent!.id;
}

export function input(page: Page) {
	return page.getByPlaceholder('输入消息...');
}

export async function newSession(page: Page) {
	const before = page.url();
	await page.getByRole('button', { name: '新会话' }).click();
	await expect(page).not.toHaveURL(before);
	await expect(input(page)).toBeEnabled();
}

export async function send(page: Page, text: string) {
	await input(page).fill(text);
	await input(page).press('Enter');
}

export function messages(page: Page) {
	return page.getByRole('log');
}

export async function openPanel(page: Page, name: 'MCP' | '技能' | '文件' | '后台工具' | '计划') {
	await page.getByRole('button', { name: '面板' }).click();
	const item = page.getByRole('menuitemcheckbox', { name, exact: true });
	if ((await item.getAttribute('aria-checked')) !== 'true') await item.click();
	await page.keyboard.press('Escape');
}

export async function addMcp(page: Page, config: unknown) {
	await page.getByRole('button', { name: '添加 MCP' }).click();
	const dialog = page.getByRole('dialog');
	await dialog.getByRole('textbox').first().fill(JSON.stringify(config));
	await dialog.getByRole('button', { name: '添加', exact: true }).click();
	return dialog;
}
