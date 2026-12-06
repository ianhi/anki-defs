import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { createHash } from 'node:crypto';
import { resolve } from 'path';

const androidApiToken = process.env.ANDROID_API_TOKEN;

// Content-Security-Policy, injected into the BUILT index.html only. Both
// backends serve that file, so one meta tag covers both. It is skipped in dev:
// the React-refresh preamble is an inline script and HMR needs a websocket.
// Inline <script> blocks in index.html are allowed by hash, not 'unsafe-inline'.
// style-src needs 'unsafe-inline' for the static style="" attributes in the HTML.
// img/media allow data: and blob: (photo previews, embedded audio).
function cspPlugin(): Plugin {
  return {
    name: 'anki-defs-csp',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(html) {
        const hashes = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(
          (m) => `'sha256-${createHash('sha256').update(m[1]).digest('base64')}'`
        );
        const policy = [
          "default-src 'self'",
          `script-src 'self' ${hashes.join(' ')}`,
          "style-src 'self' 'unsafe-inline'",
          "img-src 'self' data: blob:",
          "media-src 'self' data: blob:",
          "font-src 'self' data:",
          "connect-src 'self'",
          "worker-src 'self' blob:",
          "object-src 'none'",
          "base-uri 'self'",
          "form-action 'self'",
        ].join('; ');
        return html.replace(
          '<head>',
          `<head>\n    <meta http-equiv="Content-Security-Policy" content="${policy}" />`
        );
      },
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), cspPlugin()],
  resolve: {
    alias: {
      '@': resolve(__dirname, './src'),
    },
  },
  server: {
    port: 5173,
    // Security tradeoff: host: true exposes dev server on all interfaces
    // (needed for Tailscale access from phone). CORS on the API server restricts API access.
    // Against an Android device the proxy adds the API token, so anyone who can reach Vite
    // could use the phone's API: that mode listens on loopback only.
    host: androidApiToken ? '127.0.0.1' : true,
    allowedHosts: ['pop-os', '.ts.net'],
    hmr: {
      // Don't full-reload on HMR disconnect (e.g. mobile screen lock).
      // The client will reconnect when the tab resumes.
      timeout: 60000,
    },
    proxy: {
      '/api': {
        target: process.env.API_TARGET || 'http://localhost:3001',
        changeOrigin: true,
        // Send X-Forwarded-For so the API sees the real client, not the
        // proxy's loopback address (otherwise every LAN client is "local").
        xfwd: true,
        ...(androidApiToken
          ? {
              // Keep the token server-side and make the request same-origin for Android's guard.
              headers: {
                Authorization: `Bearer ${androidApiToken}`,
                Origin: 'http://127.0.0.1:28737',
              },
            }
          : {}),
      },
    },
  },
});
