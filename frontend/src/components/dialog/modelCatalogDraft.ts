import type { CatalogModel, ReasoningLevel } from '@/api';

export const DEFAULT_TOKEN_LIMITS = {
	context_size: '1M',
	output_size: '128K',
} as const;

let nextId = 0;

export function levelDraft(key = '', api_value = '') {
	return { uid: ++nextId, key, api_value };
}

export function modelDraft(model?: CatalogModel) {
	return {
		uid: ++nextId,
		id: model?.id ?? '',
		originalId: model?.id,
		label: model?.label ?? '',
		context_size: model?.context_size?.toString() ?? '',
		output_size: model?.output_size?.toString() ?? '',
		image_input: model?.image_input ?? false,
		expanded: false,
		reasoning: Boolean(model?.reasoning_levels),
		levels:
			model?.reasoning_levels?.map(({ key, api_value }) => levelDraft(key, api_value)) ?? [],
	};
}

export type ModelDraft = ReturnType<typeof modelDraft>;

export function defaultLevels() {
	return ['off', 'low', 'medium', 'high'].map((key) =>
		levelDraft(key, key === 'off' ? 'none' : key),
	);
}

function tokens(input: string, fallback: string) {
	const trimmed = input.trim() || fallback;
	const match = /^(\d+)([km]?)$/i.exec(trimmed);
	if (!match) return NaN;
	const unit = match[2].toUpperCase();
	const count = Number(match[1]) * (unit === 'K' ? 1000 : unit === 'M' ? 1000000 : 1);
	return Number.isSafeInteger(count) && count > 0 ? count : NaN;
}

export function serializeCatalog(rows: ModelDraft[]) {
	const models: CatalogModel[] = [];
	const ids = new Set<string>();
	for (const row of rows) {
		const invalid = (field: string, message: string) =>
			({ error: { uid: row.uid, field, message } }) as const;
		const id = row.id.trim();
		if (!id) return invalid('id', 'required');
		if (ids.has(id)) return invalid('id', 'duplicateId');
		ids.add(id);
		const context_size = tokens(row.context_size, DEFAULT_TOKEN_LIMITS.context_size);
		const output_size = tokens(row.output_size, DEFAULT_TOKEN_LIMITS.output_size);
		if (Number.isNaN(context_size)) return invalid('context_size', 'invalidTokens');
		if (Number.isNaN(output_size)) return invalid('output_size', 'invalidTokens');
		if (output_size > context_size) return invalid('output_size', 'outputExceeds');
		const levels: ReasoningLevel[] = [];
		if (row.reasoning) {
			for (const level of row.levels) {
				const key = level.key.trim();
				const api_value = level.api_value.trim();
				if (!key || levels.some((l) => l.key === key))
					return invalid('key-' + level.uid, key ? 'duplicateKey' : 'required');
				if (!api_value || levels.some((l) => l.api_value === api_value))
					return invalid('api-' + level.uid, api_value ? 'duplicateValue' : 'required');
				levels.push({ key, api_value });
			}
		}
		models.push({
			id,
			label: row.label.trim() || null,
			context_size,
			output_size,
			image_input: row.image_input,
			reasoning_levels: row.reasoning ? levels : null,
		});
	}
	return { models } as const;
}
