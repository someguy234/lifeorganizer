import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { KnowledgeItem, RecipeData } from "../api/client";
import { ItemsGalleryView } from "../components/ItemsGalleryView";
import { ItemsTableView } from "../components/ItemsTableView";
import { RecipeDetailSection } from "../components/RecipeDetailSection";
import {
  convertStepTemperatures,
  formatKitchenAmount,
  formatScaledIngredient,
} from "../utils/recipeUnits";

const SAMPLE_RECIPE: RecipeData = {
  servings: 4,
  servings_unit: "servings",
  prep_time_minutes: 10,
  cook_time_minutes: 20,
  total_time_minutes: 30,
  cuisine: "Italian",
  course: "dinner",
  ingredient_source: "comment",
  ingredients: [
    {
      group: "Sauce",
      amount: 1,
      unit: "cup",
      item: "crushed tomatoes",
      aisle: "pantry",
    },
    {
      group: "Sauce",
      amount: 1,
      unit: "lb",
      item: "italian sausage",
      preparation: "casings removed",
      aisle: "meat_seafood",
    },
    {
      amount: null,
      amount_text: "to taste",
      unit: null,
      item: "kosher salt",
      aisle: "spices",
    },
  ],
  instructions: [
    {
      step: 1,
      text: "Preheat oven to 400°F and brown the sausage.",
      timer_minutes: 8,
      timestamp_sec: 25,
    },
    {
      step: 2,
      text: "Simmer with crushed tomatoes.",
    },
  ],
  nutrition: {
    calories: 510,
    protein_g: 28,
    carbs_g: 32,
    fat_g: 29,
    per_serving: true,
    estimated: true,
  },
  notes: ["Top with fresh basil."],
};

describe("recipeUnits utilities", () => {
  it("formats fractions and decimals cleanly", () => {
    expect(formatKitchenAmount(0.5)).toBe("½");
    expect(formatKitchenAmount(1.25)).toBe("1¼");
    expect(formatKitchenAmount(250, true)).toBe("250");
  });

  it("scales and converts between US and metric units", () => {
    const cup = SAMPLE_RECIPE.ingredients[0];
    expect(formatScaledIngredient(cup, 2, "original")).toEqual({
      quantityText: "2",
      unit: "cup",
    });
    expect(formatScaledIngredient(cup, 1, "metric")).toEqual({
      quantityText: "237",
      unit: "ml",
    });

    const lb = SAMPLE_RECIPE.ingredients[1];
    expect(formatScaledIngredient(lb, 1, "metric")).toEqual({
      quantityText: "454",
      unit: "g",
    });

    expect(convertStepTemperatures("Bake at 400°F for 20 min", "metric")).toBe(
      "Bake at 205°C for 20 min"
    );
  });

  it("uses fluid bar math for cocktails (oz <-> ml, cl -> oz, preserves dashes)", () => {
    expect(formatScaledIngredient({ amount: 2, unit: "oz", item: "gin" }, 1, "metric", true)).toEqual({
      quantityText: "60",
      unit: "ml",
    });
    expect(formatScaledIngredient({ amount: 45, unit: "ml", item: "mezcal" }, 1, "us", true)).toEqual({
      quantityText: "1½",
      unit: "oz",
    });
    expect(formatScaledIngredient({ amount: 4.5, unit: "cl", item: "rum" }, 1, "us", true)).toEqual({
      quantityText: "1½",
      unit: "oz",
    });
    expect(
      formatScaledIngredient({ amount: 2, unit: "dash", item: "angostura bitters" }, 4, "metric", true)
    ).toEqual({
      quantityText: "8",
      unit: "dash",
    });
  });
});

describe("Cocktail RecipeDetailSection", () => {
  it("renders cocktail specs, batch scales 4x, and converts oz to ml in Metric mode", () => {
    const negroni: RecipeData = {
      is_cocktail: true,
      servings: 1,
      servings_unit: "cocktail",
      base_spirit: "Gin",
      method: "Stirred",
      glassware: "Rocks",
      ice: "Large cube",
      garnish: "Expressed orange peel",
      abv_percent: 24,
      ingredients: [
        { amount: 1, unit: "oz", item: "gin", aisle: "spirits_bar" },
        { amount: 1, unit: "oz", item: "Campari", aisle: "spirits_bar" },
        { amount: 1, unit: "oz", item: "sweet vermouth", aisle: "spirits_bar" },
      ],
      instructions: [{ step: 1, text: "Stir all ingredients over ice and strain." }],
    };

    render(
      <RecipeDetailSection
        title="Negroni"
        recipe={negroni}
        isCocktail={true}
        onSaveRecipe={vi.fn()}
      />
    );

    expect(screen.getByText("Gin")).toBeInTheDocument();
    expect(screen.getByText("Stirred")).toBeInTheDocument();
    expect(screen.getByText("Rocks")).toBeInTheDocument();
    expect(screen.getByText(/Expressed orange peel/)).toBeInTheDocument();
    expect(screen.getByText("Bar Mode")).toBeInTheDocument();

    // Batch scale 4x and switch to Metric (4 oz -> 120 ml, NOT grams!)
    fireEvent.click(screen.getByText("4×"));
    fireEvent.click(screen.getByText("Metric"));
    expect(screen.getAllByText("120 ml").length).toBe(3);
  });
});

describe("Favorites star toggle", () => {
  const baseItem: KnowledgeItem = {
    id: "fav-1",
    source_post_id: "sp-1",
    collection_id: "col-r",
    collection_slug: "recipes",
    title: "Spicy Rigatoni",
    item_type: "recipe",
    summary_what: "Creamy vodka rigatoni.",
    summary_good_for: "Weeknight dinner.",
    themes: [],
    source_url_confidence: "none",
    candidate_urls: [],
    original_post_url: "https://example.com/rigatoni",
    platform: "web",
    review_status: "approved",
    is_favorite: false,
    tags: [],
    item_date: "2026-04-01T00:00:00Z",
    created_at: "2026-04-01T00:00:00Z",
    updated_at: "2026-04-01T00:00:00Z",
  };

  it("toggles favorite star in table and gallery without selecting the row/card", () => {
    const onSelect = vi.fn();
    const onToggleFavorite = vi.fn();

    const { rerender } = render(
      <ItemsTableView
        items={[baseItem]}
        onSelect={onSelect}
        onToggleFavorite={onToggleFavorite}
      />
    );
    const tableStar = screen.getByRole("button", { name: "Add to favorites" });
    expect(tableStar).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(tableStar);
    expect(onToggleFavorite).toHaveBeenCalledWith(baseItem);
    expect(onSelect).not.toHaveBeenCalled();

    rerender(
      <ItemsGalleryView
        items={[{ ...baseItem, is_favorite: true }]}
        onSelect={onSelect}
        onToggleFavorite={onToggleFavorite}
      />
    );
    const cardStar = screen.getByRole("button", { name: "Remove from favorites" });
    expect(cardStar).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(cardStar);
    expect(onToggleFavorite).toHaveBeenCalledTimes(2);
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("displays review_reason on needs_review items in table and gallery views", () => {
    const needsReviewItem: KnowledgeItem = {
      ...baseItem,
      review_status: "needs_review",
      review_reason: "No verified GitHub repository or official homepage URL was found.",
    };

    const { rerender } = render(
      <ItemsTableView items={[needsReviewItem]} onSelect={vi.fn()} />
    );
    expect(
      screen.getByText(/No verified GitHub repository or official homepage URL was found/i)
    ).toBeInTheDocument();

    rerender(<ItemsGalleryView items={[needsReviewItem]} onSelect={vi.fn()} />);
    expect(
      screen.getByText(/No verified GitHub repository or official homepage URL was found/i)
    ).toBeInTheDocument();
  });
});

describe("RecipeDetailSection", () => {
  it("scales servings, converts units, shows AI Estimated badge, and opens Cook Mode", () => {
    const onSave = vi.fn();
    render(
      <RecipeDetailSection
        title="Sausage Ragù"
        recipe={SAMPLE_RECIPE}
        originalPostUrl="https://www.youtube.com/watch?v=abc12345678"
        platform="youtube"
        onSaveRecipe={onSave}
      />
    );

    expect(screen.getByText("4 servings")).toBeInTheDocument();
    expect(screen.getByText("1 cup")).toBeInTheDocument();
    expect(screen.getByText("crushed tomatoes")).toBeInTheDocument();
    expect(screen.getByText("AI Estimated")).toBeInTheDocument();
    expect(screen.getByText("Source: Comment")).toBeInTheDocument();

    // Scale to 2x
    fireEvent.click(screen.getByText("2×"));
    expect(screen.getByText("8 servings")).toBeInTheDocument();
    expect(screen.getByText("2 cup")).toBeInTheDocument();

    // Switch to Metric
    fireEvent.click(screen.getByText("Metric"));
    expect(screen.getByText("473 ml")).toBeInTheDocument();
    expect(screen.getByText(/Preheat oven to 205°C/)).toBeInTheDocument();

    // Open Cook Mode and close it
    fireEvent.click(screen.getByText("Cook Mode"));
    expect(screen.getByRole("dialog", { name: /Cook Mode: Sausage Ragù/i })).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Exit Cook Mode"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("allows editing structured ingredients and saving", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <RecipeDetailSection
        title="Sausage Ragù"
        recipe={SAMPLE_RECIPE}
        onSaveRecipe={onSave}
      />
    );

    fireEvent.click(screen.getByText("Edit Recipe"));
    fireEvent.click(screen.getByText("Add Ingredient"));

    fireEvent.change(screen.getByLabelText("Ingredient 4 amount"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Ingredient 4 unit"), { target: { value: "clove" } });
    fireEvent.change(screen.getByLabelText("Ingredient 4 name"), { target: { value: "garlic" } });

    fireEvent.click(screen.getByText("Save Recipe"));

    await waitFor(() => {
      expect(onSave).toHaveBeenCalledWith(
        expect.objectContaining({
          ingredients: expect.arrayContaining([
            expect.objectContaining({
              amount: 3,
              unit: "clove",
              item: "garlic",
            }),
          ]),
        })
      );
    });
  });
});
