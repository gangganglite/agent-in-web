import { describe, expect, it } from 'vitest';

import { defaultLevels, modelDraft, serializeCatalog } from './modelCatalogDraft';

describe('catalog token limits', () => {
	it.each(['1.5M', '0', '-1', '1e6', '9007199254740992', '9007199254741k'])(
		'rejects %s before submission',
		(context_size) => {
			const row = { ...modelDraft(), id: 'model', context_size };
			expect(serializeCatalog([row])).toEqual({
				error: { uid: row.uid, field: 'context_size', message: 'invalidTokens' },
			});
		},
	);
	it('checks output against the normalized context limit', () => {
		const row = { ...modelDraft(), id: 'model', context_size: '1k', output_size: '1001' };
		expect(serializeCatalog([row])).toMatchObject({
			error: { field: 'output_size', message: 'outputExceeds' },
		});
	});
	it('submits the displayed token defaults when both fields are empty', () => {
		const row = { ...modelDraft(), id: 'model', levels: defaultLevels() };
		expect(serializeCatalog([row])).toMatchObject({
			models: [{ context_size: 1_000_000, output_size: 128_000, reasoning_levels: null }],
		});
	});
	it.each([
		['  ', '16K', 1_000_000, 16_000],
		['2M', '', 2_000_000, 128_000],
	] as const)(
		'defaults only the blank limit (%s, %s)',
		(context, output, context_size, output_size) => {
			const row = {
				...modelDraft(),
				id: 'model',
				context_size: context,
				output_size: output,
			};
			expect(serializeCatalog([row])).toMatchObject({
				models: [{ context_size, output_size }],
			});
		},
	);
	it.each([
		['64K', ''],
		['', '2M'],
	])('validates the effective limits (%s, %s)', (context_size, output_size) => {
		const row = { ...modelDraft(), id: 'model', context_size, output_size };
		expect(serializeCatalog([row])).toMatchObject({
			error: { field: 'output_size', message: 'outputExceeds' },
		});
	});
});

describe('reasoning mappings', () => {
	it.each([
		['key', 'duplicateKey'],
		['api_value', 'duplicateValue'],
	] as const)('rejects duplicate %s after trimming', (field, message) => {
		const levels = defaultLevels();
		levels[2][field] = ' low ';
		const row = { ...modelDraft(), id: 'model', reasoning: true, levels };
		expect(serializeCatalog([row])).toMatchObject({ error: { uid: row.uid, message } });
	});
});
