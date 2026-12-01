import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import basicSsl from '@vitejs/plugin-basic-ssl';

// https://vite.dev/config/
export default defineConfig(() => {
  const plugins = [react()];

  if (process.env.HTTPS === 'true') {
    plugins.push(basicSsl());
  }

  const devApiTarget = process.env.VITE_DEV_API_TARGET || 'http://127.0.0.1:8000';

  return {
    plugins,
    server: {
      proxy: {
        '/api': {
          target: devApiTarget,
          changeOrigin: true,
        },
        '/uploads': {
          target: process.env.VITE_DEV_BACKEND_TARGET || 'http://127.0.0.1:5000',
          changeOrigin: true,
        },
      },
    },
  };
});
