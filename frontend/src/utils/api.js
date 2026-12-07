import axios from 'axios';

const RAW_API_BASE = import.meta.env.VITE_API_BASE_URL || '/api';
const API_BASE_URL = RAW_API_BASE.replace(/\/+$/, '');
const BACKEND_ORIGIN = (import.meta.env.VITE_BACKEND_ORIGIN || '').replace(/\/+$/, '');

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 65000,
});

// Add a request interceptor to add the auth token
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

export function resolveAssetUrl(assetPath) {
  if (!assetPath || assetPath.startsWith('inline://')) return '';
  if (/^(https?:|data:image\/)/i.test(assetPath)) {
    return assetPath;
  }
  const normalized = assetPath.startsWith('/') ? assetPath : `/${assetPath}`;
  return BACKEND_ORIGIN ? `${BACKEND_ORIGIN}${normalized}` : normalized;
}

export default api;
