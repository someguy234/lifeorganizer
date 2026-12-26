import { IngredientAisle, RecipeIngredient } from "../api/client";

export type UnitSystem = "original" | "us" | "metric";

export const AISLE_OPTIONS: Array<{ value: IngredientAisle; label: string }> = [
  { value: "produce", label: "Produce" },
  { value: "meat_seafood", label: "Meat & Seafood" },
  { value: "dairy_eggs", label: "Dairy & Eggs" },
  { value: "pantry", label: "Pantry" },
  { value: "spices", label: "Spices & Seasoning" },
  { value: "condiments", label: "Condiments & Sauces" },
  { value: "bakery", label: "Bakery" },
  { value: "frozen", label: "Frozen" },
  { value: "beverages", label: "Beverages" },
  { value: "spirits_bar", label: "Spirits & Bar" },
  { value: "other", label: "Other" },
];

export const INGREDIENT_SOURCE_LABELS: Record<string, string> = {
  caption: "Caption",
  comment: "Comment",
  transcript: "Video transcript",
  linked_url: "Linked recipe page",
  mixed: "Multiple sources",
  manual: "Manual entry",
};

const FRACTION_MAP: Array<[number, string]> = [
  [0.125, "⅛"],
  [0.25, "¼"],
  [1 / 3, "⅓"],
  [0.375, "⅜"],
  [0.5, "½"],
  [0.625, "⅝"],
  [2 / 3, "⅔"],
  [0.75, "¾"],
  [0.875, "⅞"],
];

export function formatKitchenAmount(value: number, preferDecimal = false): string {
  if (!Number.isFinite(value) || value <= 0) return "";
  if (preferDecimal) {
    if (value >= 100) return String(Math.round(value));
    if (value >= 10) return String(Math.round(value * 10) / 10);
    return String(Math.round(value * 100) / 100);
  }
  const whole = Math.floor(value);
  const rem = value - whole;
  if (rem < 0.04) return String(whole || 0);
  if (rem > 0.96) return String(whole + 1);
  for (const [frac, glyph] of FRACTION_MAP) {
    if (Math.abs(rem - frac) <= 0.045) {
      return whole > 0 ? `${whole}${glyph}` : glyph;
    }
  }
  const rounded = value >= 10 ? Math.round(value * 10) / 10 : Math.round(value * 100) / 100;
  return String(rounded);
}

type CanonicalUnit =
  | { kind: "volume"; ml: number; system: "us" | "metric"; canonical: string }
  | { kind: "weight"; g: number; system: "us" | "metric"; canonical: string };

const UNIT_TABLE: Record<string, CanonicalUnit> = {
  tsp: { kind: "volume", ml: 4.92892, system: "us", canonical: "tsp" },
  teaspoon: { kind: "volume", ml: 4.92892, system: "us", canonical: "tsp" },
  teaspoons: { kind: "volume", ml: 4.92892, system: "us", canonical: "tsp" },
  tbsp: { kind: "volume", ml: 14.7868, system: "us", canonical: "tbsp" },
  tbs: { kind: "volume", ml: 14.7868, system: "us", canonical: "tbsp" },
  tablespoon: { kind: "volume", ml: 14.7868, system: "us", canonical: "tbsp" },
  tablespoons: { kind: "volume", ml: 14.7868, system: "us", canonical: "tbsp" },
  "fl oz": { kind: "volume", ml: 29.5735, system: "us", canonical: "fl oz" },
  floz: { kind: "volume", ml: 29.5735, system: "us", canonical: "fl oz" },
  cup: { kind: "volume", ml: 236.588, system: "us", canonical: "cup" },
  cups: { kind: "volume", ml: 236.588, system: "us", canonical: "cup" },
  c: { kind: "volume", ml: 236.588, system: "us", canonical: "cup" },
  pint: { kind: "volume", ml: 473.176, system: "us", canonical: "pint" },
  pints: { kind: "volume", ml: 473.176, system: "us", canonical: "pint" },
  pt: { kind: "volume", ml: 473.176, system: "us", canonical: "pint" },
  quart: { kind: "volume", ml: 946.353, system: "us", canonical: "quart" },
  quarts: { kind: "volume", ml: 946.353, system: "us", canonical: "quart" },
  qt: { kind: "volume", ml: 946.353, system: "us", canonical: "quart" },
  gallon: { kind: "volume", ml: 3785.41, system: "us", canonical: "gal" },
  gallons: { kind: "volume", ml: 3785.41, system: "us", canonical: "gal" },
  gal: { kind: "volume", ml: 3785.41, system: "us", canonical: "gal" },
  ml: { kind: "volume", ml: 1, system: "metric", canonical: "ml" },
  milliliter: { kind: "volume", ml: 1, system: "metric", canonical: "ml" },
  milliliters: { kind: "volume", ml: 1, system: "metric", canonical: "ml" },
  cl: { kind: "volume", ml: 10, system: "metric", canonical: "cl" },
  centiliter: { kind: "volume", ml: 10, system: "metric", canonical: "cl" },
  centiliters: { kind: "volume", ml: 10, system: "metric", canonical: "cl" },
  barspoon: { kind: "volume", ml: 5, system: "us", canonical: "barspoon" },
  barspoons: { kind: "volume", ml: 5, system: "us", canonical: "barspoon" },
  bsp: { kind: "volume", ml: 5, system: "us", canonical: "barspoon" },
  l: { kind: "volume", ml: 1000, system: "metric", canonical: "l" },
  liter: { kind: "volume", ml: 1000, system: "metric", canonical: "l" },
  liters: { kind: "volume", ml: 1000, system: "metric", canonical: "l" },
  litre: { kind: "volume", ml: 1000, system: "metric", canonical: "l" },
  litres: { kind: "volume", ml: 1000, system: "metric", canonical: "l" },

  oz: { kind: "weight", g: 28.3495, system: "us", canonical: "oz" },
  ounce: { kind: "weight", g: 28.3495, system: "us", canonical: "oz" },
  ounces: { kind: "weight", g: 28.3495, system: "us", canonical: "oz" },
  lb: { kind: "weight", g: 453.592, system: "us", canonical: "lb" },
  lbs: { kind: "weight", g: 453.592, system: "us", canonical: "lb" },
  pound: { kind: "weight", g: 453.592, system: "us", canonical: "lb" },
  pounds: { kind: "weight", g: 453.592, system: "us", canonical: "lb" },
  g: { kind: "weight", g: 1, system: "metric", canonical: "g" },
  gram: { kind: "weight", g: 1, system: "metric", canonical: "g" },
  grams: { kind: "weight", g: 1, system: "metric", canonical: "g" },
  kg: { kind: "weight", g: 1000, system: "metric", canonical: "kg" },
  kilogram: { kind: "weight", g: 1000, system: "metric", canonical: "kg" },
  kilograms: { kind: "weight", g: 1000, system: "metric", canonical: "kg" },
};

function normalizeUnitKey(unit?: string | null): string {
  return (unit || "").trim().toLowerCase().replace(/\.$/, "");
}

const BAR_OZ_ML = 30;

function lookupUnitSpec(unit: string | null | undefined, isCocktail: boolean): CanonicalUnit | undefined {
  const key = normalizeUnitKey(unit);
  if (!key) return undefined;
  if (isCocktail && (key === "oz" || key === "ounce" || key === "ounces" || key === "fl oz" || key === "floz")) {
    return { kind: "volume", ml: BAR_OZ_ML, system: "us", canonical: "oz" };
  }
  return UNIT_TABLE[key];
}

function convertValueAndUnit(
  amount: number,
  unit: string | null | undefined,
  system: UnitSystem,
  isCocktail = false
): { amount: number; unit: string | null; isMetric: boolean } {
  const spec = lookupUnitSpec(unit, isCocktail);
  if (!spec || system === "original" || spec.system === system) {
    return {
      amount,
      unit: unit || null,
      isMetric: spec?.system === "metric",
    };
  }

  if (spec.kind === "volume") {
    const totalMl = amount * spec.ml;
    if (system === "metric") {
      if (totalMl >= 1000) {
        return { amount: totalMl / 1000, unit: "l", isMetric: true };
      }
      return { amount: totalMl, unit: "ml", isMetric: true };
    }
    // target: us
    if (isCocktail) {
      if (totalMl < 7) {
        return { amount: totalMl / 5, unit: "barspoon", isMetric: false };
      }
      return { amount: totalMl / BAR_OZ_ML, unit: "oz", isMetric: false };
    }
    if (totalMl >= 59) {
      return { amount: totalMl / 236.588, unit: "cup", isMetric: false };
    }
    if (totalMl >= 14.5) {
      return { amount: totalMl / 14.7868, unit: "tbsp", isMetric: false };
    }
    return { amount: totalMl / 4.92892, unit: "tsp", isMetric: false };
  }

  // weight
  const totalG = amount * spec.g;
  if (system === "metric") {
    if (totalG >= 1000) {
      return { amount: totalG / 1000, unit: "kg", isMetric: true };
    }
    return { amount: totalG, unit: "g", isMetric: true };
  }
  // target: us
  if (totalG >= 453.592) {
    return { amount: totalG / 453.592, unit: "lb", isMetric: false };
  }
  return { amount: totalG / 28.3495, unit: "oz", isMetric: false };
}

export interface FormattedIngredientAmount {
  quantityText: string;
  unit: string | null;
}

export function formatScaledIngredient(
  ing: RecipeIngredient,
  scale: number,
  system: UnitSystem,
  isCocktail = false
): FormattedIngredientAmount {
  if (ing.amount == null || !Number.isFinite(ing.amount)) {
    return {
      quantityText: ing.amount_text || "",
      unit: ing.unit || null,
    };
  }
  const scaledMin = ing.amount * scale;
  const convMin = convertValueAndUnit(scaledMin, ing.unit, system, isCocktail);
  const minText = formatKitchenAmount(convMin.amount, convMin.isMetric);

  if (ing.amount_max != null && Number.isFinite(ing.amount_max) && ing.amount_max > ing.amount) {
    const scaledMax = ing.amount_max * scale;
    const targetSpec = lookupUnitSpec(convMin.unit, isCocktail);
    const origSpec = lookupUnitSpec(ing.unit, isCocktail);
    let maxAmt = scaledMax;
    if (targetSpec && origSpec && targetSpec.kind === origSpec.kind) {
      const base =
        origSpec.kind === "volume" ? scaledMax * origSpec.ml : scaledMax * origSpec.g;
      maxAmt =
        targetSpec.kind === "volume" ? base / targetSpec.ml : base / targetSpec.g;
    }
    const maxText = formatKitchenAmount(maxAmt, convMin.isMetric);
    return {
      quantityText: `${minText}–${maxText}`,
      unit: convMin.unit,
    };
  }

  return {
    quantityText: minText,
    unit: convMin.unit,
  };
}

export function convertStepTemperatures(text: string, system: UnitSystem): string {
  if (system === "original") return text;
  if (system === "metric") {
    return text.replace(/(\d{2,3})\s*°?\s*F\b/g, (_, degStr: string) => {
      const f = Number(degStr);
      const c = Math.round(((f - 32) * 5) / 9 / 5) * 5;
      return `${c}°C`;
    });
  }
  return text.replace(/(\d{2,3})\s*°?\s*C\b/g, (_, degStr: string) => {
    const c = Number(degStr);
    const f = Math.round(((c * 9) / 5 + 32) / 5) * 5;
    return `${f}°F`;
  });
}

export function formatMinutes(minutes?: number | null): string {
  if (!minutes || minutes <= 0) return "";
  const hrs = Math.floor(minutes / 60);
  const mins = Math.round(minutes % 60);
  if (hrs > 0 && mins > 0) return `${hrs}h ${mins}m`;
  if (hrs > 0) return `${hrs}h`;
  return `${mins}m`;
}

export function formatTimestamp(sec?: number | null): string {
  if (sec == null || sec < 0) return "";
  const mins = Math.floor(sec / 60);
  const rem = Math.floor(sec % 60);
  return `${mins}:${rem.toString().padStart(2, "0")}`;
}
