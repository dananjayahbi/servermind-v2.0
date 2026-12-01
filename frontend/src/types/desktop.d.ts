export {};

declare global {
  interface Window {
    servermindDesktop?: {
      getInfo: () => Promise<Record<string, unknown>>;
      getSettings: () => Promise<Record<string, unknown>>;
      updateSettings: (patch: Record<string, unknown>) => Promise<Record<string, unknown>>;
      diagnostics: () => Promise<Record<string, unknown>>;
      openWindow: (route: string) => Promise<boolean>;
      notify: (payload: { title: string; body: string; route?: string }) => Promise<boolean>;
      checkForUpdates: () => Promise<Record<string, unknown>>;
      installUpdate: () => Promise<void>;
      toggleCrashReports: (enabled: boolean) => Promise<Record<string, unknown>>;
      onBackendStopped: (callback: (payload: unknown) => void) => () => void;
      onStatus: (callback: (payload: unknown) => void) => () => void;
      onUpdateAvailable: (callback: (payload: unknown) => void) => () => void;
      onUpdateReady: (callback: (payload: unknown) => void) => () => void;
      platform: string;
      versions: { electron: string; chrome: string; node: string };
    };
  }
}
