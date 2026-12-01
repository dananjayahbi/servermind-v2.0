# Accessibility and operator comfort

ServerMind is a light-theme desktop console. These choices are part of the product, not a later audit.

## Implemented

- Skip-to-content link on every page; `main` is focusable.
- Visible focus ring on all interactive controls.
- Semantic buttons for icon actions with `aria-label` on navigation, help, shortcuts, notifications, and refresh controls.
- Modal dialogs use Radix focus management, escape-to-close, and labelled titles/descriptions.
- Toasts are announced by the toast region; status chips include text, not color alone.
- Reduced-motion preference disables transitions and animations; the operating-system `prefers-reduced-motion` query is also honored.
- Compact density reduces card/listing padding without shrinking hit targets below 24px.
- Language switch sets `lang` and `dir`; Arabic switches the shell to RTL.
- Light palettes (warm, cool, sage) stay in the light-theme family and preserve contrast.
- Keyboard shortcuts: `⌘/Ctrl+K`, `/`, `?`, and `g` + letter navigation.
- Empty states explain the next action instead of leaving a blank panel.
- Contextual help is available from the topbar without leaving the current screen.

## Manual pass

1. Navigate with Tab only; every control must show focus and have a readable name.
2. Open each modal and confirm Escape closes it and focus returns to the trigger.
3. Switch to reduced motion and confirm page transitions and skeletons stop animating.
4. Switch to Arabic and confirm layout direction changes without clipping.
5. Run a screen reader over Overview, Leases, Deployments, Data, and Integrations; the page title and primary actions must be announced first.
6. Verify color contrast for status text and chart labels at 100% and 125% zoom.

Report accessibility regressions with the screen, browser, and assistive technology used.
