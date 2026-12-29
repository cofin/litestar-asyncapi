import { createApiReference } from '@scalar/api-reference';
import '@scalar/api-reference/style.css';
import { scalarView } from './view';

export function render(schema: Record<string, unknown>, options: Record<string, unknown>) {
  const { interactive: _interactive, ...config } = options;
  const hasSources = Array.isArray(config.sources) && config.sources.length > 0;
  const baseConfig: Record<string, unknown> = {
    hideClientButton: true,
    showExtensions: ['x-litestar-source', 'x-websocket-mode'],
    ...config,
    withDefaultFonts: false,
    agent: { disabled: true },
    showDeveloperTools: 'never',
  };
  if (!hasSources) baseConfig.content = scalarView(schema);
  const instance = createApiReference('#asyncapi', baseConfig);
  return () => instance?.destroy?.();
}
