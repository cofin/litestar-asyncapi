import { defineConfig } from '@playwright/test';
const port = process.env.PORT || '8917';
export default defineConfig({
  testDir: 'tools/frontend/tests',
  testMatch: '*.spec.ts',
  outputDir: '.tmp/test-results',
  use: { baseURL: `http://127.0.0.1:${port}`, browserName: 'chromium' },
  webServer: { command: process.env.ASYNCAPI_BROWSER_SERVER || 'uv run python tools/frontend/tests/server.py', url: `http://127.0.0.1:${port}/asyncapi/docs/asyncapi.json`, reuseExistingServer: false },
});
