import { defineConfig } from 'vitest/config';

// Logic tests only: the modules under test take their dependencies as
// arguments and import no React Native code, so they run in plain Node.
export default defineConfig({
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
});
