import { useEffect, useMemo, useState } from "react";
import {
  Check,
  ChefHat,
  Clock,
  Edit3,
  ExternalLink,
  Flame,
  Minus,
  Plus,
  Save,
  Sparkles,
  Timer,
  Trash2,
  Users,
  Wine,
  X,
} from "lucide-react";
import { IngredientAisle, RecipeData, RecipeIngredient, RecipeStep } from "../api/client";
import {
  AISLE_OPTIONS,
  convertStepTemperatures,
  formatMinutes,
  formatScaledIngredient,
  formatTimestamp,
  INGREDIENT_SOURCE_LABELS,
  UnitSystem,
} from "../utils/recipeUnits";
import { RecipeCookModeModal } from "./RecipeCookModeModal";

interface Props {
  title: string;
  recipe: RecipeData;
  isCocktail?: boolean;
  thumbnailUrl?: string | null;
  originalPostUrl?: string;
  platform?: string;
  saving?: boolean;
  onSaveRecipe: (updated: RecipeData) => Promise<void> | void;
}

function emptyIngredient(): RecipeIngredient {
  return {
    group: null,
    amount: null,
    amount_max: null,
    amount_text: null,
    unit: null,
    item: "",
    preparation: null,
    optional: false,
    aisle: "other",
  };
}

function emptyStep(stepNum: number): RecipeStep {
  return {
    step: stepNum,
    group: null,
    text: "",
    timer_minutes: null,
    timestamp_sec: null,
  };
}

export function RecipeDetailSection({
  title,
  recipe,
  isCocktail: isCocktailProp = false,
  thumbnailUrl,
  originalPostUrl,
  platform,
  saving = false,
  onSaveRecipe,
}: Props) {
  const isCocktail = Boolean(
    isCocktailProp ||
      recipe.is_cocktail ||
      recipe.base_spirit ||
      recipe.glassware ||
      recipe.ice ||
      recipe.method ||
      recipe.garnish
  );
  const [scale, setScale] = useState(1);
  const [unitSystem, setUnitSystem] = useState<UnitSystem>("original");
  const [checkedIngredients, setCheckedIngredients] = useState<Set<number>>(new Set());
  const [doneSteps, setDoneSteps] = useState<Set<number>>(new Set());
  const [cookModeOpen, setCookModeOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<RecipeData>(recipe);

  useEffect(() => {
    setDraft(recipe);
    setScale(1);
    setCheckedIngredients(new Set());
    setDoneSteps(new Set());
    setEditing(false);
  }, [recipe]);

  const baseServings = recipe.servings && recipe.servings > 0 ? recipe.servings : null;
  const displayServings = baseServings ? Math.round(baseServings * scale * 10) / 10 : null;

  function adjustServings(delta: number) {
    if (!baseServings) return;
    const current = Math.max(0.5, baseServings * scale);
    const nextServings = Math.max(1, Math.round(current) + delta);
    setScale(nextServings / baseServings);
  }

  function toggleIngredient(idx: number) {
    setCheckedIngredients((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });
  }

  function toggleStep(idx: number) {
    setDoneSteps((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });
  }

  const groupedIngredients = useMemo(() => {
    const groups: Array<{
      name: string | null;
      entries: Array<{ idx: number; ing: RecipeIngredient }>;
    }> = [];
    (recipe.ingredients || []).forEach((ing, idx) => {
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

  function timestampHref(sec?: number | null): string | null {
    if (sec == null || !originalPostUrl || platform !== "youtube") return null;
    const sep = originalPostUrl.includes("?") ? "&" : "?";
    return `${originalPostUrl}${sep}t=${sec}`;
  }

  async function handleSaveDraft() {
    const cleanedIngredients = draft.ingredients
      .map((ing) => ({
        ...ing,
        item: ing.item.trim(),
        unit: ing.unit?.trim() || null,
        preparation: ing.preparation?.trim() || null,
        group: ing.group?.trim() || null,
        amount_text: ing.amount_text?.trim() || null,
      }))
      .filter((ing) => ing.item.length > 0);

    const cleanedSteps = draft.instructions
      .map((st) => ({
        ...st,
        text: st.text.trim(),
        group: st.group?.trim() || null,
      }))
      .filter((st) => st.text.length > 0)
      .map((st, idx) => ({ ...st, step: idx + 1 }));

    const cleanedNotes = (draft.notes || []).map((n) => n.trim()).filter(Boolean);

    await onSaveRecipe({
      ...draft,
      ingredients: cleanedIngredients,
      instructions: cleanedSteps,
      notes: cleanedNotes,
    });
    setEditing(false);
  }

  const totalTime =
    recipe.total_time_minutes ||
    ((recipe.prep_time_minutes || 0) + (recipe.cook_time_minutes || 0) || null);

  return (
    <div className="space-y-4 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
      {thumbnailUrl && (
        <div className="overflow-hidden rounded-lg border border-slate-200 bg-slate-100">
          <img src={thumbnailUrl} alt={title} className="h-44 w-full object-cover" />
        </div>
      )}

      {/* Header metadata badges */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          {totalTime && (
            <span className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 font-medium text-slate-700 border border-slate-200">
              <Clock className="h-3.5 w-3.5 text-slate-400" />
              {formatMinutes(totalTime)}
              {(recipe.prep_time_minutes || recipe.cook_time_minutes) && (
                <span className="text-slate-400">
                  ({[
                    recipe.prep_time_minutes ? `prep ${formatMinutes(recipe.prep_time_minutes)}` : null,
                    recipe.cook_time_minutes ? `cook ${formatMinutes(recipe.cook_time_minutes)}` : null,
                  ]
                    .filter(Boolean)
                    .join(", ")})
                </span>
              )}
            </span>
          )}
          {recipe.base_spirit && (
            <span className="inline-flex items-center gap-1 rounded-full bg-purple-50 px-2.5 py-1 font-medium text-purple-800 border border-purple-200">
              <Wine className="h-3 w-3" /> {recipe.base_spirit}
            </span>
          )}
          {recipe.method && (
            <span className="rounded-full bg-indigo-50 px-2.5 py-1 font-medium text-indigo-800 border border-indigo-200">
              {recipe.method}
            </span>
          )}
          {recipe.glassware && (
            <span className="rounded-full bg-teal-50 px-2.5 py-1 font-medium text-teal-800 border border-teal-200">
              {recipe.glassware}
            </span>
          )}
          {recipe.ice && (
            <span className="rounded-full bg-cyan-50 px-2.5 py-1 font-medium text-cyan-800 border border-cyan-200">
              Ice: {recipe.ice}
            </span>
          )}
          {recipe.abv_percent != null && (
            <span className="rounded-full bg-rose-50 px-2.5 py-1 font-medium text-rose-800 border border-rose-200">
              ~{recipe.abv_percent}% ABV
            </span>
          )}
          {recipe.cuisine && (
            <span className="rounded-full bg-amber-50 px-2.5 py-1 font-medium text-amber-800 border border-amber-200">
              {recipe.cuisine}
            </span>
          )}
          {recipe.course && (
            <span className="rounded-full bg-sky-50 px-2.5 py-1 font-medium text-sky-800 border border-sky-200 capitalize">
              {recipe.course}
            </span>
          )}
          {recipe.difficulty && (
            <span className="rounded-full bg-slate-100 px-2.5 py-1 font-medium text-slate-700 capitalize">
              {recipe.difficulty}
            </span>
          )}
          {recipe.ingredient_source && (
            <span className="rounded-full bg-violet-50 px-2.5 py-1 text-[11px] font-medium text-violet-700 border border-violet-200">
              Source: {INGREDIENT_SOURCE_LABELS[recipe.ingredient_source] || recipe.ingredient_source}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {!editing && (
            <button
              type="button"
              onClick={() => setCookModeOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
            >
              {isCocktail ? (
                <>
                  <Wine className="h-3.5 w-3.5" /> Bar Mode
                </>
              ) : (
                <>
                  <ChefHat className="h-3.5 w-3.5" /> Cook Mode
                </>
              )}
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              if (editing) {
                setDraft(recipe);
                setEditing(false);
              } else {
                setDraft(recipe);
                setEditing(true);
              }
            }}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            {editing ? (
              <>
                <X className="h-3.5 w-3.5" /> Cancel
              </>
            ) : (
              <>
                <Edit3 className="h-3.5 w-3.5" /> Edit Recipe
              </>
            )}
          </button>
        </div>
      </div>

      {editing ? (
        /* Structured Recipe Editor */
        <div className="space-y-4 rounded-lg border border-slate-200 bg-white p-3.5 text-xs">
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            <label className="space-y-1">
              <span className="font-medium text-slate-500">Servings</span>
              <input
                type="number"
                step="0.5"
                min="0"
                value={draft.servings ?? ""}
                onChange={(e) =>
                  setDraft({ ...draft, servings: e.target.value ? Number(e.target.value) : null })
                }
                className="w-full rounded border border-slate-200 px-2 py-1"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-500">Yield unit</span>
              <input
                value={draft.servings_unit ?? ""}
                placeholder="servings"
                onChange={(e) => setDraft({ ...draft, servings_unit: e.target.value || null })}
                className="w-full rounded border border-slate-200 px-2 py-1"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-500">Prep (min)</span>
              <input
                type="number"
                min="0"
                value={draft.prep_time_minutes ?? ""}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    prep_time_minutes: e.target.value ? Number(e.target.value) : null,
                  })
                }
                className="w-full rounded border border-slate-200 px-2 py-1"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-500">Cook (min)</span>
              <input
                type="number"
                min="0"
                value={draft.cook_time_minutes ?? ""}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    cook_time_minutes: e.target.value ? Number(e.target.value) : null,
                  })
                }
                className="w-full rounded border border-slate-200 px-2 py-1"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-500">Total (min)</span>
              <input
                type="number"
                min="0"
                value={draft.total_time_minutes ?? ""}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    total_time_minutes: e.target.value ? Number(e.target.value) : null,
                  })
                }
                className="w-full rounded border border-slate-200 px-2 py-1"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-500">Cuisine</span>
              <input
                value={draft.cuisine ?? ""}
                placeholder="Italian"
                onChange={(e) => setDraft({ ...draft, cuisine: e.target.value || null })}
                className="w-full rounded border border-slate-200 px-2 py-1"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-500">Course</span>
              <input
                value={draft.course ?? ""}
                placeholder="dinner"
                onChange={(e) => setDraft({ ...draft, course: e.target.value || null })}
                className="w-full rounded border border-slate-200 px-2 py-1"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-500">Difficulty</span>
              <select
                value={draft.difficulty ?? ""}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    difficulty: (e.target.value || null) as RecipeData["difficulty"],
                  })
                }
                className="w-full rounded border border-slate-200 px-2 py-1"
              >
                <option value="">—</option>
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            </label>
          </div>

          <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-2.5">
            <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={Boolean(draft.is_cocktail || isCocktail)}
                onChange={(e) => setDraft({ ...draft, is_cocktail: e.target.checked })}
              />
              Cocktail / drink specs (uses fluid oz ↔ ml bar math)
            </label>
            {(draft.is_cocktail || isCocktail) && (
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                <label className="space-y-0.5">
                  <span className="text-[11px] text-slate-500">Base Spirit</span>
                  <input
                    placeholder="Gin, Bourbon, Mezcal..."
                    value={draft.base_spirit ?? ""}
                    onChange={(e) => setDraft({ ...draft, base_spirit: e.target.value || null })}
                    className="w-full rounded border border-slate-200 bg-white px-2 py-1"
                  />
                </label>
                <label className="space-y-0.5">
                  <span className="text-[11px] text-slate-500">Method</span>
                  <input
                    placeholder="Shaken, Stirred, Built..."
                    value={draft.method ?? ""}
                    onChange={(e) => setDraft({ ...draft, method: e.target.value || null })}
                    className="w-full rounded border border-slate-200 bg-white px-2 py-1"
                  />
                </label>
                <label className="space-y-0.5">
                  <span className="text-[11px] text-slate-500">Glassware</span>
                  <input
                    placeholder="Coupe, Rocks, Highball..."
                    value={draft.glassware ?? ""}
                    onChange={(e) => setDraft({ ...draft, glassware: e.target.value || null })}
                    className="w-full rounded border border-slate-200 bg-white px-2 py-1"
                  />
                </label>
                <label className="space-y-0.5">
                  <span className="text-[11px] text-slate-500">Ice</span>
                  <input
                    placeholder="Large cube, Crushed, Up..."
                    value={draft.ice ?? ""}
                    onChange={(e) => setDraft({ ...draft, ice: e.target.value || null })}
                    className="w-full rounded border border-slate-200 bg-white px-2 py-1"
                  />
                </label>
                <label className="space-y-0.5">
                  <span className="text-[11px] text-slate-500">Garnish</span>
                  <input
                    placeholder="Expressed orange peel..."
                    value={draft.garnish ?? ""}
                    onChange={(e) => setDraft({ ...draft, garnish: e.target.value || null })}
                    className="w-full rounded border border-slate-200 bg-white px-2 py-1"
                  />
                </label>
                <label className="space-y-0.5">
                  <span className="text-[11px] text-slate-500">Est. ABV (%)</span>
                  <input
                    type="number"
                    step="0.5"
                    min="0"
                    max="100"
                    value={draft.abv_percent ?? ""}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        abv_percent: e.target.value === "" ? null : Number(e.target.value),
                      })
                    }
                    className="w-full rounded border border-slate-200 bg-white px-2 py-1"
                  />
                </label>
              </div>
            )}
          </div>

          {/* Structured Ingredients Editor */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-700">
                Ingredients ({draft.ingredients.length})
              </span>
              <button
                type="button"
                onClick={() =>
                  setDraft({ ...draft, ingredients: [...draft.ingredients, emptyIngredient()] })
                }
                className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
              >
                <Plus className="h-3 w-3" /> Add Ingredient
              </button>
            </div>
            <div className="space-y-2">
              {draft.ingredients.map((ing, idx) => (
                <div
                  key={idx}
                  className="grid grid-cols-12 items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 p-2"
                >
                  <input
                    aria-label={`Ingredient ${idx + 1} amount`}
                    type="number"
                    step="any"
                    placeholder="Qty"
                    value={ing.amount ?? ""}
                    onChange={(e) => {
                      const next = [...draft.ingredients];
                      next[idx] = {
                        ...ing,
                        amount: e.target.value === "" ? null : Number(e.target.value),
                      };
                      setDraft({ ...draft, ingredients: next });
                    }}
                    className="col-span-2 rounded border border-slate-200 bg-white px-1.5 py-1"
                  />
                  <input
                    aria-label={`Ingredient ${idx + 1} unit`}
                    placeholder="Unit"
                    value={ing.unit ?? ""}
                    onChange={(e) => {
                      const next = [...draft.ingredients];
                      next[idx] = { ...ing, unit: e.target.value || null };
                      setDraft({ ...draft, ingredients: next });
                    }}
                    className="col-span-2 rounded border border-slate-200 bg-white px-1.5 py-1"
                  />
                  <input
                    aria-label={`Ingredient ${idx + 1} name`}
                    placeholder="Ingredient name *"
                    value={ing.item}
                    onChange={(e) => {
                      const next = [...draft.ingredients];
                      next[idx] = { ...ing, item: e.target.value };
                      setDraft({ ...draft, ingredients: next });
                    }}
                    className="col-span-4 rounded border border-slate-200 bg-white px-1.5 py-1 font-medium"
                  />
                  <input
                    aria-label={`Ingredient ${idx + 1} preparation`}
                    placeholder="Prep (diced...)"
                    value={ing.preparation ?? ""}
                    onChange={(e) => {
                      const next = [...draft.ingredients];
                      next[idx] = { ...ing, preparation: e.target.value || null };
                      setDraft({ ...draft, ingredients: next });
                    }}
                    className="col-span-3 rounded border border-slate-200 bg-white px-1.5 py-1"
                  />
                  <button
                    type="button"
                    aria-label={`Remove ingredient ${idx + 1}`}
                    onClick={() =>
                      setDraft({
                        ...draft,
                        ingredients: draft.ingredients.filter((_, i) => i !== idx),
                      })
                    }
                    className="col-span-1 flex justify-center rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                  <input
                    aria-label={`Ingredient ${idx + 1} group`}
                    placeholder="Section (e.g. Sauce)"
                    value={ing.group ?? ""}
                    onChange={(e) => {
                      const next = [...draft.ingredients];
                      next[idx] = { ...ing, group: e.target.value || null };
                      setDraft({ ...draft, ingredients: next });
                    }}
                    className="col-span-5 rounded border border-slate-200 bg-white px-1.5 py-1 text-[11px]"
                  />
                  <select
                    aria-label={`Ingredient ${idx + 1} aisle`}
                    value={ing.aisle || "other"}
                    onChange={(e) => {
                      const next = [...draft.ingredients];
                      next[idx] = { ...ing, aisle: e.target.value as IngredientAisle };
                      setDraft({ ...draft, ingredients: next });
                    }}
                    className="col-span-4 rounded border border-slate-200 bg-white px-1.5 py-1 text-[11px]"
                  >
                    {AISLE_OPTIONS.map((a) => (
                      <option key={a.value} value={a.value}>
                        {a.label}
                      </option>
                    ))}
                  </select>
                  <label className="col-span-3 flex items-center gap-1 text-[11px] text-slate-600">
                    <input
                      type="checkbox"
                      checked={Boolean(ing.optional)}
                      onChange={(e) => {
                        const next = [...draft.ingredients];
                        next[idx] = { ...ing, optional: e.target.checked };
                        setDraft({ ...draft, ingredients: next });
                      }}
                    />
                    Optional
                  </label>
                </div>
              ))}
            </div>
          </div>

          {/* Structured Steps Editor */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-700">
                Instructions ({draft.instructions.length})
              </span>
              <button
                type="button"
                onClick={() =>
                  setDraft({
                    ...draft,
                    instructions: [...draft.instructions, emptyStep(draft.instructions.length + 1)],
                  })
                }
                className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
              >
                <Plus className="h-3 w-3" /> Add Step
              </button>
            </div>
            <div className="space-y-2">
              {draft.instructions.map((st, idx) => (
                <div
                  key={idx}
                  className="space-y-1.5 rounded-lg border border-slate-200 bg-slate-50 p-2"
                >
                  <div className="flex items-center gap-2">
                    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-200 text-[11px] font-bold text-slate-700">
                      {idx + 1}
                    </span>
                    <input
                      placeholder="Section (optional)"
                      value={st.group ?? ""}
                      onChange={(e) => {
                        const next = [...draft.instructions];
                        next[idx] = { ...st, group: e.target.value || null };
                        setDraft({ ...draft, instructions: next });
                      }}
                      className="w-36 rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[11px]"
                    />
                    <input
                      type="number"
                      step="any"
                      min="0"
                      placeholder="Timer (min)"
                      value={st.timer_minutes ?? ""}
                      onChange={(e) => {
                        const next = [...draft.instructions];
                        next[idx] = {
                          ...st,
                          timer_minutes: e.target.value ? Number(e.target.value) : null,
                        };
                        setDraft({ ...draft, instructions: next });
                      }}
                      className="w-24 rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[11px]"
                    />
                    <button
                      type="button"
                      aria-label={`Remove step ${idx + 1}`}
                      onClick={() =>
                        setDraft({
                          ...draft,
                          instructions: draft.instructions
                            .filter((_, i) => i !== idx)
                            .map((s, i) => ({ ...s, step: i + 1 })),
                        })
                      }
                      className="ml-auto rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <textarea
                    rows={2}
                    value={st.text}
                    onChange={(e) => {
                      const next = [...draft.instructions];
                      next[idx] = { ...st, text: e.target.value };
                      setDraft({ ...draft, instructions: next });
                    }}
                    className="w-full rounded border border-slate-200 bg-white px-2 py-1"
                  />
                </div>
              ))}
            </div>
          </div>

          {/* Nutrition Editor */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-700">Nutrition (per serving)</span>
              <label className="flex items-center gap-1.5 text-[11px] text-slate-600">
                <input
                  type="checkbox"
                  checked={draft.nutrition?.estimated ?? true}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      nutrition: { ...(draft.nutrition || {}), estimated: e.target.checked },
                    })
                  }
                />
                Estimated
              </label>
            </div>
            <div className="grid grid-cols-4 gap-2">
              {(
                [
                  ["calories", "Calories"],
                  ["protein_g", "Protein (g)"],
                  ["carbs_g", "Carbs (g)"],
                  ["fat_g", "Fat (g)"],
                ] as const
              ).map(([field, label]) => (
                <label key={field} className="space-y-0.5">
                  <span className="text-[11px] text-slate-500">{label}</span>
                  <input
                    type="number"
                    min="0"
                    step={field === "calories" ? "1" : "0.1"}
                    value={draft.nutrition?.[field] ?? ""}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        nutrition: {
                          ...(draft.nutrition || { estimated: true, per_serving: true }),
                          [field]: e.target.value === "" ? null : Number(e.target.value),
                        },
                      })
                    }
                    className="w-full rounded border border-slate-200 px-2 py-1"
                  />
                </label>
              ))}
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={() => {
                setDraft(recipe);
                setEditing(false);
              }}
              className="rounded-lg border border-slate-200 px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={handleSaveDraft}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" /> Save Recipe
            </button>
          </div>
        </div>
      ) : (
        /* Interactive Recipe Reader */
        <>
          {recipe.garnish && (
            <div className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 text-xs text-amber-900">
              <Sparkles className="h-3.5 w-3.5 shrink-0 text-amber-600" />
              <span>
                <strong>Garnish:</strong> {recipe.garnish}
              </span>
            </div>
          )}

          {/* Scaling + Units toolbar */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1 font-medium text-slate-600">
                <Users className="h-3.5 w-3.5 text-slate-400" />
                {displayServings ? (
                  <span>
                    {displayServings}{" "}
                    {recipe.servings_unit || (isCocktail ? (displayServings === 1 ? "cocktail" : "cocktails") : "servings")}
                  </span>
                ) : (
                  <span>Scale: {scale}×</span>
                )}
              </span>
              {baseServings && (
                <div className="inline-flex items-center rounded-md border border-slate-200">
                  <button
                    type="button"
                    aria-label="Decrease servings"
                    onClick={() => adjustServings(-1)}
                    className="px-1.5 py-1 text-slate-600 hover:bg-slate-100"
                  >
                    <Minus className="h-3 w-3" />
                  </button>
                  <button
                    type="button"
                    aria-label="Increase servings"
                    onClick={() => adjustServings(1)}
                    className="border-l border-slate-200 px-1.5 py-1 text-slate-600 hover:bg-slate-100"
                  >
                    <Plus className="h-3 w-3" />
                  </button>
                </div>
              )}
              <div className="inline-flex rounded-md border border-slate-200 bg-slate-50 p-0.5 text-[11px]">
                {(isCocktail ? [1, 2, 4, 8] : [0.5, 1, 2]).map((mult) => (
                  <button
                    key={mult}
                    type="button"
                    onClick={() => setScale(mult)}
                    className={`rounded px-1.5 py-0.5 font-medium ${
                      Math.abs(scale - mult) < 0.01
                        ? "bg-slate-900 text-white"
                        : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    {mult === 0.5 ? "½×" : `${mult}×`}
                  </button>
                ))}
              </div>
            </div>

            <div
              role="group"
              aria-label="Measurement units"
              className="inline-flex rounded-md border border-slate-200 bg-slate-50 p-0.5 text-[11px]"
            >
              {(
                [
                  ["original", "Original"],
                  ["us", "US"],
                  ["metric", "Metric"],
                ] as const
              ).map(([sys, label]) => (
                <button
                  key={sys}
                  type="button"
                  onClick={() => setUnitSystem(sys)}
                  className={`rounded px-2 py-0.5 font-medium ${
                    unitSystem === sys
                      ? "bg-slate-900 text-white"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* Ingredients */}
          <div className="rounded-lg border border-slate-200 bg-white p-3.5">
            <h4 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Ingredients ({recipe.ingredients.length})
            </h4>
            {recipe.ingredients.length === 0 ? (
              <p className="text-xs italic text-slate-400">
                No ingredients extracted yet — click Edit Recipe to add them.
              </p>
            ) : (
              <div className="space-y-3">
                {groupedIngredients.map((group, gIdx) => (
                  <div key={gIdx} className="space-y-1.5">
                    {group.name && (
                      <div className="text-xs font-semibold text-slate-700">{group.name}</div>
                    )}
                    <ul className="divide-y divide-slate-100">
                      {group.entries.map(({ idx, ing }) => {
                        const checked = checkedIngredients.has(idx);
                        const fmt = formatScaledIngredient(ing, scale, unitSystem, isCocktail);
                        const qtyStr = [fmt.quantityText, fmt.unit].filter(Boolean).join(" ");
                        return (
                          <li key={idx} className="py-1.5">
                            <button
                              type="button"
                              onClick={() => toggleIngredient(idx)}
                              className={`flex w-full items-start gap-2.5 text-left text-xs ${
                                checked ? "text-slate-400 line-through" : "text-slate-800"
                              }`}
                            >
                              <span
                                className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border ${
                                  checked
                                    ? "border-emerald-500 bg-emerald-500 text-white"
                                    : "border-slate-300"
                                }`}
                              >
                                {checked && <Check className="h-3 w-3" />}
                              </span>
                              <span className="min-w-[4.5rem] shrink-0 font-semibold text-emerald-800 tabular-nums">
                                {qtyStr || "—"}
                              </span>
                              <span className="flex-1">
                                <span className="font-medium text-slate-900">{ing.item}</span>
                                {ing.preparation && (
                                  <span className="text-slate-500">, {ing.preparation}</span>
                                )}
                                {ing.optional && (
                                  <span className="ml-1.5 rounded bg-slate-100 px-1 py-0.5 text-[10px] text-slate-500">
                                    optional
                                  </span>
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
            )}
          </div>

          {/* Instructions */}
          <div className="rounded-lg border border-slate-200 bg-white p-3.5">
            <h4 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Instructions ({recipe.instructions.length})
            </h4>
            {recipe.instructions.length === 0 ? (
              <p className="text-xs italic text-slate-400">
                No steps extracted yet — click Edit Recipe to add them.
              </p>
            ) : (
              <ol className="space-y-2.5">
                {recipe.instructions.map((st, idx) => {
                  const done = doneSteps.has(idx);
                  const tsUrl = timestampHref(st.timestamp_sec);
                  return (
                    <li key={idx} className="space-y-1">
                      {st.group && (idx === 0 || recipe.instructions[idx - 1]?.group !== st.group) && (
                        <div className="pt-1 text-xs font-semibold text-slate-700">{st.group}</div>
                      )}
                      <div className="flex items-start gap-2.5">
                        <button
                          type="button"
                          onClick={() => toggleStep(idx)}
                          aria-label={`Toggle step ${st.step}`}
                          className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold transition ${
                            done
                              ? "bg-emerald-500 text-white"
                              : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                          }`}
                        >
                          {done ? <Check className="h-3 w-3" /> : st.step}
                        </button>
                        <div className="flex-1 text-xs leading-relaxed">
                          <p className={done ? "text-slate-400 line-through" : "text-slate-800"}>
                            {convertStepTemperatures(st.text, unitSystem)}
                          </p>
                          {(st.timer_minutes || tsUrl) && (
                            <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px]">
                              {st.timer_minutes && (
                                <span className="inline-flex items-center gap-1 rounded bg-emerald-50 px-1.5 py-0.5 font-medium text-emerald-700">
                                  <Timer className="h-3 w-3" /> {st.timer_minutes} min
                                </span>
                              )}
                              {tsUrl && (
                                <a
                                  href={tsUrl}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-1 text-sky-700 hover:underline"
                                >
                                  {formatTimestamp(st.timestamp_sec)}
                                  <ExternalLink className="h-2.5 w-2.5" />
                                </a>
                              )}
                            </div>
                          )}
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ol>
            )}
          </div>

          {/* Nutrition / Macros */}
          {recipe.nutrition &&
            (recipe.nutrition.calories != null ||
              recipe.nutrition.protein_g != null ||
              recipe.nutrition.carbs_g != null ||
              recipe.nutrition.fat_g != null) && (
              <div className="rounded-lg border border-slate-200 bg-white p-3.5">
                <div className="mb-2 flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                    <Flame className="h-3.5 w-3.5 text-orange-500" />
                    Nutrition ({recipe.nutrition.per_serving === false ? "Total" : "Per Serving"})
                  </span>
                  {recipe.nutrition.estimated !== false && (
                    <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800 border border-amber-200">
                      AI Estimated
                    </span>
                  )}
                </div>
                <div className="grid grid-cols-4 gap-2 text-center">
                  <div className="rounded-lg bg-slate-50 p-2">
                    <div className="text-sm font-bold text-slate-900 tabular-nums">
                      {recipe.nutrition.calories ?? "—"}
                    </div>
                    <div className="text-[10px] text-slate-500">Calories</div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2">
                    <div className="text-sm font-bold text-slate-900 tabular-nums">
                      {recipe.nutrition.protein_g != null ? `${recipe.nutrition.protein_g}g` : "—"}
                    </div>
                    <div className="text-[10px] text-slate-500">Protein</div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2">
                    <div className="text-sm font-bold text-slate-900 tabular-nums">
                      {recipe.nutrition.carbs_g != null ? `${recipe.nutrition.carbs_g}g` : "—"}
                    </div>
                    <div className="text-[10px] text-slate-500">Carbs</div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2">
                    <div className="text-sm font-bold text-slate-900 tabular-nums">
                      {recipe.nutrition.fat_g != null ? `${recipe.nutrition.fat_g}g` : "—"}
                    </div>
                    <div className="text-[10px] text-slate-500">Fat</div>
                  </div>
                </div>
                {(recipe.nutrition.fiber_g != null ||
                  recipe.nutrition.sugar_g != null ||
                  recipe.nutrition.sodium_mg != null) && (
                  <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-slate-500">
                    {recipe.nutrition.fiber_g != null && <span>Fiber: {recipe.nutrition.fiber_g}g</span>}
                    {recipe.nutrition.sugar_g != null && <span>Sugar: {recipe.nutrition.sugar_g}g</span>}
                    {recipe.nutrition.sodium_mg != null && (
                      <span>Sodium: {recipe.nutrition.sodium_mg}mg</span>
                    )}
                  </div>
                )}
              </div>
            )}

          {/* Notes */}
          {recipe.notes && recipe.notes.length > 0 && (
            <div className="rounded-lg border border-slate-200 bg-white p-3.5 text-xs">
              <h4 className="mb-1.5 font-semibold uppercase tracking-wider text-slate-500">
                Chef Notes
              </h4>
              <ul className="list-disc space-y-1 pl-4 text-slate-700">
                {recipe.notes.map((n, idx) => (
                  <li key={idx}>{n}</li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}

      {cookModeOpen && (
        <RecipeCookModeModal
          title={title}
          recipe={recipe}
          isCocktail={isCocktail}
          scale={scale}
          unitSystem={unitSystem}
          checkedIngredients={checkedIngredients}
          onToggleIngredient={toggleIngredient}
          originalPostUrl={originalPostUrl}
          platform={platform}
          onClose={() => setCookModeOpen(false)}
        />
      )}
    </div>
  );
}
