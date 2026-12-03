import { toast } from 'sonner';

export interface ApiScope {
	readonly baseUrl: string;
	readonly userId: string;
}

export class ApiError extends Error {
	readonly status: number;
	readonly detail: string;
	readonly code?: string;

	constructor(status: number, detail: string, code?: string) {
		super(detail);
		this.name = 'ApiError';
		this.status = status;
		this.detail = detail;
		this.code = code;
	}
}

interface RequestOptions {
	method?: string;
	body?: unknown;
	params?: Record<string, string>;
	silent?: boolean;
	signal?: AbortSignal;
	baseUrl?: string;
	userId?: string;
	timeoutMs?: number;
}

export type ApiRequestOptions = Pick<
	RequestOptions,
	'baseUrl' | 'userId' | 'silent' | 'signal' | 'timeoutMs'
>;

export const TIMEOUT_STATUS = 408;
const AS_BASE = window.location.origin + '/api/as';
const PROJECT_BASE = window.location.origin + '/api';

export const getBaseUrl = () => AS_BASE;
export const getUserId = () => '';

async function extractErrorDetail(res: Response): Promise<{ detail: string; code?: string }> {
	const text = await res.text();
	try {
		const json = JSON.parse(text) as { detail?: unknown };
		if (typeof json.detail === 'string') return { detail: json.detail };
		if (json.detail && typeof json.detail === 'object') {
			const detail = json.detail as { message?: unknown; code?: unknown };
			return {
				detail:
					typeof detail.message === 'string'
						? detail.message
						: JSON.stringify(json.detail),
				code: typeof detail.code === 'string' ? detail.code : undefined,
			};
		}
		if (json.detail !== undefined) return { detail: JSON.stringify(json.detail) };
	} catch {
		// not JSON
	}
	return { detail: text || res.statusText };
}

function queryString(params?: Record<string, string>): string {
	if (!params) return '';
	const search = new URLSearchParams(params);
	const text = search.toString();
	return text ? `?${text}` : '';
}

async function streamRequest(
	base: string,
	path: string,
	options: RequestOptions = {},
): Promise<Response> {
	const { method = 'GET', body, params, signal, silent = false, timeoutMs } = options;
	const deadline = timeoutMs ? AbortSignal.timeout(timeoutMs) : undefined;
	const combined =
		deadline && signal ? AbortSignal.any([signal, deadline]) : (deadline ?? signal);
	let res: Response;
	try {
		const isFormData = body instanceof FormData;
		res = await fetch(base + path + queryString(params), {
			method,
			headers:
				body !== undefined && !isFormData
					? { 'Content-Type': 'application/json' }
					: undefined,
			body: isFormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
			credentials: 'same-origin',
			signal: combined,
		});
	} catch (e) {
		if (e instanceof DOMException && e.name === 'AbortError') throw e;
		const timedOut = e instanceof DOMException && e.name === 'TimeoutError';
		const error = timedOut
			? new ApiError(TIMEOUT_STATUS, 'The server took too long to respond.')
			: new ApiError(
					0,
					'Cannot reach the server. Check the server address and your network.',
				);
		if (!silent) toast.error(error.detail);
		throw error;
	}
	if (!res.ok) {
		const { detail, code } = await extractErrorDetail(res);
		if (res.status === 401 && path !== '/auth/login') {
			window.dispatchEvent(new CustomEvent('aiw-unauthorized'));
		}
		const error = new ApiError(res.status, detail, code);
		if (!silent) toast.error(detail);
		throw error;
	}
	return res;
}

async function request<T>(base: string, path: string, options: RequestOptions = {}): Promise<T> {
	const res = await streamRequest(base, path, options);
	if (res.status === 204) return undefined as T;
	return res.json() as Promise<T>;
}

function methods(base: string) {
	return {
		get: <T>(path: string, params?: Record<string, string>, options?: ApiRequestOptions) =>
			request<T>(base, path, { method: 'GET', params, ...options }),
		post: <T>(
			path: string,
			body?: unknown,
			params?: Record<string, string>,
			options?: ApiRequestOptions,
		) => request<T>(base, path, { method: 'POST', body, params, ...options }),
		patch: <T>(
			path: string,
			body?: unknown,
			params?: Record<string, string>,
			options?: { silent?: boolean },
		) => request<T>(base, path, { method: 'PATCH', body, params, silent: options?.silent }),
		put: <T>(path: string, body?: unknown, options?: ApiRequestOptions) =>
			request<T>(base, path, { method: 'PUT', body, ...options }),
		upload: <T>(path: string, body: FormData, options?: ApiRequestOptions) =>
			request<T>(base, path, { method: 'POST', body, ...options }),
		delete: <T = void>(
			path: string,
			params?: Record<string, string>,
			options?: ApiRequestOptions,
		) => request<T>(base, path, { method: 'DELETE', params, ...options }),
		stream: (path: string, options?: RequestOptions) => streamRequest(base, path, options),
	};
}

export const client = methods(AS_BASE);
export const projectClient = methods(PROJECT_BASE);
