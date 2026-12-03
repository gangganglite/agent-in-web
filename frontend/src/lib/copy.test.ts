import { describe, expect, it } from 'vitest';

import zh from '@/i18n/locales/zh.json';

const prd: Record<string, string> = {
	c01: '用户名或密码错误',
	c02: '登录失败次数过多，请 {{minutes}} 分钟后再试',
	c03: '暂时无法登录，请稍后重试',
	c04: '已有同名的智能体，请换一个名称',
	c05: '这个文件夹里没有找到 AGENTS.md、技能或 MCP 配置。请确认选择的是运营目录的根目录。',
	c06: '无法添加：{{reason}}',
	c07: '已有名为“{{name}}”的技能。替换后，旧技能的全部文件会被删除。',
	c08: '已有名为“{{name}}”的 MCP，请先删除或改名',
	c09: '删除“{{name}}”后，它的规则、技能、MCP、会话和工作目录里的文件都会被删除，无法恢复。',
	c10: '已创建智能体“{{name}}”：规则 {{rules}}，技能 {{skills}} 个，MCP {{mcps}} 个，参考文件 {{references}} 个。',
	c11: '导入没有完成，未创建智能体。{{reason}}',
	c12: '智能体在每个会话里都会遵守这里的内容。修改后从下一条消息起生效。',
	c13: '未勾选的内容不会上传。',
	c15: '这个文件不是文本，或超过 2 MiB，不能在这里查看。',
};

describe('PRD copy', () => {
	it('matches C-01 through C-15 exactly', () => {
		const copy = zh.copy as Record<string, unknown>;
		for (const [key, text] of Object.entries(prd)) expect(copy[key]).toBe(text);
		expect((copy.c14 as Record<string, string>).show).toBe('显示密钥');
		expect((copy.c14 as Record<string, string>).hide).toBe('隐藏密钥');
	});
});
