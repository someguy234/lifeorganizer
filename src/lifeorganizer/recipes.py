"""Structured recipe & ingredient schemas, Markdown rendering, FTS helpers, and schema.org JSON-LD parsing."""

from __future__ import annotations

import json
import re
from fractions import Fraction
from typing import Any, Literal
from urllib.parse import urljoin

from pydantic import BaseModel, Field, field_validator

IngredientAisle = Literal[
    "produce",
    "meat_seafood",
    "dairy_eggs",
    "pantry",
    "spices",
    "bakery",
    "frozen",
    "beverages",
    "condiments",
    "spirits_bar",
    "other",
]
IngredientSource = Literal[
    "caption",
    "comment",
    "transcript",
    "linked_url",
    "mixed",
    "manual",
]

_VALID_AISLES = frozenset(
    {
        "produce",
        "meat_seafood",
        "dairy_eggs",
        "pantry",
        "spices",
        "bakery",
        "frozen",
        "beverages",
        "condiments",
        "spirits_bar",
        "other",
    }
)
_VALID_SOURCES = frozenset({"caption", "comment", "transcript", "linked_url", "mixed", "manual"})
_VALID_DIFFICULTIES = frozenset({"easy", "medium", "hard"})

_UNICODE_FRACTIONS: dict[str, str] = {
    "¼": " 1/4",
    "½": " 1/2",
    "¾": " 3/4",
    "⅐": " 1/7",
    "⅑": " 1/9",
    "⅒": " 1/10",
    "⅓": " 1/3",
    "⅔": " 2/3",
    "⅕": " 1/5",
    "⅖": " 2/5",
    "⅗": " 3/5",
    "⅘": " 4/5",
    "⅙": " 1/6",
    "⅚": " 5/6",
    "⅛": " 1/8",
    "⅜": " 3/8",
    "⅝": " 5/8",
    "⅞": " 7/8",
}

_LD_JSON_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$",
    re.IGNORECASE,
)


def parse_numeric_amount(value: object) -> float | None:
    """Parse ints, floats, fractions ('1/2'), or mixed numbers ('1 1/2', '1½') into a float."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    for ch, repl in _UNICODE_FRACTIONS.items():
        if ch in text:
            text = text.replace(ch, repl)
    text = re.sub(r"\s+", " ", text).strip()
    try:
        return float(text)
    except ValueError:
        pass
    parts = text.split(" ")
    try:
        total = 0.0
        for part in parts:
            if "/" in part:
                total += float(Fraction(part))
            else:
                total += float(part)
        return round(total, 4)
    except Exception:
        return None


def _coerce_int(value: object) -> int | None:
    num = parse_numeric_amount(value)
    if num is None:
        return None
    return max(0, int(round(num)))


class RecipeIngredient(BaseModel):
    group: str | None = Field(
        default=None,
        description="Optional section header, e.g. 'Marinade', 'Sauce', 'For serving'.",
    )
    amount: float | None = Field(
        default=None,
        description="Numeric quantity when parseable (e.g. 1.5); null for non-numeric like 'to taste'.",
    )
    amount_max: float | None = Field(
        default=None,
        description="Optional upper numeric bound for ranges like '1-2 tbsp'.",
    )
    amount_text: str | None = Field(
        default=None,
        description="Display or non-numeric amount text, e.g. '1 1/2', 'to taste', 'a pinch'.",
    )
    unit: str | None = Field(
        default=None,
        description="Normalized measurement unit (cup, tbsp, tsp, g, kg, ml, l, oz, lb, clove, etc.) or null for countable items.",
    )
    item: str = Field(
        min_length=1,
        description="Canonical ingredient name ONLY, separate from amount, unit, and preparation (e.g. 'olive oil', 'garlic').",
    )
    preparation: str | None = Field(
        default=None,
        description="Optional prep or qualifier (e.g. 'finely diced', 'boneless skinless', 'room temperature').",
    )
    optional: bool = False
    aisle: IngredientAisle = "other"
    original_text: str | None = Field(
        default=None,
        description="Original raw ingredient line from the source when available.",
    )

    @field_validator("amount", "amount_max", mode="before")
    @classmethod
    def _parse_amount(cls, v: object) -> float | None:
        return parse_numeric_amount(v)

    @field_validator("item")
    @classmethod
    def _clean_item(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("ingredient item must not be blank")
        return cleaned

    @field_validator("unit", "group", "preparation", "amount_text", "original_text", mode="before")
    @classmethod
    def _clean_optional_str(cls, v: object) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        return s or None

    @field_validator("aisle", mode="before")
    @classmethod
    def _normalize_aisle(cls, v: object) -> str:
        if not v:
            return "other"
        norm = str(v).strip().lower().replace(" ", "_").replace("-", "_").replace("&", "_")
        norm = re.sub(r"_+", "_", norm)
        if norm in _VALID_AISLES:
            return norm
        aliases = {
            "meat": "meat_seafood",
            "seafood": "meat_seafood",
            "poultry": "meat_seafood",
            "protein": "meat_seafood",
            "dairy": "dairy_eggs",
            "eggs": "dairy_eggs",
            "cheese": "dairy_eggs",
            "spice": "spices",
            "seasoning": "spices",
            "seasonings": "spices",
            "herbs": "produce",
            "vegetables": "produce",
            "fruit": "produce",
            "fruits": "produce",
            "baking": "pantry",
            "grains": "pantry",
            "pasta": "pantry",
            "canned": "pantry",
            "dry_goods": "pantry",
            "bread": "bakery",
            "sauce": "condiments",
            "sauces": "condiments",
            "oils": "pantry",
            "drinks": "beverages",
            "spirits": "spirits_bar",
            "liquor": "spirits_bar",
            "liqueur": "spirits_bar",
            "liqueurs": "spirits_bar",
            "alcohol": "spirits_bar",
            "bar": "spirits_bar",
            "bitters": "spirits_bar",
            "mixers": "spirits_bar",
            "wine": "spirits_bar",
            "beer": "spirits_bar",
            "syrup": "spirits_bar",
            "syrups": "spirits_bar",
        }
        return aliases.get(norm, "other")


class RecipeStep(BaseModel):
    step: int = Field(ge=1)
    group: str | None = None
    text: str = Field(min_length=1)
    timer_minutes: float | None = None
    timestamp_sec: int | None = None

    @field_validator("timer_minutes", mode="before")
    @classmethod
    def _parse_timer(cls, v: object) -> float | None:
        val = parse_numeric_amount(v)
        return val if (val is not None and val > 0) else None

    @field_validator("timestamp_sec", mode="before")
    @classmethod
    def _parse_ts(cls, v: object) -> int | None:
        return _coerce_int(v)

    @field_validator("text")
    @classmethod
    def _clean_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("step text must not be blank")
        return cleaned


class RecipeNutrition(BaseModel):
    calories: int | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None
    fiber_g: float | None = None
    sugar_g: float | None = None
    sodium_mg: float | None = None
    per_serving: bool = True
    estimated: bool = True

    @field_validator("calories", mode="before")
    @classmethod
    def _parse_cal(cls, v: object) -> int | None:
        if isinstance(v, str):
            m = re.search(r"[\d.]+", v)
            if not m:
                return None
            return max(0, int(round(float(m.group(0)))))
        return _coerce_int(v)

    @field_validator("protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "sodium_mg", mode="before")
    @classmethod
    def _parse_macro(cls, v: object) -> float | None:
        if isinstance(v, str):
            m = re.search(r"[\d.]+", v)
            if not m:
                return None
            return round(float(m.group(0)), 1)
        val = parse_numeric_amount(v)
        return round(val, 1) if val is not None else None


class RecipeData(BaseModel):
    is_cocktail: bool = False
    servings: float | None = None
    servings_unit: str | None = None
    prep_time_minutes: int | None = None
    cook_time_minutes: int | None = None
    total_time_minutes: int | None = None
    cuisine: str | None = None
    course: str | None = None
    difficulty: Literal["easy", "medium", "hard"] | None = None
    base_spirit: str | None = None
    glassware: str | None = None
    ice: str | None = None
    method: str | None = None
    garnish: str | None = None
    abv_percent: float | None = None
    ingredient_source: IngredientSource | None = None
    ingredients: list[RecipeIngredient] = Field(default_factory=list)
    instructions: list[RecipeStep] = Field(default_factory=list)
    nutrition: RecipeNutrition | None = None
    notes: list[str] = Field(default_factory=list)

    @field_validator("abv_percent", mode="before")
    @classmethod
    def _parse_abv(cls, v: object) -> float | None:
        if v is None or v == "":
            return None
        if isinstance(v, str):
            m = re.search(r"[\d.]+", v)
            if not m:
                return None
            return round(float(m.group(0)), 1)
        val = parse_numeric_amount(v)
        return round(val, 1) if val is not None else None

    @field_validator("base_spirit", "glassware", "ice", "method", "garnish", mode="before")
    @classmethod
    def _clean_cocktail_str(cls, v: object) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        return s or None

    @field_validator("servings", mode="before")
    @classmethod
    def _parse_servings(cls, v: object) -> float | None:
        if isinstance(v, str):
            m = re.search(r"[\d./]+", v)
            if not m:
                return None
            return parse_numeric_amount(m.group(0))
        return parse_numeric_amount(v)

    @field_validator("prep_time_minutes", "cook_time_minutes", "total_time_minutes", mode="before")
    @classmethod
    def _parse_minutes(cls, v: object) -> int | None:
        if isinstance(v, str) and v.strip().upper().startswith("P"):
            return parse_iso8601_duration_minutes(v)
        return _coerce_int(v)

    @field_validator("difficulty", mode="before")
    @classmethod
    def _normalize_difficulty(cls, v: object) -> str | None:
        if not v:
            return None
        norm = str(v).strip().lower()
        return norm if norm in _VALID_DIFFICULTIES else None

    @field_validator("ingredient_source", mode="before")
    @classmethod
    def _normalize_source(cls, v: object) -> str | None:
        if not v:
            return None
        norm = str(v).strip().lower().replace(" ", "_").replace("-", "_")
        if norm in _VALID_SOURCES:
            return norm
        if "comment" in norm:
            return "comment"
        if "caption" in norm or "description" in norm:
            return "caption"
        if "transcript" in norm or "video" in norm or "audio" in norm:
            return "transcript"
        if "url" in norm or "blog" in norm or "web" in norm or "link" in norm:
            return "linked_url"
        return "mixed"

    @field_validator("notes", mode="before")
    @classmethod
    def _clean_notes(cls, v: object) -> list[str]:
        if not v:
            return []
        if isinstance(v, str):
            return [v.strip()] if v.strip() else []
        return [str(n).strip() for n in v if str(n).strip()]


def parse_recipe_json(raw: str | None) -> RecipeData | None:
    if not raw:
        return None
    try:
        return RecipeData.model_validate(json.loads(raw))
    except Exception:
        return None


def _format_amount_display(ing: RecipeIngredient) -> str:
    if ing.amount is not None:
        lo = f"{ing.amount:g}"
        if ing.amount_max is not None and ing.amount_max > ing.amount:
            return f"{lo}-{ing.amount_max:g}"
        return lo
    return ing.amount_text or ""


def format_recipe_markdown(recipe: RecipeData) -> str:
    """Render a RecipeData object as clean Markdown for details_markdown, exports, and vaults."""
    lines: list[str] = []

    meta_bits: list[str] = []
    if recipe.servings:
        unit = recipe.servings_unit or "servings"
        meta_bits.append(f"**Yield:** {recipe.servings:g} {unit}")
    if recipe.prep_time_minutes:
        meta_bits.append(f"**Prep:** {recipe.prep_time_minutes} min")
    if recipe.cook_time_minutes:
        meta_bits.append(f"**Cook:** {recipe.cook_time_minutes} min")
    if recipe.total_time_minutes:
        meta_bits.append(f"**Total:** {recipe.total_time_minutes} min")
    if recipe.cuisine:
        meta_bits.append(f"**Cuisine:** {recipe.cuisine}")
    if recipe.course:
        meta_bits.append(f"**Course:** {recipe.course}")
    if recipe.base_spirit:
        meta_bits.append(f"**Base Spirit:** {recipe.base_spirit}")
    if recipe.method:
        meta_bits.append(f"**Method:** {recipe.method}")
    if recipe.glassware:
        meta_bits.append(f"**Glassware:** {recipe.glassware}")
    if recipe.ice:
        meta_bits.append(f"**Ice:** {recipe.ice}")
    if recipe.garnish:
        meta_bits.append(f"**Garnish:** {recipe.garnish}")
    if recipe.abv_percent is not None:
        meta_bits.append(f"**ABV:** ~{recipe.abv_percent:g}%")
    if meta_bits:
        lines.append(" · ".join(meta_bits))
        lines.append("")

    if recipe.ingredients:
        lines.append("## Ingredients")
        lines.append("")
        current_group: str | None = None
        for ing in recipe.ingredients:
            if ing.group and ing.group != current_group:
                current_group = ing.group
                lines.append(f"### {current_group}")
            amt = _format_amount_display(ing)
            parts = [p for p in (amt, ing.unit, ing.item) if p]
            line = " ".join(parts)
            if ing.preparation:
                line = f"{line}, {ing.preparation}"
            if ing.optional:
                line = f"{line} (optional)"
            lines.append(f"- {line}")
        lines.append("")

    if recipe.instructions:
        lines.append("## Instructions")
        lines.append("")
        current_group = None
        for st in recipe.instructions:
            if st.group and st.group != current_group:
                current_group = st.group
                lines.append(f"### {current_group}")
            suffix = f" _(timer: {st.timer_minutes:g} min)_" if st.timer_minutes else ""
            lines.append(f"{st.step}. {st.text}{suffix}")
        lines.append("")

    if recipe.nutrition:
        n = recipe.nutrition
        macros: list[str] = []
        if n.calories is not None:
            macros.append(f"{n.calories} kcal")
        if n.protein_g is not None:
            macros.append(f"{n.protein_g:g}g protein")
        if n.carbs_g is not None:
            macros.append(f"{n.carbs_g:g}g carbs")
        if n.fat_g is not None:
            macros.append(f"{n.fat_g:g}g fat")
        if n.fiber_g is not None:
            macros.append(f"{n.fiber_g:g}g fiber")
        if macros:
            label = "Nutrition per serving" if n.per_serving else "Nutrition (total)"
            est = " _(estimated)_" if n.estimated else ""
            lines.append(f"**{label}{est}:** " + " · ".join(macros))
            lines.append("")

    if recipe.notes:
        lines.append("## Notes")
        lines.append("")
        for note in recipe.notes:
            lines.append(f"- {note}")
        lines.append("")

    return "\n".join(lines).strip()


def recipe_fts_text(recipe: RecipeData | None) -> str:
    """Flatten structured recipe fields (especially ingredient names) for FTS5 and search."""
    if recipe is None:
        return ""
    parts: list[str] = []
    if recipe.cuisine:
        parts.append(recipe.cuisine)
    if recipe.course:
        parts.append(recipe.course)
    for field in (recipe.base_spirit, recipe.glassware, recipe.ice, recipe.method, recipe.garnish):
        if field:
            parts.append(field)
    for ing in recipe.ingredients:
        parts.append(ing.item)
        if ing.preparation:
            parts.append(ing.preparation)
        if ing.group:
            parts.append(ing.group)
    for note in recipe.notes:
        parts.append(note)
    return " ".join(parts)


def parse_iso8601_duration_minutes(value: str | None) -> int | None:
    """Parse ISO-8601 duration strings like 'PT15M' or 'PT1H30M' into total minutes."""
    if not value or not isinstance(value, str):
        return None
    m = _ISO_DURATION_RE.match(value.strip())
    if not m:
        return None
    days = int(m.group("days") or 0)
    hours = int(m.group("hours") or 0)
    minutes = int(m.group("minutes") or 0)
    seconds = int(m.group("seconds") or 0)
    total = days * 1440 + hours * 60 + minutes + (1 if seconds >= 30 else 0)
    return total if total > 0 else None


def _is_recipe_node(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    node_type = node.get("@type")
    if isinstance(node_type, str):
        return node_type.lower() == "recipe" or node_type.lower().endswith("/recipe")
    if isinstance(node_type, list):
        return any(
            isinstance(t, str) and (t.lower() == "recipe" or t.lower().endswith("/recipe"))
            for t in node_type
        )
    return False


def _find_recipe_node(obj: Any) -> dict[str, Any] | None:
    if _is_recipe_node(obj):
        return obj
    if isinstance(obj, list):
        for item in obj:
            found = _find_recipe_node(item)
            if found is not None:
                return found
    elif isinstance(obj, dict):
        graph = obj.get("@graph")
        if graph is not None:
            found = _find_recipe_node(graph)
            if found is not None:
                return found
        for val in obj.values():
            if isinstance(val, (dict, list)):
                found = _find_recipe_node(val)
                if found is not None:
                    return found
    return None


def _extract_image_url(raw_image: Any, base_url: str) -> str | None:
    if isinstance(raw_image, str) and raw_image.strip():
        return urljoin(base_url, raw_image.strip())
    if isinstance(raw_image, list):
        for entry in raw_image:
            url = _extract_image_url(entry, base_url)
            if url:
                return url
    if isinstance(raw_image, dict):
        for key in ("url", "@id", "contentUrl"):
            val = raw_image.get(key)
            if isinstance(val, str) and val.strip():
                return urljoin(base_url, val.strip())
    return None


def _extract_instructions_list(raw: Any) -> list[str]:
    if isinstance(raw, str):
        return [line.strip() for line in raw.splitlines() if line.strip()]
    steps: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str) and item.strip():
                steps.append(item.strip())
            elif isinstance(item, dict):
                item_type = str(item.get("@type") or "").lower()
                if item_type == "howtosection" and item.get("itemListElement"):
                    sec_name = (item.get("name") or "").strip()
                    if sec_name:
                        steps.append(f"[{sec_name}]")
                    steps.extend(_extract_instructions_list(item["itemListElement"]))
                else:
                    text = (item.get("text") or item.get("name") or "").strip()
                    if text:
                        steps.append(re.sub(r"\s+", " ", text))
    return steps


def _extract_author(raw: Any) -> str | None:
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    if isinstance(raw, dict):
        name = raw.get("name")
        if isinstance(name, str) and name.strip():
            return name.strip()
    if isinstance(raw, list):
        for entry in raw:
            a = _extract_author(entry)
            if a:
                return a
    return None


def extract_schema_org_recipe(html_body: str, base_url: str) -> dict[str, Any] | None:
    """Extract structured schema.org/Recipe JSON-LD metadata from a food blog HTML page."""
    for match in _LD_JSON_RE.finditer(html_body):
        raw_block = match.group(1).strip()
        if not raw_block or "recipe" not in raw_block.lower():
            continue
        try:
            parsed = json.loads(raw_block)
        except json.JSONDecodeError:
            continue
        node = _find_recipe_node(parsed)
        if node is None:
            continue

        ingredients_raw = node.get("recipeIngredient") or node.get("ingredients") or []
        if isinstance(ingredients_raw, str):
            ingredients = [line.strip() for line in ingredients_raw.splitlines() if line.strip()]
        elif isinstance(ingredients_raw, list):
            ingredients = [str(i).strip() for i in ingredients_raw if str(i).strip()]
        else:
            ingredients = []

        instructions = _extract_instructions_list(node.get("recipeInstructions"))
        if not ingredients and not instructions:
            continue

        yield_val = node.get("recipeYield")
        if isinstance(yield_val, list):
            yield_val = yield_val[0] if yield_val else None

        category = node.get("recipeCategory")
        if isinstance(category, list):
            category = ", ".join(str(c) for c in category if c)

        cuisine = node.get("recipeCuisine")
        if isinstance(cuisine, list):
            cuisine = ", ".join(str(c) for c in cuisine if c)

        nutrition_raw = node.get("nutrition")
        nutrition: dict[str, Any] | None = None
        if isinstance(nutrition_raw, dict):
            nutrition = {
                k: v
                for k, v in {
                    "calories": nutrition_raw.get("calories"),
                    "protein": nutrition_raw.get("proteinContent"),
                    "carbs": nutrition_raw.get("carbohydrateContent"),
                    "fat": nutrition_raw.get("fatContent"),
                    "fiber": nutrition_raw.get("fiberContent"),
                    "sugar": nutrition_raw.get("sugarContent"),
                    "sodium": nutrition_raw.get("sodiumContent"),
                }.items()
                if v is not None
            } or None

        return {
            "name": (node.get("name") or "").strip() or None,
            "description": (node.get("description") or "").strip() or None,
            "author": _extract_author(node.get("author")),
            "image": _extract_image_url(node.get("image"), base_url),
            "prep_time_minutes": parse_iso8601_duration_minutes(node.get("prepTime")),
            "cook_time_minutes": parse_iso8601_duration_minutes(node.get("cookTime")),
            "total_time_minutes": parse_iso8601_duration_minutes(node.get("totalTime")),
            "recipe_yield": str(yield_val).strip() if yield_val is not None else None,
            "category": str(category).strip() if category else None,
            "cuisine": str(cuisine).strip() if cuisine else None,
            "ingredients": ingredients,
            "instructions": instructions,
            "nutrition": nutrition,
        }
    return None
