import { parse } from 'smol-toml';

export type SkipReason =
	| 'skill_invalid'
	| 'skill_duplicate'
	| 'mcp_duplicate'
	| 'mcp_disabled'
	| 'mcp_env_secret'
	| 'mcp_invalid'
	| 'too_large'
	| 'not_text'
	| 'reserved_path';

export interface ScanInput {
	path: string;
	file: File;
}

export interface ScannedSkill {
	dir: string;
	name: string;
	description: string;
	files: File[];
	paths: string[];
	checked: boolean;
	invalidReason?: 'no_skill_md' | 'no_name' | 'no_description';
}

export interface ScannedMcp {
	client: Record<string, unknown>;
	kind: 'http' | 'stdio';
	checked: boolean;
}

export interface ScannedReference {
	path: string;
	file: File;
	checked: boolean;
	looksLikeCredential: boolean;
}

export interface ScanResult {
	folderName: string;
	rules: { file: File; chars: number; checked: boolean } | null;
	skills: ScannedSkill[];
	mcps: ScannedMcp[];
	references: ScannedReference[];
	skipped: { kind: 'skill' | 'mcp' | 'file'; name: string; reason: SkipReason }[];
}

const EXCLUDED_SEGMENTS = new Set(['node_modules', '__pycache__']);
const RESERVED_TOP = new Set(['skills', 'sessions', 'data']);
const CREDENTIAL_WORDS = ['cookie', 'secret', 'token', 'credential', 'password'];
const CREDENTIAL_EXTENSIONS = ['.env', '.pem', '.key'];
const MAX_REFERENCE_BYTES = 2 * 1024 * 1024;

type ObjectRecord = Record<string, unknown>;

function isRecord(value: unknown): value is ObjectRecord {
	return typeof value === 'object' && value !== null && !Array.isArray(value);
}

async function strictText(file: File): Promise<string | null> {
	try {
		const buffer = await file.arrayBuffer();
		return new TextDecoder('utf-8', { fatal: true }).decode(buffer);
	} catch {
		return null;
	}
}

function baseName(path: string): string {
	return path.split('/').pop() ?? path;
}

function looksCredential(path: string): boolean {
	const lower = baseName(path).toLowerCase();
	return (
		CREDENTIAL_WORDS.some((word) => lower.includes(word)) ||
		CREDENTIAL_EXTENSIONS.some((extension) => lower.endsWith(extension))
	);
}

function frontmatter(markdown: string): ObjectRecord {
	const match = markdown.match(/^---\r?\n([\s\S]*?)\r?\n---/);
	if (!match) return {};
	const result: ObjectRecord = {};
	for (const line of match[1].split(/\r?\n/)) {
		const index = line.indexOf(':');
		if (index > 0) {
			result[line.slice(0, index).trim()] = line
				.slice(index + 1)
				.trim()
				.replace(/^(["'])(.*)\1$/, '$2');
		}
	}
	return result;
}

function mcpServers(config: unknown): ObjectRecord {
	if (!isRecord(config)) return {};
	const direct = config.mcp_servers;
	if (isRecord(direct)) return direct;
	const camel = config.mcpServers;
	if (isRecord(camel)) return camel;
	return {};
}

function stringArray(value: unknown): string[] {
	return Array.isArray(value)
		? value.filter((item): item is string => typeof item === 'string')
		: [];
}

function stringMap(value: unknown): Record<string, string> {
	if (!isRecord(value)) return {};
	const result: Record<string, string> = {};
	for (const [key, item] of Object.entries(value)) {
		if (typeof item === 'string') result[key] = item;
	}
	return result;
}

function convertMcp(name: string, value: unknown): ScannedMcp | { reason: SkipReason } {
	if (!isRecord(value)) return { reason: 'mcp_invalid' };
	if (value.enabled === false) return { reason: 'mcp_disabled' };
	if (typeof value.bearer_token_env_var === 'string' || isRecord(value.env_http_headers)) {
		return { reason: 'mcp_env_secret' };
	}
	if (typeof value.url === 'string') {
		return {
			kind: 'http',
			checked: true,
			client: {
				name,
				is_stateful: false,
				mcp_config: {
					type: 'http_mcp',
					url: value.url,
					headers: stringMap(value.http_headers),
				},
			},
		};
	}
	if (typeof value.command === 'string') {
		return {
			kind: 'stdio',
			checked: true,
			client: {
				name,
				is_stateful: true,
				mcp_config: {
					type: 'stdio_mcp',
					command: value.command,
					args: stringArray(value.args),
					env: stringMap(value.env),
				},
			},
		};
	}
	return { reason: 'mcp_invalid' };
}

export async function scanDirectory(folderName: string, inputs: ScanInput[]): Promise<ScanResult> {
	const result: ScanResult = {
		folderName,
		rules: null,
		skills: [],
		mcps: [],
		references: [],
		skipped: [],
	};
	const skillInputs = new Map<string, ScanInput[]>();
	let configInput: ScanInput | null = null;
	const referenceCandidates: ScanInput[] = [];

	for (const input of inputs) {
		const path = input.path.replace(/^\/+/, '');
		const parts = path.split('/');
		if (path === 'AGENTS.md') {
			const text = await strictText(input.file);
			if (text !== null)
				result.rules = { file: input.file, chars: [...text].length, checked: true };
			continue;
		}
		if (parts[0] === '.agents' && parts[1] === 'skills' && parts.length > 3) {
			const dir = parts[2];
			const list = skillInputs.get(dir) ?? [];
			list.push({ ...input, path });
			skillInputs.set(dir, list);
			continue;
		}
		if (path === '.codex/config.toml') {
			configInput = input;
			continue;
		}
		if (
			parts.some((part) => part.startsWith('.') || EXCLUDED_SEGMENTS.has(part)) ||
			!parts[parts.length - 1]
		) {
			continue;
		}
		if (RESERVED_TOP.has(parts[0])) {
			result.skipped.push({ kind: 'file', name: path, reason: 'reserved_path' });
			continue;
		}
		if (input.file.size > MAX_REFERENCE_BYTES) {
			result.skipped.push({ kind: 'file', name: path, reason: 'too_large' });
			continue;
		}
		referenceCandidates.push({ ...input, path });
	}

	for (const input of referenceCandidates) {
		const text = await strictText(input.file);
		if (text === null) {
			result.skipped.push({ kind: 'file', name: input.path, reason: 'not_text' });
			continue;
		}
		const credential = looksCredential(input.path);
		result.references.push({
			path: input.path,
			file: input.file,
			checked: input.path.toLowerCase().endsWith('.md') && !credential,
			looksLikeCredential: credential,
		});
	}

	const seenSkillNames = new Set<string>();
	for (const [dir, files] of [...skillInputs.entries()].sort()) {
		const skillFile = files.find((input) => input.path === `.agents/skills/${dir}/SKILL.md`);
		let skill: ScannedSkill;
		if (!skillFile) {
			skill = {
				dir,
				name: '',
				description: '',
				files: files.map((input) => input.file),
				paths: files.map((input) => input.path),
				checked: false,
				invalidReason: 'no_skill_md',
			};
		} else {
			const text = await strictText(skillFile.file);
			const metadata = text === null ? {} : frontmatter(text);
			const name = typeof metadata.name === 'string' ? metadata.name : '';
			const description =
				typeof metadata.description === 'string' ? metadata.description : '';
			skill = {
				dir,
				name,
				description,
				files: files.map((input) => input.file),
				paths: files.map((input) => input.path),
				checked: Boolean(name && description),
				invalidReason: !name ? 'no_name' : !description ? 'no_description' : undefined,
			};
		}
		if (skill.invalidReason) {
			result.skipped.push({ kind: 'skill', name: dir, reason: 'skill_invalid' });
		} else if (seenSkillNames.has(skill.name)) {
			skill.checked = false;
			result.skipped.push({ kind: 'skill', name: skill.name, reason: 'skill_duplicate' });
		} else {
			seenSkillNames.add(skill.name);
		}
		result.skills.push(skill);
	}

	if (configInput) {
		const text = await strictText(configInput.file);
		try {
			const parsed = text === null ? {} : parse(text);
			const seen = new Set<string>();
			for (const [name, value] of Object.entries(mcpServers(parsed))) {
				const converted = convertMcp(name, value);
				if ('reason' in converted) {
					result.skipped.push({ kind: 'mcp', name, reason: converted.reason });
				} else if (seen.has(name)) {
					result.skipped.push({ kind: 'mcp', name, reason: 'mcp_duplicate' });
				} else {
					seen.add(name);
					result.mcps.push(converted);
				}
			}
		} catch {
			result.skipped.push({ kind: 'mcp', name: '.codex/config.toml', reason: 'mcp_invalid' });
		}
	}
	return result;
}
