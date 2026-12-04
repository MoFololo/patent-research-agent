import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, expect, it, vi } from 'vitest';
import { ReportViewer } from './ReportViewer';

afterEach(() => vi.unstubAllGlobals());
it('jumps to saved evidence without replacing the private run URL', async () => {
  const originalHash = '#private:11111111-1111-4111-8111-111111111111';
  history.replaceState(null, '', originalHash);
  vi.stubGlobal('fetch', vi.fn(async () => ({ok:true,text:async()=> '[E1](#evidence-e1)\n\n### Evidence E1 · abstract\n\nExact source sentence. [Original source](https://example.org/patent)'})));
  const scroll = vi.fn();
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', {configurable:true,value:scroll});
  render(<QueryClientProvider client={new QueryClient()}><ReportViewer id="run" /></QueryClientProvider>);
  await userEvent.click(await screen.findByRole('link',{name:'E1'}));
  expect(screen.getByRole('heading',{name:'Evidence E1 · abstract'})).toHaveFocus();
  expect(scroll).toHaveBeenCalledOnce();
  expect(location.hash).toBe(originalHash);
  expect(screen.getByRole('link',{name:/Original source/})).toHaveAttribute('rel','noopener noreferrer');
  history.replaceState(null, '', '/');
});
