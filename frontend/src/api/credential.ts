import { projectClient } from './client';
import type {
	CreateCredentialRequest,
	CreateCredentialResponse,
	CredentialSchemasResponse,
	CredentialView,
	UpdateCredentialRequest,
} from './types';

function view(raw: Omit<CredentialView, 'editable'> & { editable?: boolean }): CredentialView {
	return { ...raw, editable: raw.editable ?? true };
}

export const credentialApi = {
	list: async () => {
		const res = await projectClient.get<{ credentials: CredentialView[] }>('/credentials');
		return { credentials: res.credentials.map(view), total: res.credentials.length };
	},

	schemas: async (): Promise<CredentialSchemasResponse> => ({
		schemas: [
			{
				title: 'OpenAI Responses',
				type: 'object',
				properties: {
					type: { title: '类型', type: 'string', const: 'openai_credential' },
					name: { title: '名称', type: 'string' },
					base_url: { title: '接口地址', type: 'string' },
					api_key: { title: '密钥', type: 'string', writeOnly: true, format: 'password' },
				},
			},
		],
	}),

	create: (body: CreateCredentialRequest) =>
		projectClient.post<CreateCredentialResponse>('/credentials', body.data, undefined, {
			silent: true,
		}),

	update: async (credentialId: string, body: UpdateCredentialRequest) => {
		const res = await projectClient.patch<CredentialView>(
			`/credentials/${credentialId}`,
			body.data,
			undefined,
			{ silent: true },
		);
		return view(res);
	},

	delete: (credentialId: string) => projectClient.delete(`/credentials/${credentialId}`),
	secret: (credentialId: string) =>
		projectClient.get<{ api_key: string }>(`/credentials/${credentialId}/secret`),
};
