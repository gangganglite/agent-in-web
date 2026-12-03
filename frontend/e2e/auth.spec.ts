import { createUser, expect, login, PASSWORD, shot, test } from './helpers';

test('AC-01/AC-24 未登录拦截、中文登录页与单地址登录', async ({ page, request }) => {
	await createUser('e2e-auth');
	for (const path of ['/chat', '/credential']) {
		await page.goto(path);
		await expect(page.getByRole('button', { name: '登录' })).toBeVisible();
	}
	await expect(page.getByText('连接到服务器')).toHaveCount(0);
	await expect(page.getByText(/注册|Sign up/)).toHaveCount(0);
	expect((await request.get('/api/as/agent/')).status()).toBe(401);
	expect((await request.get('/api/as/sessions/x/stream?agent_id=x')).status()).toBe(401);
	expect((await request.post('/api/agents/import')).status()).toBe(401);
	expect((await request.post('/api/agents/x/skills/upload')).status()).toBe(401);
	await shot(page, 'login-page');
	await login(page, 'e2e-auth');
	await expect(page).toHaveURL(/\/chat/);
	await page.getByRole('button', { name: '凭证', exact: true }).click();
	await expect(page).toHaveURL(/\/credential/);
	await expect(page.getByRole('button', { name: 'OpenAI Responses' })).toBeVisible();
	expect((await page.request.get('/api/as/agent/')).status()).toBe(200);
});

test('AC-02 登录失败、锁定与到期解锁', async ({ page }) => {
	await createUser('e2e-lock');
	await page.goto('/chat');
	await page.getByLabel('用户名').fill('no-such-user');
	await page.getByLabel('密码').fill('whatever-123');
	await page.getByRole('button', { name: '登录' }).click();
	await expect(page.getByRole('alert')).toHaveText('用户名或密码错误');
	for (let i = 0; i < 5; i += 1) {
		await page.getByLabel('用户名').fill('e2e-lock');
		await page.getByLabel('密码').fill('wrong-password');
		await page.getByRole('button', { name: '登录' }).click();
		await expect(page.getByRole('alert')).toHaveText('用户名或密码错误');
		await expect(page.getByLabel('密码')).toHaveValue('');
		await expect(page.getByLabel('密码')).toBeFocused();
	}
	await expect(page.getByLabel('用户名')).toHaveValue('e2e-lock');
	await page.getByLabel('密码').fill(PASSWORD);
	await page.getByRole('button', { name: '登录' }).click();
	const alert = page.getByRole('alert');
	await expect(alert).toHaveText(/^登录失败次数过多，请 \d+ 分钟后再试$/);
	const minutes = Number(((await alert.textContent()) ?? '').match(/请 (\d+) 分钟/)?.[1] ?? 99);
	expect(minutes).toBeGreaterThanOrEqual(1);
	expect(minutes).toBeLessThanOrEqual(15);
	await shot(page, 'login-locked');
	await fetch('http://127.0.0.1:8611/control/expire-lock', { method: 'POST' });
	await login(page, 'e2e-lock');
});

test('AC-03 登录保持、Cookie 不可读与退出', async ({ page, context }) => {
	await createUser('e2e-session');
	await login(page, 'e2e-session');
	const cookie = (await context.cookies()).find((item) => item.name === 'aiw_session');
	expect(cookie?.httpOnly).toBe(true);
	expect(cookie?.sameSite).toBe('Lax');
	expect(Math.round(cookie!.expires - Date.now() / 1000)).toBeGreaterThan(6.9 * 24 * 3600);
	expect(await page.evaluate(() => document.cookie)).not.toContain('aiw_session');
	await page.reload();
	await expect(page.getByRole('button', { name: '创建智能体' })).toBeVisible();
	await page.getByRole('button', { name: '退出登录' }).click();
	await expect(page.getByRole('button', { name: '登录' })).toBeVisible();
	await page.goto('/chat');
	await expect(page.getByRole('button', { name: '登录' })).toBeVisible();
	const stale = await page.request.get('/api/as/agent/', {
		headers: { Cookie: `aiw_session=${cookie!.value}` },
	});
	expect(stale.status()).toBe(401);
});

test('AC-21 裁剪入口不存在且旧地址回到对话页', async ({ page }) => {
	await createUser('e2e-routes');
	await login(page, 'e2e-routes');
	const nav = await page.getByRole('list').getByRole('button').all();
	const labels = await Promise.all(nav.map((button) => button.getAttribute('aria-label')));
	expect(labels.filter(Boolean).sort()).toEqual(
		['Switch to English', '凭证', '对话', '退出登录'].sort(),
	);
	for (const text of ['定时任务', '渠道', '知识库', '语音', '市场', '权限', '团队']) {
		await expect(page.getByText(text)).toHaveCount(0);
	}
	await page.getByRole('button', { name: '面板' }).click();
	await expect(page.getByRole('menuitemcheckbox')).toHaveText([
		'后台工具',
		'计划',
		'MCP',
		'技能',
		'文件',
	]);
	await page.keyboard.press('Escape');
	for (const path of [
		'/schedule',
		'/channel',
		'/knowledge',
		'/voice-profile',
		'/mcp',
		'/skill',
		'/setup',
	]) {
		await page.goto(path);
		await expect(page).toHaveURL(/\/chat/);
		await expect(page.getByRole('button', { name: '创建智能体' })).toBeVisible();
	}
	for (const path of [
		'/api/as/schedule/',
		'/api/as/channels/',
		'/api/as/knowledge_bases/',
		'/api/as/mcp',
		'/api/as/skill',
		'/api/as/credential/',
	]) {
		expect((await page.request.get(path)).status()).toBe(404);
	}
});

test('AC-24 中文默认与英文切换', async ({ page }) => {
	await createUser('e2e-lang');
	await login(page, 'e2e-lang');
	await expect(page.locator('html')).toContainText('我们从哪儿开始？');
	await page.getByRole('button', { name: 'Switch to English' }).click();
	await expect(page.getByRole('button', { name: 'Chat', exact: true })).toBeVisible();
	await page.getByRole('button', { name: '切换为中文' }).click();
	await expect(page.getByRole('button', { name: '对话', exact: true })).toBeVisible();
});
