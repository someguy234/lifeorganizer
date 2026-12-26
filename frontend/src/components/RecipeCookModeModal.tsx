import { useEffect, useMemo, useState } from "react";
import {
  Check,
  ChefHat,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  List,
  Pause,
  Play,
  RotateCcw,
  Sun,
  Timer,
  X,
} from "lucide-react";
import { RecipeData } from "../api/client";
import {
  convertStepTemperatures,
  formatScaledIngredient,
  formatTimestamp,
  UnitSystem,
} from "../utils/recipeUnits";

interface Props {
  title: string;
  recipe: RecipeData;
  isCocktail?: boolean;
  scale: number;
  unitSystem: UnitSystem;
  checkedIngredients: Set<number>;
  onToggleIngredient: (index: number) => void;
  originalPostUrl?: string;
  platform?: string;
  onClose: () => void;
}

function formatCountdown(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  if (hrs > 0) {
    return `${hrs}:${mins.toString().padStart(2, "0")}:${rem.toString().padStart(2, "0")}`;
  }
  return `${mins}:${rem.toString().padStart(2, "0")}`;
}

export function RecipeCookModeModal({
  title,
  recipe,
  isCocktail = false,
  scale,
  unitSystem,
  checkedIngredients,
  onToggleIngredient,
  originalPostUrl,
  platform,
  onClose,
}: Props) {
  const steps = recipe.instructions || [];
  const [stepIdx, setStepIdx] = useState(0);
  const [showAllSteps, setShowAllSteps] = useState(false);
  const [mobileTab, setMobileTab] = useState<"steps" | "ingredients">("steps");
  const [completedSteps, setCompletedSteps] = useState<Set<number>>(new Set());
  const [wakeLockActive, setWakeLockActive] = useState(false);

  const [timerLabel, setTimerLabel] = useState<string | null>(null);
  const [timerTotalSec, setTimerTotalSec] = useState(0);
  const [timerRemainingSec, setTimerRemainingSec] = useState(0);
  const [timerRunning, setTimerRunning] = useState(false);

  // Request Screen Wake Lock while Cook Mode is open
  useEffect(() => {
    let sentinel: WakeLockSentinel | null = null;
    let cancelled = false;

    async function acquire() {
      if (!("wakeLock" in navigator) || !navigator.wakeLock) return;
      try {
        const lock = await navigator.wakeLock.request("screen");
        if (cancelled) {
          lock.release().catch(() => {});
          return;
        }
        sentinel = lock;
        setWakeLockActive(true);
      } catch {
        setWakeLockActive(false);
      }
    }

    acquire();

    function onVisibility() {
      if (document.visibilityState === "visible") {
        acquire();
      }
    }
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      cancelled = true;
      document.removeEventListener("visibilitychange", onVisibility);
      sentinel?.release().catch(() => {});
    };
  }, []);

  // Keyboard navigation
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        onClose();
      } else if (!showAllSteps && e.key === "ArrowRight" && stepIdx < steps.length - 1) {
        setStepIdx((i) => i + 1);
      } else if (!showAllSteps && e.key === "ArrowLeft" && stepIdx > 0) {
        setStepIdx((i) => i - 1);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose, showAllSteps, stepIdx, steps.length]);

  // Active countdown timer tick
  useEffect(() => {
    if (!timerRunning || timerRemainingSec <= 0) return;
    const id = window.setInterval(() => {
      setTimerRemainingSec((prev) => {
        if (prev <= 1) {
          setTimerRunning(false);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [timerRunning, timerRemainingSec]);

  function startTimer(minutes: number, label: string) {
    const secs = Math.max(1, Math.round(minutes * 60));
    setTimerLabel(label);
    setTimerTotalSec(secs);
    setTimerRemainingSec(secs);
    setTimerRunning(true);
  }

  function toggleCompleted(idx: number) {
    setCompletedSteps((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });
  }

  const groupedIngredients = useMemo(() => {
    const groups: Array<{ name: string | null; entries: Array<{ idx: number; ing: RecipeData["ingredients"][number] }> }> = [];
    recipe.ingredients.forEach((ing, idx) => {
      const gName = ing.group || null;
      const last = groups[groups.length - 1];
      if (!last || last.name !== gName) {
        groups.push({ name: gName, entries: [{ idx, ing }] });
      } else {
        last.entries.push({ idx, ing });
      }
    });
    return groups;
  }, [recipe.ingredients]);

  const currentStep = steps[stepIdx];
  const scaledServings = recipe.servings ? Math.round(recipe.servings * scale * 10) / 10 : null;

  function timestampHref(sec?: number | null): string | null {
    if (sec == null || !originalPostUrl || platform !== "youtube") return null;
    const sep = originalPostUrl.includes("?") ? "&" : "?";
    return `${originalPostUrl}${sep}t=${sec}`;
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Cook Mode: ${title}`}
      className="fixed inset-0 z-50 flex flex-col bg-slate-950 text-slate-50"
    >
      {/* Top Bar */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-5 py-3.5">
        <div className="flex items-center gap-3 min-w-0">
          <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-emerald-500/20 text-emerald-300">
            <ChefHat className="h-5 w-5" />
          </span>
          <div className="min-w-0">
            <h2 className="truncate text-lg font-semibold text-white">{title}</h2>
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
              {scaledServings && (
                <span>
                  {scaledServings} {recipe.servings_unit || (isCocktail ? "cocktails" : "servings")}
                </span>
              )}
              {isCocktail && recipe.method && <span>· {recipe.method}</span>}
              {isCocktail && recipe.glassware && <span>· {recipe.glassware}</span>}
              {isCocktail && recipe.garnish && <span>· Garnish: {recipe.garnish}</span>}
              {unitSystem !== "original" && (
                <span className="rounded bg-slate-800 px-1.5 py-0.5 uppercase text-slate-200">
                  {unitSystem}
                </span>
              )}
              {wakeLockActive && (
                <span className="inline-flex items-center gap-1 text-emerald-300">
                  <Sun className="h-3 w-3" /> Screen awake
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {timerLabel && (
            <div
              className={`flex items-center gap-2 rounded-lg border px-3 py-1.5 text-sm font-mono ${
                timerRemainingSec === 0
                  ? "animate-pulse border-amber-400 bg-amber-500/20 text-amber-200"
                  : "border-slate-700 bg-slate-900 text-emerald-300"
              }`}
            >
              <Timer className="h-4 w-4" />
              <span>{timerRemainingSec === 0 ? "Done!" : formatCountdown(timerRemainingSec)}</span>
              <span className="hidden text-xs font-sans text-slate-400 sm:inline">{timerLabel}</span>
              <button
                type="button"
                aria-label={timerRunning ? "Pause timer" : "Resume timer"}
                onClick={() => setTimerRunning((r) => !r)}
                className="rounded p-1 hover:bg-slate-800"
              >
                {timerRunning ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              </button>
              <button
                type="button"
                aria-label="Reset timer"
                onClick={() => {
                  setTimerRemainingSec(timerTotalSec);
                  setTimerRunning(false);
                }}
                className="rounded p-1 hover:bg-slate-800"
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                aria-label="Dismiss timer"
                onClick={() => {
                  setTimerLabel(null);
                  setTimerRunning(false);
                }}
                className="rounded p-1 hover:bg-slate-800"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          <button
            type="button"
            onClick={() => setShowAllSteps((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <List className="h-3.5 w-3.5" />
            {showAllSteps ? "Focus Step" : "All Steps"}
          </button>

          <button
            type="button"
            onClick={onClose}
            aria-label="Exit Cook Mode"
            className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-700"
          >
            <X className="h-4 w-4" /> Exit
          </button>
        </div>
      </header>

      {/* Mobile tab switcher */}
      <div className="flex border-b border-slate-800 md:hidden">
        <button
          type="button"
          onClick={() => setMobileTab("steps")}
          className={`flex-1 py-2.5 text-sm font-medium ${
            mobileTab === "steps"
              ? "border-b-2 border-emerald-400 text-white"
              : "text-slate-400"
          }`}
        >
          Steps ({steps.length})
        </button>
        <button
          type="button"
          onClick={() => setMobileTab("ingredients")}
          className={`flex-1 py-2.5 text-sm font-medium ${
            mobileTab === "ingredients"
              ? "border-b-2 border-emerald-400 text-white"
              : "text-slate-400"
          }`}
        >
          Ingredients ({recipe.ingredients.length})
        </button>
      </div>

      {/* Main Content */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* Ingredients column */}
        <aside
          className={`w-full overflow-y-auto border-r border-slate-800 p-5 md:block md:w-80 lg:w-96 ${
            mobileTab === "ingredients" ? "block" : "hidden"
          }`}
        >
          <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
            Ingredients ({recipe.ingredients.length})
          </h3>
          <div className="space-y-4">
            {groupedIngredients.map((group, gIdx) => (
              <div key={gIdx} className="space-y-2">
                {group.name && (
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-emerald-400">
                    {group.name}
                  </h4>
                )}
                <ul className="space-y-2">
                  {group.entries.map(({ idx, ing }) => {
                    const checked = checkedIngredients.has(idx);
                    const fmt = formatScaledIngredient(ing, scale, unitSystem, isCocktail);
                    return (
                      <li key={idx}>
                        <button
                          type="button"
                          onClick={() => onToggleIngredient(idx)}
                          className={`flex w-full items-start gap-3 rounded-lg p-2 text-left transition ${
                            checked
                              ? "bg-slate-900/60 text-slate-500 line-through"
                              : "bg-slate-900 text-slate-100 hover:bg-slate-800"
                          }`}
                        >
                          <span
                            className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded border ${
                              checked
                                ? "border-emerald-500 bg-emerald-500 text-slate-950"
                                : "border-slate-600"
                            }`}
                          >
                            {checked && <Check className="h-3.5 w-3.5" />}
                          </span>
                          <span className="text-sm leading-snug">
                            {(fmt.quantityText || fmt.unit) && (
                              <span className="mr-1.5 font-semibold text-emerald-300 tabular-nums">
                                {[fmt.quantityText, fmt.unit].filter(Boolean).join(" ")}
                              </span>
                            )}
                            <span className="font-medium">{ing.item}</span>
                            {ing.preparation && (
                              <span className="text-slate-400">, {ing.preparation}</span>
                            )}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
          </div>
        </aside>

        {/* Steps pane */}
        <section
          className={`flex min-w-0 flex-1 flex-col overflow-y-auto p-6 md:flex ${
            mobileTab === "steps" ? "flex" : "hidden"
          }`}
        >
          {steps.length === 0 ? (
            <div className="m-auto text-center text-slate-400">
              No structured steps recorded yet.
            </div>
          ) : showAllSteps ? (
            <div className="mx-auto w-full max-w-3xl space-y-4">
              {steps.map((st, idx) => {
                const done = completedSteps.has(idx);
                const tsUrl = timestampHref(st.timestamp_sec);
                return (
                  <div
                    key={idx}
                    className={`rounded-2xl border p-5 transition ${
                      done
                        ? "border-slate-800 bg-slate-900/40 text-slate-500"
                        : "border-slate-800 bg-slate-900 text-slate-100"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <button
                        type="button"
                        onClick={() => toggleCompleted(idx)}
                        className="flex items-start gap-3 text-left"
                      >
                        <span
                          className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-sm font-bold ${
                            done
                              ? "bg-emerald-500 text-slate-950"
                              : "bg-slate-800 text-emerald-300"
                          }`}
                        >
                          {done ? <Check className="h-4 w-4" /> : st.step}
                        </span>
                        <div>
                          {st.group && (
                            <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-emerald-400">
                              {st.group}
                            </div>
                          )}
                          <p className="text-lg leading-relaxed">
                            {convertStepTemperatures(st.text, unitSystem)}
                          </p>
                        </div>
                      </button>
                    </div>
                    {(st.timer_minutes || tsUrl) && (
                      <div className="mt-3 flex flex-wrap gap-2 pl-10">
                        {st.timer_minutes && (
                          <button
                            type="button"
                            onClick={() => startTimer(st.timer_minutes!, `Step ${st.step}`)}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500/20 px-3 py-1.5 text-xs font-medium text-emerald-200 hover:bg-emerald-500/30"
                          >
                            <Timer className="h-3.5 w-3.5" /> Start {st.timer_minutes} min timer
                          </button>
                        )}
                        {tsUrl && (
                          <a
                            href={tsUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-3 py-1.5 text-xs text-sky-300 hover:bg-slate-700"
                          >
                            Video {formatTimestamp(st.timestamp_sec)} <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col justify-between py-4">
              <div>
                <div className="mb-4 flex items-center justify-between text-xs uppercase tracking-wider text-slate-400">
                  <span>
                    Step {stepIdx + 1} of {steps.length}
                    {currentStep?.group ? ` · ${currentStep.group}` : ""}
                  </span>
                  <div className="h-1.5 w-40 overflow-hidden rounded-full bg-slate-800">
                    <div
                      className="h-full bg-emerald-400 transition-all"
                      style={{ width: `${((stepIdx + 1) / steps.length) * 100}%` }}
                    />
                  </div>
                </div>

                {currentStep && (
                  <div className="rounded-2xl border border-slate-800 bg-slate-900 p-7 sm:p-10">
                    <p className="text-2xl leading-relaxed text-white sm:text-3xl">
                      {convertStepTemperatures(currentStep.text, unitSystem)}
                    </p>
                    <div className="mt-6 flex flex-wrap items-center gap-3">
                      {currentStep.timer_minutes && (
                        <button
                          type="button"
                          onClick={() =>
                            startTimer(currentStep.timer_minutes!, `Step ${currentStep.step}`)
                          }
                          className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-emerald-400"
                        >
                          <Timer className="h-4 w-4" /> Start {currentStep.timer_minutes} min timer
                        </button>
                      )}
                      {timestampHref(currentStep.timestamp_sec) && (
                        <a
                          href={timestampHref(currentStep.timestamp_sec)!}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800 px-4 py-2.5 text-sm text-sky-300 hover:bg-slate-700"
                        >
                          Jump to video {formatTimestamp(currentStep.timestamp_sec)}
                          <ExternalLink className="h-4 w-4" />
                        </a>
                      )}
                    </div>
                  </div>
                )}
              </div>

              <div className="mt-6 flex items-center justify-between gap-4">
                <button
                  type="button"
                  disabled={stepIdx === 0}
                  onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
                  className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-5 py-3 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-30"
                >
                  <ChevronLeft className="h-4 w-4" /> Previous
                </button>
                <button
                  type="button"
                  disabled={stepIdx >= steps.length - 1}
                  onClick={() => setStepIdx((i) => Math.min(steps.length - 1, i + 1))}
                  className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-6 py-3 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-30"
                >
                  Next Step <ChevronRight className="h-4 w-4" />
                </button>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
