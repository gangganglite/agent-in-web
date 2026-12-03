import { describe, expect, it } from 'vitest';

import { scanDirectory, type ScanInput } from './importScan';

function input(path: string, content: string | Uint8Array): ScanInput {
	const data = typeof content === 'string' ? content : content;
	return { path, file: new File([data as BlobPart], path.split('/').pop() ?? path) };
}

function unreadable(path: string): ScanInput {
	const file = new File(['secret'], 'x');
	file.arrayBuffer = () => Promise.reject(new Error('must not read'));
	return { path, file };
}

function skill(dir: string, name = dir, description = '描述'): ScanInput {
	return input(
		`.agents/skills/${dir}/SKILL.md`,
		`---\nname: ${name}\ndescription: ${description}\n---\nbody`,
	);
}

describe('scanDirectory', () => {
	it('recognizes root rules, skills, references and character count', async () => {
		const result = await scanDirectory('ops', [
			input('AGENTS.md', '规𐀀'),
			skill('one'),
			input('.agents/skills/one/.hidden', 'hidden'),
			input('.agents/skills/one/big.bin', new Uint8Array(3 * 1024 * 1024)),
			input('work_rule/a.md', 'a'),
			input('notes.txt', 'n'),
		]);
		expect(result.rules?.chars).toBe(2);
		expect(result.skills[0].files).toHaveLength(3);
		expect(result.references.map((item) => [item.path, item.checked])).toEqual([
			['work_rule/a.md', true],
			['notes.txt', false],
		]);
	});

	it('does not treat nested AGENTS.md as rules', async () => {
		const result = await scanDirectory('ops', [input('docs/AGENTS.md', 'nested')]);
		expect(result.rules).toBeNull();
		expect(result.references).toHaveLength(1);
	});

	it('drops hidden and dependency paths without reading them', async () => {
		const result = await scanDirectory('ops', [
			unreadable('.venv/lib/x.py'),
			unreadable('node_modules/pkg/x.js'),
			unreadable('__pycache__/x.pyc'),
			unreadable('normal/.hidden/x'),
		]);
		expect(result.references).toEqual([]);
		expect(result.skipped).toEqual([]);
	});

	it('marks reserved top-level paths', async () => {
		const result = await scanDirectory('ops', [
			input('skills/x.md', 'x'),
			input('sessions/x', 'x'),
			input('data/x', 'x'),
		]);
		expect(result.skipped.map((item) => item.reason)).toEqual([
			'reserved_path',
			'reserved_path',
			'reserved_path',
		]);
	});

	it('skips large and non-text references', async () => {
		const large = new Uint8Array(2 * 1024 * 1024 + 1);
		const result = await scanDirectory('ops', [
			input('large.txt', large),
			input('bad.txt', new Uint8Array([255, 0, 1])),
		]);
		expect(result.skipped.map((item) => item.reason)).toEqual(['too_large', 'not_text']);
	});

	it('marks credential words and extensions and unchecks them', async () => {
		const names = [
			'cookie.json',
			'secret.txt',
			'token.txt',
			'credential.txt',
			'password.txt',
			'a.env',
			'a.pem',
			'a.key',
		];
		const result = await scanDirectory(
			'ops',
			names.map((name) => input(name, 'x')),
		);
		expect(result.references.every((item) => item.looksLikeCredential && !item.checked)).toBe(
			true,
		);
	});

	it('converts http and stdio MCP entries', async () => {
		const config = `
[mcp_servers.remote]
url = "http://localhost:1/mcp"
[mcp_servers.remote.http_headers]
Authorization = "Bearer fake"
[mcp_servers.local]
command = "npx"
args = ["server"]
[mcp_servers.local.env]
TOKEN = "fake"
`;
		const result = await scanDirectory('ops', [input('.codex/config.toml', config)]);
		expect(result.mcps).toHaveLength(2);
		expect(result.mcps[0].kind).toBe('http');
		expect(result.mcps[1].kind).toBe('stdio');
		expect(result.mcps[1].client.is_stateful).toBe(true);
	});

	it('skips disabled, env-secret and invalid MCP entries', async () => {
		const config = `
[mcp_servers.off]
enabled = false
command = "x"
[mcp_servers.envsec]
url = "http://x"
bearer_token_env_var = "TOKEN"
[mcp_servers.envhead]
url = "http://x"
[mcp_servers.envhead.env_http_headers]
A = "B"
[mcp_servers.bad]
startup_timeout_sec = 5
`;
		const result = await scanDirectory('ops', [input('.codex/config.toml', config)]);
		expect(result.skipped.map((item) => item.reason)).toEqual([
			'mcp_disabled',
			'mcp_env_secret',
			'mcp_env_secret',
			'mcp_invalid',
		]);
	});

	it('marks invalid and duplicate skills', async () => {
		const result = await scanDirectory('ops', [
			input('.agents/skills/missing/ref.txt', 'x'),
			input('.agents/skills/noname/SKILL.md', '---\ndescription: d\n---\n'),
			input('.agents/skills/nodesc/SKILL.md', '---\nname: nodesc\n---\n'),
			skill('dup-a', 'same'),
			skill('dup-b', 'same'),
		]);
		expect(result.skills.filter((item) => item.invalidReason)).toHaveLength(3);
		expect(result.skipped.map((item) => item.reason)).toContain('skill_duplicate');
	});
});
