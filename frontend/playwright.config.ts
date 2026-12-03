import { defineConfig } from '@playwright/test';

export default defineConfig({
	testDir: './e2e',
	timeout: 60_000,
	workers: 1,
	retries: 0,
	use: {
		baseURL: 'http://127.0.0.1:8610',
		trace: 'retain-on-failure',
	},
	webServer: {
		command: 'pnpm build && cd ../backend && uv run python tests/support/e2e_server.py',
		url: 'http://127.0.0.1:8611/control/services',
		reuseExistingServer: false,
		timeout: 120_000,
		stdout: 'ignore',
		stderr: 'pipe',
	},
});
