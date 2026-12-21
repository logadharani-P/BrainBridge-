import { useEffect, useRef, type RefObject } from 'react';

const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(', ');

interface FocusTrapOptions {
  initialFocusRef?: RefObject<HTMLElement>;
  onEscape?: () => void;
  restoreFocus?: boolean;
}

/**
 * Keeps keyboard focus inside a modal surface, closes on Escape and restores
 * focus to the previously focused element when the surface unmounts.
 */
export function useFocusTrap<T extends HTMLElement>(
  active: boolean,
  containerRef: RefObject<T>,
  options: FocusTrapOptions = {},
): void {
  const onEscapeRef = useRef(options.onEscape);
  const initialFocusRef = options.initialFocusRef;
  const restoreFocus = options.restoreFocus ?? true;

  useEffect(() => {
    onEscapeRef.current = options.onEscape;
  }, [options.onEscape]);

  useEffect(() => {
    if (!active) return;
    const container = containerRef.current;
    if (!container) return;

    const previous =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const focusTimer = window.setTimeout(() => {
      const initial =
        initialFocusRef?.current ??
        container.querySelector<HTMLElement>(FOCUSABLE_SELECTOR) ??
        container;
      initial.focus();
    }, 0);

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onEscapeRef.current?.();
        return;
      }
      if (event.key !== 'Tab') return;
      const focusable = Array.from(
        container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
      );
      if (focusable.length === 0) {
        event.preventDefault();
        container.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const activeElement = document.activeElement;
      if (event.shiftKey) {
        if (
          activeElement === first ||
          activeElement === container ||
          !container.contains(activeElement)
        ) {
          event.preventDefault();
          last.focus();
        }
      } else if (
        activeElement === last ||
        !container.contains(activeElement)
      ) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener('keydown', onKeyDown);
    return () => {
      window.clearTimeout(focusTimer);
      document.removeEventListener('keydown', onKeyDown);
      if (restoreFocus) previous?.focus?.();
    };
  }, [active, containerRef, initialFocusRef, restoreFocus]);
}
