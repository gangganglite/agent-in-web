/// <reference types="vitest/config" />
import path from 'path';

import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import svgr from 'vite-plugin-svgr';

// 开发时 /api 的转发目标。`make dev` 会把它设成自己启动的后端端口，
// 单独跑 `pnpm dev` 时默认是 3000。
const apiTarget = process.env.AIW_API_TARGET ?? 'http://localhost:3000';

export default defineConfig({
	test: {
		include: ['src/**/*.test.ts', 'src/**/*.test.tsx'],
	},
	plugins: [react(), tailwindcss(), svgr()],
	server: {
		proxy: {
			'/api': apiTarget,
		},
	},
	resolve: {
		alias: {
			'@': path.resolve(__dirname, './src'),
		},
	},
	optimizeDeps: {
		include: ['mime-types'],
	},
});
