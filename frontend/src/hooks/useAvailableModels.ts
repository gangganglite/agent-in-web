import { useQuery } from '@tanstack/react-query';

import { credentialApi, type CatalogModel, type ChatModelConfig, type CredentialView } from '@/api';

export const AVAILABLE_MODELS_KEY = ['available-models'];

export function modelConfig(credential: CredentialView, model: CatalogModel): ChatModelConfig {
	return {
		type: String(credential.data.type),
		credential_id: credential.id,
		model: model.id,
		model_class: 'openai_response',
		parameters: {},
	};
}

export function lookupModel(credentials: CredentialView[], config?: ChatModelConfig | null) {
	if (!config || config.model_class !== 'openai_response') return undefined;
	return credentials
		.find((c) => c.id === config.credential_id)
		?.data.models.find((m) => m.id === config.model);
}

export function hasValidLevel(model: CatalogModel, config: ChatModelConfig) {
	const level = config.parameters?.level;
	return level == null || Boolean(model.reasoning_levels?.some((item) => item.key === level));
}

export function firstModel(credentials: CredentialView[]) {
	const credential = credentials.find((c) => c.data.models.length);
	return credential ? modelConfig(credential, credential.data.models[0]) : null;
}

const empty: CredentialView[] = [];
export function useAvailableModels() {
	const { data, isPending, isFetching, error, refetch } = useQuery({
		queryKey: AVAILABLE_MODELS_KEY,
		queryFn: credentialApi.list,
		staleTime: 0,
		refetchOnWindowFocus: true,
	});
	return {
		credentials: data?.credentials ?? empty,
		loading: isPending,
		refreshing: isFetching,
		error,
		refetch,
	};
}
