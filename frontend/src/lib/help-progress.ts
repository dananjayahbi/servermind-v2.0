"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

export type HelpProgressState = {
  completed: string[];
  playbooks: Record<string, number[]>;
  last: string | null;
};

const STORAGE_KEY = "servermind.help.v1";

const EMPTY_STATE: HelpProgressState = {
  completed: [],
  playbooks: {},
  last: null,
};

function readState(): HelpProgressState {
  if (typeof window === "undefined") return EMPTY_STATE;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return EMPTY_STATE;
    const parsed = JSON.parse(raw) as Partial<HelpProgressState>;
    return {
      completed: Array.isArray(parsed.completed) ? parsed.completed.filter((id) => typeof id === "string") : [],
      playbooks:
        parsed.playbooks && typeof parsed.playbooks === "object"
          ? Object.fromEntries(
              Object.entries(parsed.playbooks).map(([key, value]) => [
                key,
                Array.isArray(value) ? value.filter((index) => typeof index === "number") : [],
              ]),
            )
          : {},
      last: typeof parsed.last === "string" ? parsed.last : null,
    };
  } catch {
    return EMPTY_STATE;
  }
}

function writeState(state: HelpProgressState) {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // Storage can be unavailable in private or restricted contexts.
  }
}

function unique(values: string[]) {
  return Array.from(new Set(values));
}

export function useHelpProgress() {
  const [state, setState] = useState<HelpProgressState>(EMPTY_STATE);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    setState(readState());
    setReady(true);
  }, []);

  useEffect(() => {
    if (!ready) return;
    writeState(state);
  }, [state, ready]);

  const markLesson = useCallback((id: string) => {
    setState((current) => ({
      ...current,
      completed: unique([...current.completed, id]),
      last: id,
    }));
  }, []);

  const unmarkLesson = useCallback((id: string) => {
    setState((current) => ({
      ...current,
      completed: current.completed.filter((item) => item !== id),
    }));
  }, []);

  const visitLesson = useCallback((id: string) => {
    setState((current) => (current.last === id ? current : { ...current, last: id }));
  }, []);

  const togglePlaybookStep = useCallback((id: string, index: number) => {
    setState((current) => {
      const existing = current.playbooks[id] ?? [];
      const next = existing.includes(index)
        ? existing.filter((item) => item !== index)
        : [...existing, index];
      return {
        ...current,
        playbooks: { ...current.playbooks, [id]: next.sort((a, b) => a - b) },
      };
    });
  }, []);

  const resetPlaybook = useCallback((id: string) => {
    setState((current) => {
      const next = { ...current.playbooks };
      delete next[id];
      return { ...current, playbooks: next };
    });
  }, []);

  const reset = useCallback(() => {
    setState(EMPTY_STATE);
    if (typeof window !== "undefined") {
      try {
        window.localStorage.removeItem(STORAGE_KEY);
      } catch {
        // ignore
      }
    }
  }, []);

  const completed = useMemo(() => new Set(state.completed), [state.completed]);

  return {
    ready,
    completed,
    completedCount: state.completed.length,
    last: state.last,
    playbooks: state.playbooks,
    isComplete: (id: string) => completed.has(id),
    markLesson,
    unmarkLesson,
    visitLesson,
    togglePlaybookStep,
    resetPlaybook,
    reset,
  };
}
