"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  ArrowRightLeft,
  ArrowUpRight,
  BookOpen,
  Bot,
  Boxes,
  Brain,
  Check,
  CheckCircle2,
  ChevronDown,
  CircleHelp,
  Code2,
  Columns3,
  Command,
  Compass,
  Database,
  FileText,
  Filter,
  FolderOpen,
  Gauge,
  GitBranch,
  HardDriveDownload,
  HeartPulse,
  KeyRound,
  LayoutDashboard,
  Library,
  Lightbulb,
  ListChecks,
  LockKeyhole,
  Network,
  PanelsTopLeft,
  Play,
  Plug,
  Radar,
  RadioTower,
  Repeat,
  Rocket,
  RotateCcw,
  ScanSearch,
  Search,
  Server,
  ServerCog,
  Settings,
  Share2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  TerminalSquare,
  Users,
  Waypoints,
  Workflow,
  X,
  type LucideIcon,
} from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { ProgressRing } from "@/components/help/ProgressRing";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { useAppStore } from "@/lib/store";
import { useHelpProgress } from "@/lib/help-progress";
import {
  HELP_CHAPTERS,
  HELP_LESSONS,
  HELP_PAGES,
  HELP_PLAYBOOKS,
  HELP_TOTAL_LESSONS,
  type HelpAccent,
  type HelpIconName,
  type HelpLessonEntry,
  type HelpPageGuide,
  type HelpPlaybook,
} from "@/lib/help";
import { cn } from "@/lib/utils";

const ICONS: Record<HelpIconName, LucideIcon> = {
  compass: Compass,
  server: Server,
  shield: ShieldCheck,
  terminal: TerminalSquare,
  git: GitBranch,
  rocket: Rocket,
  radar: Radar,
  database: Database,
  gauge: Gauge,
  boxes: Boxes,
  dashboard: LayoutDashboard,
  command: Command,
  files: FolderOpen,
  runbooks: BookOpen,
  compare: ArrowRightLeft,
  views: Filter,
  fleet: ServerCog,
  sessions: RadioTower,
  leases: LockKeyhole,
  access: KeyRound,
  approvals: ShieldAlert,
  agents: Bot,
  tiles: Columns3,
  workflow: Workflow,
  builder: PanelsTopLeft,
  play: Play,
  parallel: Network,
  automation: Repeat,
  deploy: Rocket,
  brain: Brain,
  analytics: Activity,
  observability: ScanSearch,
  logs: FileText,
  connect: Waypoints,
  data: HardDriveDownload,
  code: Code2,
  integrations: Plug,
  collab: Users,
  scale: Gauge,
  reliability: HeartPulse,
  ecosystem: Boxes,
  docs: Library,
  settings: Settings,
  help: CircleHelp,
  share: Share2,
  sparkles: Sparkles,
};

const ACCENTS: Record<
  HelpAccent,
  { chip: string; tile: string; text: string; bar: string; dot: string; soft: string }
> = {
  coral: {
    chip: "border-coral/20 bg-coral-50 text-coral-700",
    tile: "bg-coral-50 text-coral",
    text: "text-coral-700",
    bar: "bg-coral",
    dot: "bg-coral",
    soft: "bg-coral-50/60",
  },
  teal: {
    chip: "border-teal/15 bg-teal-50 text-teal",
    tile: "bg-teal-50 text-teal",
    text: "text-teal",
    bar: "bg-teal",
    dot: "bg-teal",
    soft: "bg-teal-50/60",
  },
  mint: {
    chip: "border-mint/25 bg-mint/10 text-[#177A46]",
    tile: "bg-mint/10 text-[#177A46]",
    text: "text-[#177A46]",
    bar: "bg-mint",
    dot: "bg-mint",
    soft: "bg-mint/5",
  },
  amber: {
    chip: "border-amber/25 bg-amber/10 text-[#9A6411]",
    tile: "bg-amber/10 text-[#9A6411]",
    text: "text-[#9A6411]",
    bar: "bg-amber",
    dot: "bg-amber",
    soft: "bg-amber/5",
  },
  violet: {
    chip: "border-violet/20 bg-violet/10 text-violet",
    tile: "bg-violet/10 text-violet",
    text: "text-violet",
    bar: "bg-violet",
    dot: "bg-violet",
    soft: "bg-violet/5",
  },
  sky: {
    chip: "border-sky/20 bg-sky/10 text-sky",
    tile: "bg-sky/10 text-sky",
    text: "text-sky",
    bar: "bg-sky",
    dot: "bg-sky",
    soft: "bg-sky/5",
  },
};

type Mode = "path" | "pages" | "playbooks";

const MODES: { value: Mode; label: string; icon: LucideIcon }[] = [
  { value: "path", label: "Learning path", icon: Compass },
  { value: "pages", label: "Page guide", icon: BookOpen },
  { value: "playbooks", label: "Playbooks", icon: ListChecks },
];

const PAGE_GROUPS: HelpPageGuide["group"][] = ["Control", "Operate", "System", "Learn"];

const LIST = { hidden: {}, show: { transition: { staggerChildren: 0.055 } } };
const STEP = { hidden: { opacity: 0, x: -8 }, show: { opacity: 1, x: 0 } };
const CARD = { hidden: { opacity: 0, y: 10 }, show: { opacity: 1, y: 0 } };

function matches(term: string, values: string[]) {
  if (!term) return true;
  return values.join(" ").toLowerCase().includes(term);
}

function LessonRow({
  lesson,
  active,
  complete,
  onSelect,
}: {
  lesson: HelpLessonEntry;
  active: boolean;
  complete: boolean;
  onSelect: () => void;
}) {
  const accent = ACCENTS[lesson.chapterAccent];
  return (
    <button
      onClick={onSelect}
      className={cn(
        "group flex w-full items-start gap-2.5 rounded-xl px-2.5 py-2 text-left transition-colors",
        active ? "bg-coral-50/80" : "hover:bg-surface-muted/80",
      )}
      aria-current={active ? "step" : undefined}
    >
      <span
        className={cn(
          "mt-0.5 flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-full border text-[9.5px] font-bold",
          complete
            ? "border-mint/30 bg-mint/10 text-[#177A46]"
            : active
              ? cn("border-transparent text-white", accent.bar)
              : "border-line bg-surface text-muted-soft",
        )}
      >
        {complete ? <Check size={12} strokeWidth={3} /> : lesson.order}
      </span>
      <span className="min-w-0 flex-1">
        <span className={cn("block truncate text-[11.5px] font-semibold", active ? "text-coral-700" : complete ? "text-muted" : "text-ink")}>
          {lesson.title}
        </span>
        <span className="mt-0.5 block text-[9.5px] text-muted-soft">
          Lesson {lesson.order} · {lesson.minutes} min · {lesson.level}
        </span>
      </span>
      {active ? <span className={cn("mt-2 h-1.5 w-1.5 shrink-0 rounded-full", accent.dot)} /> : null}
    </button>
  );
}

function Rail({
  term,
  selected,
  openChapter,
  completed,
  onOpenChapter,
  onSelect,
  filtered,
}: {
  term: string;
  selected: HelpLessonEntry;
  openChapter: string | null;
  completed: Set<string>;
  onOpenChapter: (id: string | null) => void;
  onSelect: (id: string) => void;
  filtered: HelpLessonEntry[];
}) {
  return (
    <div className="card overflow-hidden">
      <div className="border-b border-line p-4">
        <div className="flex items-center justify-between gap-2">
          <p className="text-[9px] font-bold uppercase tracking-[0.18em] text-muted-soft">Your path</p>
          <Badge tone="teal">{completed.size}/{HELP_TOTAL_LESSONS}</Badge>
        </div>
        <div className="mt-2.5 h-1.5 overflow-hidden rounded-full bg-[#EFEBE3]">
          <motion.div
            className="h-full rounded-full bg-gradient-to-r from-coral via-amber to-mint"
            initial={false}
            animate={{ width: `${(completed.size / HELP_TOTAL_LESSONS) * 100}%` }}
            transition={{ type: "spring", stiffness: 90, damping: 20 }}
          />
        </div>
        <p className="mt-2 text-[10px] leading-relaxed text-muted">
          Work top to bottom once. Nothing locks, so you can jump back in at any time.
        </p>
      </div>

      <div className="max-h-[58vh] overflow-y-auto p-2 scrollbar-thin xl:max-h-[calc(100vh-300px)]">
        {term ? (
          <div className="space-y-0.5">
            <p className="px-2 pb-1 pt-1 text-[9px] font-bold uppercase tracking-[0.16em] text-muted-soft">
              {filtered.length} matching lesson{filtered.length === 1 ? "" : "s"}
            </p>
            {filtered.map((lesson) => (
              <LessonRow
                key={lesson.id}
                lesson={lesson}
                active={selected.id === lesson.id}
                complete={completed.has(lesson.id)}
                onSelect={() => onSelect(lesson.id)}
              />
            ))}
            {!filtered.length ? (
              <EmptyState compact icon={<Search size={16} />} title="No lessons match" description="Try 'lease', 'mcp', 'backup', or a page name." />
            ) : null}
          </div>
        ) : (
          <div className="space-y-1">
            {HELP_CHAPTERS.map((chapter) => {
              const open = openChapter === chapter.id;
              const done = chapter.lessons.filter((lesson) => completed.has(lesson.id)).length;
              const accent = ACCENTS[chapter.accent];
              const Icon = ICONS[chapter.icon];
              return (
                <div key={chapter.id}>
                  <button
                    onClick={() => onOpenChapter(open ? null : chapter.id)}
                    className={cn(
                      "flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition-colors",
                      open ? "bg-surface-muted" : "hover:bg-surface-muted/70",
                    )}
                    aria-expanded={open}
                  >
                    <span className={cn("flex h-7 w-7 shrink-0 items-center justify-center rounded-lg", accent.tile)}>
                      <Icon size={14} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[11.5px] font-bold text-ink">
                        {chapter.index}. {chapter.title}
                      </span>
                      <span className="block text-[9px] text-muted-soft">
                        {done}/{chapter.lessons.length} lessons
                      </span>
                    </span>
                    {done === chapter.lessons.length ? <CheckCircle2 size={14} className="shrink-0 text-mint" /> : null}
                    <ChevronDown size={13} className={cn("shrink-0 text-muted-soft transition-transform duration-200", open && "rotate-180")} />
                  </button>
                  <AnimatePresence initial={false}>
                    {open ? (
                      <motion.div
                        initial={{ height: 0, opacity: 0 }}
                        animate={{ height: "auto", opacity: 1 }}
                        exit={{ height: 0, opacity: 0 }}
                        transition={{ duration: 0.22, ease: "easeOut" }}
                        className="overflow-hidden"
                      >
                        <div className="space-y-0.5 py-1 pl-3">
                          {chapter.lessons.map((lesson) => {
                            const entry = HELP_LESSONS.find((item) => item.id === lesson.id);
                            if (!entry) return null;
                            return (
                              <LessonRow
                                key={lesson.id}
                                lesson={entry}
                                active={selected.id === lesson.id}
                                complete={completed.has(lesson.id)}
                                onSelect={() => onSelect(lesson.id)}
                              />
                            );
                          })}
                        </div>
                      </motion.div>
                    ) : null}
                  </AnimatePresence>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

function LessonPanel({
  lesson,
  complete,
  prev,
  next,
  onPrev,
  onNext,
  onUnmark,
}: {
  lesson: HelpLessonEntry;
  complete: boolean;
  prev: HelpLessonEntry | null;
  next: HelpLessonEntry | null;
  onPrev: () => void;
  onNext: () => void;
  onUnmark: () => void;
}) {
  const accent = ACCENTS[lesson.chapterAccent];
  const ChapterIcon = ICONS[lesson.chapterIcon];

  return (
    <AnimatePresence mode="wait">
      <motion.article
        key={lesson.id}
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -8 }}
        transition={{ duration: 0.24, ease: "easeOut" }}
      >
        <div className="card overflow-hidden">
          <div className="relative border-b border-line bg-gradient-to-br from-surface via-surface to-surface-muted/70 p-5 sm:p-6">
            <div className={cn("pointer-events-none absolute -right-10 -top-14 h-40 w-40 rounded-full opacity-50 blur-3xl", accent.soft)} />
            <div className="relative">
              <div className="flex flex-wrap items-center gap-2">
                <span className={cn("inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-[0.08em]", accent.chip)}>
                  <ChapterIcon size={11} />
                  Chapter {lesson.chapterIndex} · {lesson.chapterTitle}
                </span>
                <Badge tone="muted">Lesson {lesson.order} of {lesson.total}</Badge>
                <Badge tone="muted">{lesson.minutes} min</Badge>
                <Badge tone="teal">{lesson.level}</Badge>
                {complete ? <Badge tone="mint" dot>complete</Badge> : null}
              </div>

              <h2 className="mt-3 font-display text-[23px] font-extrabold leading-tight tracking-tight text-ink sm:text-[27px]">
                {lesson.title}
              </h2>
              <p className="mt-1.5 max-w-3xl text-[12.5px] leading-relaxed text-muted">{lesson.tagline}</p>

              <div className="mt-4 flex flex-wrap items-center gap-2">
                {lesson.page ? (
                  <Link href={lesson.page}>
                    <Button variant="secondary" size="sm">
                      <ArrowUpRight size={13} />
                      Open {lesson.pageLabel ?? "page"}
                    </Button>
                  </Link>
                ) : null}
                {lesson.doc ? (
                  <Link href={`/docs?slug=${lesson.doc}`}>
                    <Button variant="ghost" size="sm">
                      <BookOpen size={13} />
                      Read {lesson.doc}
                    </Button>
                  </Link>
                ) : null}
              </div>
            </div>
          </div>

          <div className="space-y-5 p-5 sm:p-6">
            <div className="rounded-2xl border border-teal/15 bg-teal-50/50 p-4">
              <p className="flex items-center gap-1.5 text-[9px] font-bold uppercase tracking-[0.16em] text-teal">
                <Lightbulb size={12} />
                Why this matters
              </p>
              <p className="mt-1.5 text-[12px] leading-relaxed text-ink-soft">{lesson.why}</p>
            </div>

            <div>
              <div className="flex items-center justify-between">
                <h3 className="text-[13px] font-bold text-ink">Do this</h3>
                <span className="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-muted-soft">
                  {lesson.steps.length} steps
                </span>
              </div>
              <motion.ol variants={LIST} initial="hidden" animate="show" className="relative mt-3 space-y-2.5">
                <div className="absolute bottom-3 left-[15px] top-3 w-px bg-line" aria-hidden="true" />
                {lesson.steps.map((step, index) => (
                  <motion.li key={`${lesson.id}-${index}`} variants={STEP} className="relative flex gap-3">
                    <span className="relative z-10 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-surface text-[11px] font-bold text-ink shadow-sm">
                      {index + 1}
                    </span>
                    <div className="min-w-0 flex-1 rounded-xl border border-line bg-surface-muted/40 px-3.5 py-2.5 transition-colors hover:border-line-strong hover:bg-surface">
                      <p className="text-[12px] font-bold text-ink">{step.title}</p>
                      <p className="mt-0.5 text-[11.5px] leading-relaxed text-muted">{step.body}</p>
                      {step.href ? (
                        <Link
                          href={step.href}
                          className="mt-1.5 inline-flex items-center gap-1 text-[10.5px] font-semibold text-coral-700 hover:underline"
                        >
                          {step.linkLabel ?? "Open page"}
                          <ArrowUpRight size={11} />
                        </Link>
                      ) : null}
                    </div>
                  </motion.li>
                ))}
              </motion.ol>
            </div>

            <div className="rounded-2xl border border-mint/20 bg-mint/5 p-4">
              <p className="flex items-center gap-1.5 text-[9px] font-bold uppercase tracking-[0.16em] text-[#177A46]">
                <CheckCircle2 size={12} />
                You will know it worked when
              </p>
              <ul className="mt-2 space-y-1.5">
                {lesson.success.map((item) => (
                  <li key={item} className="flex gap-2 text-[11.5px] leading-relaxed text-ink-soft">
                    <Check size={13} className="mt-0.5 shrink-0 text-mint" strokeWidth={3} />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>

            {lesson.tips?.length ? (
              <div className="rounded-2xl border border-amber/25 bg-amber/5 p-4">
                <p className="flex items-center gap-1.5 text-[9px] font-bold uppercase tracking-[0.16em] text-[#9A6411]">
                  <Sparkles size={12} />
                  Good to know
                </p>
                <ul className="mt-2 space-y-1.5">
                  {lesson.tips.map((tip) => (
                    <li key={tip} className="flex gap-2 text-[11.5px] leading-relaxed text-ink-soft">
                      <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-amber" />
                      <span>{tip}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-surface-muted/40 p-4">
            <Button variant="ghost" size="sm" onClick={onPrev} disabled={!prev}>
              <ArrowLeft size={14} />
              Previous
            </Button>
            <div className="flex flex-wrap items-center gap-2">
              {complete ? (
                <Button variant="secondary" size="sm" onClick={onUnmark}>
                  Mark unfinished
                </Button>
              ) : null}
              <Button size="sm" onClick={onNext}>
                {complete ? (next ? "Next lesson" : "Review from start") : next ? "Mark complete & continue" : "Mark complete & finish"}
                {next ? <ArrowRight size={14} /> : <Check size={14} />}
              </Button>
            </div>
          </div>
        </div>

        {next ? (
          <button
            onClick={onNext}
            className="mt-3 flex w-full items-center gap-3 rounded-2xl border border-line bg-surface/70 px-4 py-3 text-left transition-all hover:-translate-y-0.5 hover:border-coral/25 hover:shadow-card"
          >
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-coral-50 text-coral">
              <ArrowRight size={15} />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-[9px] font-bold uppercase tracking-[0.16em] text-muted-soft">Up next</span>
              <span className="block truncate text-[12px] font-semibold text-ink">{next.title}</span>
            </span>
            <span className="text-[10px] text-muted-soft">{next.minutes} min</span>
          </button>
        ) : null}
      </motion.article>
    </AnimatePresence>
  );
}

function PageGuideCard({
  page,
  expanded,
  onToggle,
}: {
  page: HelpPageGuide;
  expanded: boolean;
  onToggle: () => void;
}) {
  const Icon = ICONS[page.icon];
  return (
    <motion.div variants={CARD} className="h-full">
      <div className={cn("card h-full overflow-hidden transition-shadow", expanded && "shadow-lift")}>
        <button onClick={onToggle} className="flex w-full items-start gap-3 p-4 text-left" aria-expanded={expanded}>
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-coral-50 text-coral">
            <Icon size={16} />
          </span>
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-2">
              <span className="truncate text-[12.5px] font-bold text-ink">{page.label}</span>
              <span className="rounded-full border border-line bg-surface-muted px-1.5 py-0.5 text-[8px] font-bold uppercase tracking-[0.08em] text-muted-soft">
                {page.group}
              </span>
            </span>
            <span className="mt-1 block text-[10.5px] leading-relaxed text-muted">{page.summary}</span>
          </span>
          <ChevronDown size={14} className={cn("mt-1 shrink-0 text-muted-soft transition-transform duration-200", expanded && "rotate-180")} />
        </button>
        <AnimatePresence initial={false}>
          {expanded ? (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.22, ease: "easeOut" }}
              className="overflow-hidden"
            >
              <div className="space-y-3 border-t border-line bg-surface-muted/30 p-4">
                <div>
                  <p className="text-[8.5px] font-bold uppercase tracking-[0.16em] text-muted-soft">Use it when</p>
                  <p className="mt-1 text-[11px] leading-relaxed text-ink-soft">{page.useWhen}</p>
                </div>
                <div>
                  <p className="text-[8.5px] font-bold uppercase tracking-[0.16em] text-muted-soft">Start here</p>
                  <ol className="mt-1.5 space-y-1.5">
                    {page.steps.map((step, index) => (
                      <li key={step} className="flex gap-2 text-[10.5px] leading-relaxed text-muted">
                        <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-surface text-[8.5px] font-bold text-ink-soft shadow-sm">
                          {index + 1}
                        </span>
                        <span>{step}</span>
                      </li>
                    ))}
                  </ol>
                </div>
                <Link href={page.href} className="inline-flex">
                  <Button size="sm" variant="secondary">
                    <ArrowUpRight size={13} />
                    Open {page.label}
                  </Button>
                </Link>
              </div>
            </motion.div>
          ) : null}
        </AnimatePresence>
      </div>
    </motion.div>
  );
}

function PlaybookCard({
  playbook,
  done,
  expanded,
  onToggle,
  onStep,
  onReset,
}: {
  playbook: HelpPlaybook;
  done: number[];
  expanded: boolean;
  onToggle: () => void;
  onStep: (index: number) => void;
  onReset: () => void;
}) {
  const accent = ACCENTS[playbook.accent];
  const Icon = ICONS[playbook.icon];
  const completed = done.length;
  const total = playbook.steps.length;
  const percent = Math.round((completed / total) * 100);

  return (
    <motion.div variants={CARD} className="h-full">
      <div className={cn("card h-full overflow-hidden transition-shadow", expanded && "shadow-lift")}>
        <button onClick={onToggle} className="flex w-full items-start gap-3 p-4 text-left" aria-expanded={expanded}>
          <span className={cn("flex h-10 w-10 shrink-0 items-center justify-center rounded-xl", accent.tile)}>
            <Icon size={18} />
          </span>
          <span className="min-w-0 flex-1">
            <span className="flex flex-wrap items-center gap-2">
              <span className="text-[12.5px] font-bold text-ink">{playbook.title}</span>
              <Badge tone="muted">{playbook.minutes} min</Badge>
              {completed === total ? <Badge tone="mint" dot>done</Badge> : null}
            </span>
            <span className="mt-0.5 block text-[10.5px] text-muted">{playbook.tagline}</span>
            <span className="mt-2 flex items-center gap-2">
              <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#EFEBE3]">
                <motion.span
                  className={cn("block h-full rounded-full", accent.bar)}
                  initial={false}
                  animate={{ width: `${percent}%` }}
                  transition={{ type: "spring", stiffness: 100, damping: 20 }}
                />
              </span>
              <span className="w-12 text-right text-[9.5px] font-semibold text-muted-soft">{completed}/{total}</span>
              <ChevronDown size={14} className={cn("shrink-0 text-muted-soft transition-transform duration-200", expanded && "rotate-180")} />
            </span>
          </span>
        </button>
        <AnimatePresence initial={false}>
          {expanded ? (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.24, ease: "easeOut" }}
              className="overflow-hidden"
            >
              <div className="border-t border-line bg-surface-muted/30 p-3">
                <p className="px-2 pb-2 text-[10px] leading-relaxed text-muted">
                  <span className="font-semibold text-ink-soft">Outcome:</span> {playbook.outcome}
                </p>
                <div className="space-y-0.5">
                  {playbook.steps.map((step, index) => {
                    const isDone = done.includes(index);
                    return (
                      <div
                        key={`${playbook.id}-${index}`}
                        className={cn("flex items-start gap-2.5 rounded-xl px-2 py-2 transition-colors", isDone ? "bg-mint/5" : "hover:bg-surface")}
                      >
                        <button
                          onClick={() => onStep(index)}
                          aria-pressed={isDone}
                          aria-label={`${isDone ? "Mark incomplete" : "Mark complete"}: ${step.title}`}
                          className={cn(
                            "mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-md border transition-all",
                            isDone ? "border-mint bg-mint text-white" : "border-line-strong bg-surface text-muted-soft hover:border-mint/50",
                          )}
                        >
                          {isDone ? <Check size={12} strokeWidth={3} /> : <span className="text-[8px] font-bold">{index + 1}</span>}
                        </button>
                        <div className="min-w-0 flex-1">
                          <p className={cn("text-[11px] font-semibold leading-snug", isDone ? "text-muted line-through" : "text-ink")}>
                            {step.title}
                          </p>
                          <p className={cn("mt-0.5 text-[10.5px] leading-relaxed", isDone ? "text-muted-soft" : "text-muted")}>{step.body}</p>
                          {step.href ? (
                            <Link href={step.href} className="mt-1 inline-flex items-center gap-1 text-[10px] font-semibold text-coral-700 hover:underline">
                              {step.linkLabel ?? "Open"}
                              <ArrowUpRight size={10} />
                            </Link>
                          ) : null}
                        </div>
                      </div>
                    );
                  })}
                </div>
                <div className="mt-2 flex items-center justify-between border-t border-line px-2 pt-3">
                  <p className="text-[9.5px] text-muted-soft">Progress is saved in this browser.</p>
                  <Button variant="ghost" size="sm" onClick={onReset} disabled={!completed}>
                    <RotateCcw size={12} />
                    Reset
                  </Button>
                </div>
              </div>
            </motion.div>
          ) : null}
        </AnimatePresence>
      </div>
    </motion.div>
  );
}

export default function HelpPage() {
  const motionPreference = useAppStore((state) => state.motion);
  const progress = useHelpProgress();
  const [mode, setMode] = useState<Mode>("path");
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [openChapter, setOpenChapter] = useState<string | null>(null);
  const [expandedPage, setExpandedPage] = useState<string | null>(null);
  const [expandedPlaybooks, setExpandedPlaybooks] = useState<string[]>([]);
  const [resetOpen, setResetOpen] = useState(false);
  const initialised = useRef(false);
  const lessonRef = useRef<HTMLDivElement | null>(null);

  const term = query.trim().toLowerCase();
  const completed = progress.completed;

  const firstIncomplete = useMemo(
    () => HELP_LESSONS.find((lesson) => !completed.has(lesson.id)) ?? HELP_LESSONS[0],
    [completed],
  );

  const selected = useMemo(
    () => HELP_LESSONS.find((lesson) => lesson.id === selectedId) ?? firstIncomplete,
    [selectedId, firstIncomplete],
  );

  const next = HELP_LESSONS[selected.order] ?? null;
  const prev = HELP_LESSONS[selected.order - 2] ?? null;

  useEffect(() => {
    if (!progress.ready || initialised.current) return;
    initialised.current = true;
    const remembered = progress.last ? HELP_LESSONS.find((lesson) => lesson.id === progress.last) : null;
    const target = remembered ?? HELP_LESSONS.find((lesson) => !progress.completed.has(lesson.id)) ?? HELP_LESSONS[0];
    setSelectedId(target.id);
    setOpenChapter(target.chapterId);
    progress.visitLesson(target.id);
  }, [progress]);

  const selectLesson = (id: string, scroll = false) => {
    setSelectedId(id);
    progress.visitLesson(id);
    const lesson = HELP_LESSONS.find((item) => item.id === id);
    if (lesson) setOpenChapter(lesson.chapterId);
    if (scroll && typeof window !== "undefined") {
      window.requestAnimationFrame(() => {
        lessonRef.current?.scrollIntoView({
          behavior: motionPreference === "reduced" ? "auto" : "smooth",
          block: "start",
        });
      });
    }
  };

  const startLearning = () => {
    setMode("path");
    setQuery("");
    selectLesson(firstIncomplete.id, true);
  };

  const handleNext = () => {
    const wasComplete = completed.has(selected.id);
    if (!wasComplete) {
      progress.markLesson(selected.id);
      if (next) toast.success("Lesson complete", { description: `Next: ${next.title}` });
      else toast.success("Last lesson complete", { description: "Use the page guide and playbooks as references." });
    }
    if (next) {
      selectLesson(next.id, true);
    } else if (wasComplete) {
      selectLesson(HELP_LESSONS[0].id, true);
      toast("Back to the first lesson");
    }
  };

  const filteredLessons = useMemo(
    () =>
      term
        ? HELP_LESSONS.filter((lesson) =>
            matches(term, [lesson.title, lesson.tagline, lesson.keywords, lesson.chapterTitle, lesson.level]),
          )
        : HELP_LESSONS,
    [term],
  );

  const filteredPages = useMemo(
    () =>
      term
        ? HELP_PAGES.filter((page) =>
            matches(term, [page.label, page.summary, page.useWhen, page.steps.join(" "), page.keywords, page.group]),
          )
        : HELP_PAGES,
    [term],
  );

  const filteredPlaybooks = useMemo(
    () =>
      term
        ? HELP_PLAYBOOKS.filter((playbook) =>
            matches(term, [playbook.title, playbook.tagline, playbook.outcome, playbook.steps.map((step) => `${step.title} ${step.body}`).join(" ")]),
          )
        : HELP_PLAYBOOKS,
    [term],
  );

  const percent = Math.round((progress.completedCount / HELP_TOTAL_LESSONS) * 100);
  const playbookDone = HELP_PLAYBOOKS.reduce((sum, playbook) => sum + (progress.playbooks[playbook.id]?.length ?? 0), 0);
  const playbookTotal = HELP_PLAYBOOKS.reduce((sum, playbook) => sum + playbook.steps.length, 0);
  const allComplete = progress.ready && progress.completedCount >= HELP_TOTAL_LESSONS;
  const nextUp = firstIncomplete;

  const togglePlaybook = (id: string) => {
    setExpandedPlaybooks((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]));
  };

  return (
    <MotionConfig reducedMotion={motionPreference === "reduced" ? "always" : "user"}>
      <div className="pb-10">
        <PageHeader
          eyebrow={
            <>
              <span className="h-1.5 w-1.5 rounded-full bg-coral" />
              Operator handbook
            </>
          }
          title="Learn ServerMind"
          description="A one-directional path from your first profile to a reliable, audited fleet. Every lesson explains one page, shows the steps, and tells you how to know it worked."
          actions={
            <Button variant="secondary" size="sm" onClick={() => setResetOpen(true)} disabled={!progress.completedCount && !playbookDone}>
              <RotateCcw size={14} />
              Reset progress
            </Button>
          }
          meta={
            <>
              <Badge tone="teal">{progress.completedCount}/{HELP_TOTAL_LESSONS} lessons</Badge>
              <Badge tone="muted">{HELP_CHAPTERS.length} chapters</Badge>
              <Badge tone="muted">{HELP_PLAYBOOKS.length} playbooks</Badge>
              <Badge tone="mint" dot>saved in this browser</Badge>
            </>
          }
        />

        <div className="space-y-5 px-5 sm:px-7">
          <section className="relative overflow-hidden rounded-3xl border border-line bg-surface shadow-card">
            <div className="pointer-events-none absolute -right-16 -top-20 h-64 w-64 rounded-full bg-coral/10 blur-3xl animate-float" />
            <div className="pointer-events-none absolute -bottom-24 right-40 h-56 w-56 rounded-full bg-teal/10 blur-3xl" />
            <div className="pointer-events-none absolute -bottom-20 -left-10 h-52 w-52 rounded-full bg-mint/10 blur-3xl" />
            <div className="pointer-events-none absolute inset-0 grid-bg opacity-40" />

            <div className="relative grid gap-7 p-5 sm:p-7 lg:grid-cols-[1fr_auto] lg:items-center">
              <div className="min-w-0">
                <p className="flex items-center gap-1.5 text-[9.5px] font-bold uppercase tracking-[0.2em] text-coral-600">
                  <Sparkles size={12} />
                  From zero to confident operator
                </p>
                <h2 className="mt-2 max-w-2xl font-display text-[25px] font-extrabold leading-[1.1] tracking-tight text-ink sm:text-[32px]">
                  Learn it once. Then move fast.
                </h2>
                <p className="mt-2 max-w-2xl text-[12.5px] leading-relaxed text-muted">
                  You do not need to know SSH internals or read the API first. Follow the numbered lessons in order, try each step on a lab host or the loopback demo fleet, and mark it complete. The page guide and playbooks stay available as references.
                </p>

                <div className="mt-4 flex flex-wrap items-center gap-2">
                  <Button onClick={startLearning}>
                    {progress.completedCount ? <Play size={14} /> : <Rocket size={14} />}
                    {allComplete ? "Revisit the path" : progress.completedCount ? "Continue learning" : "Start the path"}
                  </Button>
                  <Button variant="secondary" onClick={() => { setMode("pages"); setQuery(""); }}>
                    <BookOpen size={14} />
                    Browse all pages
                  </Button>
                  {progress.completedCount ? (
                    <span className="text-[10.5px] text-muted">
                      Next: <span className="font-semibold text-ink-soft">{allComplete ? "any lesson you want to revisit" : nextUp.title}</span>
                    </span>
                  ) : null}
                </div>

                <div className="mt-5 flex flex-wrap gap-2">
                  {[
                    { icon: "10 min", label: "First server", detail: "5 lessons" },
                    { icon: "~2 h", label: "Full path", detail: `${HELP_TOTAL_LESSONS} lessons` },
                    { icon: "Any time", label: "Reference", detail: `${HELP_PAGES.length} pages` },
                  ].map((chip) => (
                    <div key={chip.label} className="flex items-center gap-2 rounded-xl border border-line bg-surface/80 px-3 py-2 backdrop-blur-sm">
                      <span className="rounded-md bg-surface-muted px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-[0.08em] text-coral-700">
                        {chip.icon}
                      </span>
                      <span>
                        <span className="block text-[10.5px] font-bold leading-tight text-ink">{chip.label}</span>
                        <span className="block text-[8.5px] leading-tight text-muted-soft">{chip.detail}</span>
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="flex flex-col items-center gap-4 lg:pl-4">
                <div className="relative">
                  <span className="absolute inset-0 -z-10 rounded-full bg-gradient-to-br from-coral/15 via-amber/10 to-mint/15 blur-2xl" />
                  <ProgressRing value={percent} size={176} stroke={12}>
                    <span className="font-display text-[34px] font-extrabold leading-none tracking-tight text-ink tabular">{percent}%</span>
                    <span className="mt-1 text-[9px] font-bold uppercase tracking-[0.16em] text-muted-soft">complete</span>
                    <span className="mt-1 text-[10px] font-semibold text-muted">
                      {progress.completedCount} of {HELP_TOTAL_LESSONS}
                    </span>
                  </ProgressRing>
                </div>
                <div className="grid w-full grid-cols-2 gap-2">
                  <div className="rounded-xl border border-line bg-surface/80 px-3 py-2 text-center backdrop-blur-sm">
                    <p className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted-soft">Playbooks</p>
                    <p className="mt-0.5 text-[12px] font-bold text-ink tabular">{playbookDone}/{playbookTotal}</p>
                  </div>
                  <div className="rounded-xl border border-line bg-surface/80 px-3 py-2 text-center backdrop-blur-sm">
                    <p className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted-soft">Pages</p>
                    <p className="mt-0.5 text-[12px] font-bold text-ink tabular">{HELP_PAGES.length}</p>
                  </div>
                </div>
              </div>
            </div>
          </section>

          {allComplete ? (
            <motion.div
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              className="flex items-center gap-3 rounded-2xl border border-mint/25 bg-mint/5 px-4 py-3"
            >
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-mint/15 text-[#177A46]">
                <CheckCircle2 size={18} />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-[12px] font-bold text-ink">Path complete. You can operate the plane.</p>
                <p className="text-[10.5px] text-muted">
                  Keep the page guide open while you work, and use playbooks for repeatable procedures.
                </p>
              </div>
              <Button variant="secondary" size="sm" onClick={() => { setMode("playbooks"); setQuery(""); }}>
                <ListChecks size={13} />
                Playbooks
              </Button>
            </motion.div>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            <div role="tablist" aria-label="Help sections" className="inline-flex items-center gap-1 rounded-xl border border-line bg-surface-muted p-1">
              {MODES.map((item) => {
                const Icon = item.icon;
                const active = mode === item.value;
                return (
                  <button
                    key={item.value}
                    role="tab"
                    aria-selected={active}
                    tabIndex={active ? 0 : -1}
                    onKeyDown={(event) => {
                      if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
                      event.preventDefault();
                      const index = MODES.findIndex((entry) => entry.value === mode);
                      const offset = event.key === "ArrowRight" ? 1 : -1;
                      const target = MODES[(index + offset + MODES.length) % MODES.length];
                      setMode(target.value);
                      setQuery("");
                    }}
                    onClick={() => {
                      setMode(item.value);
                      setQuery("");
                    }}
                    className={cn(
                      "relative flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[11.5px] font-semibold transition-colors",
                      active ? "text-ink" : "text-muted hover:text-ink",
                    )}
                  >
                    {active ? (
                      <motion.span
                        layoutId="help-mode-pill"
                        className="absolute inset-0 rounded-lg bg-surface shadow-sm"
                        transition={{ type: "spring", stiffness: 400, damping: 34 }}
                      />
                    ) : null}
                    <Icon size={13} className="relative z-10" />
                    <span className="relative z-10">{item.label}</span>
                  </button>
                );
              })}
            </div>

            <div className="relative ml-auto w-full sm:w-[300px]">
              <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-soft" />
              <Input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder={mode === "pages" ? "Search pages…" : mode === "playbooks" ? "Search playbooks…" : "Search lessons…"}
                className="pl-9 pr-8"
                aria-label="Search help content"
              />
              {query ? (
                <button
                  onClick={() => setQuery("")}
                  className="absolute right-2 top-1/2 flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded-full text-muted-soft hover:bg-surface-muted hover:text-ink"
                  aria-label="Clear search"
                >
                  <X size={12} />
                </button>
              ) : null}
            </div>
          </div>

          <AnimatePresence mode="wait" initial={false}>
            {mode === "path" ? (
              <motion.div
                key="path"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.18 }}
                className="grid gap-4 xl:grid-cols-[312px_minmax(0,1fr)]"
              >
                <aside className="space-y-3 xl:sticky xl:top-[76px] xl:self-start">
                  <Rail
                    term={term}
                    selected={selected}
                    openChapter={openChapter}
                    completed={completed}
                    onOpenChapter={setOpenChapter}
                    onSelect={(id) => selectLesson(id, true)}
                    filtered={filteredLessons}
                  />
                  <div className="rounded-2xl border border-line bg-surface/70 p-4">
                    <p className="flex items-center gap-1.5 text-[9px] font-bold uppercase tracking-[0.16em] text-muted-soft">
                      <Lightbulb size={11} />
                      How to use this path
                    </p>
                    <ul className="mt-2 space-y-1.5 text-[10.5px] leading-relaxed text-muted">
                      <li className="flex gap-2"><span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-coral" />Do one lesson per sitting, not the whole path at once.</li>
                      <li className="flex gap-2"><span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-coral" />Open the linked page and try the steps on a lab host.</li>
                      <li className="flex gap-2"><span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-coral" />If you get stuck, the page guide explains each screen on its own.</li>
                    </ul>
                  </div>
                </aside>

                <div ref={lessonRef} className="min-w-0 scroll-mt-[84px]">
                  <LessonPanel
                    lesson={selected}
                    complete={completed.has(selected.id)}
                    prev={prev}
                    next={next}
                    onPrev={() => prev && selectLesson(prev.id, true)}
                    onNext={handleNext}
                    onUnmark={() => {
                      progress.unmarkLesson(selected.id);
                      toast("Marked unfinished", { description: "You can pick it up again later." });
                    }}
                  />
                </div>
              </motion.div>
            ) : null}

            {mode === "pages" ? (
              <motion.div
                key="pages"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.18 }}
                className="space-y-6"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-[11.5px] text-muted">
                    Every page in the console, what it is for, and the first three moves. {term ? `${filteredPages.length} match${filteredPages.length === 1 ? "" : "es"}.` : ""}
                  </p>
                  <Badge tone="muted">{HELP_PAGES.length} pages</Badge>
                </div>
                {PAGE_GROUPS.map((group) => {
                  const pages = filteredPages.filter((page) => page.group === group);
                  if (!pages.length) return null;
                  return (
                    <section key={group}>
                      <div className="mb-2.5 flex items-center gap-2">
                        <h3 className="text-[12px] font-bold uppercase tracking-[0.14em] text-ink-soft">{group}</h3>
                        <span className="h-px flex-1 bg-line" />
                        <span className="text-[9.5px] font-semibold text-muted-soft">{pages.length}</span>
                      </div>
                      <motion.div
                        variants={LIST}
                        initial="hidden"
                        animate="show"
                        className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3"
                      >
                        {pages.map((page) => (
                          <PageGuideCard
                            key={page.href}
                            page={page}
                            expanded={expandedPage === page.href}
                            onToggle={() => setExpandedPage((current) => (current === page.href ? null : page.href))}
                          />
                        ))}
                      </motion.div>
                    </section>
                  );
                })}
                {!filteredPages.length ? (
                  <div className="card p-8">
                    <EmptyState icon={<Search size={20} />} title="No pages match" description="Try a page name such as Servers, Leases, or Backups." />
                  </div>
                ) : null}
              </motion.div>
            ) : null}

            {mode === "playbooks" ? (
              <motion.div
                key="playbooks"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.18 }}
                className="space-y-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-[11.5px] text-muted">Step-by-step checklists for real jobs. Tick a step as you do it; progress is saved locally.</p>
                    <p className="mt-0.5 text-[10px] text-muted-soft">{playbookDone} of {playbookTotal} playbook steps complete</p>
                  </div>
                  <Badge tone="muted">{filteredPlaybooks.length} playbooks</Badge>
                </div>
                <motion.div variants={LIST} initial="hidden" animate="show" className="grid gap-3 lg:grid-cols-2">
                  {filteredPlaybooks.map((playbook) => (
                    <PlaybookCard
                      key={playbook.id}
                      playbook={playbook}
                      done={progress.playbooks[playbook.id] ?? []}
                      expanded={expandedPlaybooks.includes(playbook.id)}
                      onToggle={() => togglePlaybook(playbook.id)}
                      onStep={(index) => progress.togglePlaybookStep(playbook.id, index)}
                      onReset={() => {
                        progress.resetPlaybook(playbook.id);
                        toast("Playbook reset");
                      }}
                    />
                  ))}
                </motion.div>
                {!filteredPlaybooks.length ? (
                  <div className="card p-8">
                    <EmptyState icon={<Search size={20} />} title="No playbooks match" description="Try 'deploy', 'recover', 'connect', or 'lease'." />
                  </div>
                ) : null}
              </motion.div>
            ) : null}
          </AnimatePresence>

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-surface-muted/40 px-4 py-3">
            <p className="text-[10.5px] leading-relaxed text-muted">
              Looking for exact reference detail, a config file, or a migration note? The full documentation set ships with the app and works offline.
            </p>
            <div className="flex flex-wrap gap-2">
              <Link href="/docs">
                <Button variant="secondary" size="sm">
                  <Library size={13} />
                  Open Docs
                </Button>
              </Link>
              <Link href="/ecosystem">
                <Button variant="ghost" size="sm">
                  <Boxes size={13} />
                  Try the demo fleet
                </Button>
              </Link>
            </div>
          </div>
        </div>

        <ConfirmDialog
          open={resetOpen}
          onOpenChange={setResetOpen}
          title="Reset learning progress?"
          description="Completed lessons and playbook checklists will be cleared in this browser. Servers, agents, leases, and settings are untouched."
          confirmLabel="Reset progress"
          danger
          onConfirm={() => {
            progress.reset();
            setSelectedId(HELP_LESSONS[0].id);
            setOpenChapter(HELP_CHAPTERS[0].id);
            setResetOpen(false);
            toast.success("Learning progress reset");
          }}
        />
      </div>
    </MotionConfig>
  );
}
