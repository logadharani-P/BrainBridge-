import '@testing-library/jest-dom/vitest';

import { cleanup, configure } from '@testing-library/react';
import { afterEach } from 'vitest';

// Route pages are lazy-loaded; give dynamic imports headroom when the full
// suite runs in parallel on slower machines.
configure({ asyncUtilTimeout: 3000 });

afterEach(() => {
  cleanup();
  try {
    window.localStorage.clear();
  } catch {
    /* ignore */
  }
  document.documentElement.className = '';
});
