import json
import os
import re
from datetime import date
from io import BytesIO
from pathlib import Path

from dotenv import load_dotenv

from .parser import ExcludedLine, ParsedItem, ParsedReceipt
from .receipt_dates import parse_printed_date


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BACKEND_DIR / ".env", override=True)


def extract_receipt_from_image(
    image_bytes: bytes,
    mime_type: str | None = None,
) -> tuple[str, ParsedReceipt]:
    """Extract structured receipt data using Gemini."""
    raw_response = request_gemini_receipt_json(image_bytes, mime_type)
    return receipt_from_gemini_response(raw_response)


def receipt_from_gemini_response(raw_response: str) -> tuple[str, ParsedReceipt]:
    """Turn Gemini's raw text response into (receipt text, parsed receipt)."""
    data = parse_gemini_json(raw_response)
    parsed = parsed_receipt_from_gemini_data(data)
    return receipt_text_from_parsed_receipt(parsed), parsed


def request_gemini_receipt_json(
    image_bytes: bytes,
    mime_type: str | None = None,
) -> str:
    """Send the receipt to Gemini and return its raw text response (the network boundary)."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing. Create a valid Gemini API key in Google AI Studio, "
            "put it in backend/.env, and restart the backend."
        )

    try:
        from google import genai
        from google.genai import errors, types
    except ImportError as exc:
        raise RuntimeError(
            "google-genai is not installed. Run `pip install -r requirements.txt` "
            "from the backend directory."
        ) from exc

    gemini_image_bytes, gemini_mime_type = prepare_image_for_gemini(image_bytes, mime_type)
    model = gemini_model_name()
    client = genai.Client(api_key=api_key)

    try:
        response = client.models.generate_content(
            model=model,
            contents=[
                types.Part.from_bytes(data=gemini_image_bytes, mime_type=gemini_mime_type),
                GEMINI_RECEIPT_PROMPT,
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0,
            ),
        )
    except errors.APIError as exc:
        raise RuntimeError(gemini_api_error_message(exc)) from exc
    except Exception as exc:
        raise RuntimeError(gemini_request_error_message(exc)) from exc

    return response.text or ""


def gemini_model_name() -> str:
    return os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL


def gemini_config_status() -> dict[str, str | bool | int]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    return {
        "has_api_key": bool(api_key),
        "api_key_length": len(api_key),
        "api_key_prefix": api_key[:6] if api_key else "",
        "api_key_suffix": api_key[-4:] if api_key else "",
        "model": model,
    }


GEMINI_RECEIPT_PROMPT = """Extract grocery receipt data from this image.

Return only valid JSON with this exact shape:
{
  "store_name": string | null,
  "store_location_text": string | null,
  "purchased_at_text": string | null,
  "purchased_at_format": string | null,
  "subtotal": number | null,
  "excluded_lines": [
    {"source_line": string, "amount": number, "kind": "deposit" | "recycling_fee" | "environmental_fee" | "bag_fee" | "points_redemption" | "other"}
  ],
  "items": [
    {
      "source_line": string,
      "name": string,
      "quantity": string | null,
      "unit": string | null,
      "unit_price": number | null,
      "unit_price_unit": string | null,
      "price": number,
      "regular_price": number | null,
      "deal": string | null,
      "group": string,
      "brand": string | null,
      "attributes": object,
      "confidence": number
    }
  ]
}

Store and date:
- store_name is the store name as printed; store_location_text is the printed street address (with city/postal code when printed), or null. Do not include phone numbers.
- purchased_at_text is the purchase date copied character for character exactly as printed (for example "06/03/26", "26/07/01", "May 27, 2026"); do not reformat it or reorder its parts. Prefer the transaction date over return-policy or expiry dates.
- purchased_at_format is the layout of that printed date using YYYY/YY, MM, DD and the receipt's separator, e.g. "MM/DD/YY", "YY/MM/DD", "DD/MM/YYYY", "Mon DD, YYYY". North American receipts that print NN/NN/YY are MM/DD/YY. Read each digit carefully, especially the year.
- subtotal is the printed SUBTOTAL amount before tax, or null when none is printed.

Which lines are items:
- An item is a product that was bought. Every item has a price greater than zero, taken from its own line (or the continuation lines directly under it). Never take a price from a neighbouring item and never output an item with price 0.
- Item codes, SKUs, PLU numbers and barcodes (e.g. "NBM21000", "0064900408380") are never items, even when printed on their own line; they belong to the item next to them.
- Bottle deposits, recycling fees, environmental (Env.) fees, bag fees and loyalty-points redemptions (e.g. "Redeem 900 -1.99", points used as payment) are not items and not item discounts. List each of them in excluded_lines with its signed amount as printed (a redemption is negative); the item it is printed under keeps its own price.
- Subtotal, total, tax (GST/PST/HST), payment, card, change, savings summaries and return-policy lines are neither items nor excluded_lines.

Prices and deals:
- price is what was actually paid for the line after any discount applied to that line: card prices, multi-buy prices, "Save -x", "ARCP -x", "4 for $20 -2.73", "Package price discount", "Multiple Item 2 @ $2.99". Example: "Powerade 4 @ 3.29 13.16 / Card Buy 4 Save -8.16" is price 5.00. Example: "Cucumber 2 @ 2.99 5.98 / Card $0.99 Save -4.00" is price 1.98.
- regular_price is the price before those discounts (quantity x regular unit price, or the printed pre-discount amount); when no discount applied, regular_price equals price.
- deal is the discount as a short text, e.g. "2 for $2.99", "Card price $8.99", "Card 3 for $6.00", "$2.83 off", "4 for $20"; null when no discount was applied to that line. A promotional price printed on the line that did not apply to this purchase (e.g. "(4/$5.00)" when only 1 was bought at the regular price) is not a deal.
- For weighted items, quantity is the weight bought, unit its unit (lb, kg), unit_price the price per unit and unit_price_unit that unit. When a card price per kg/lb applied, unit_price is the card price per unit.
- For count pricing like "3 @ $0.69", quantity is "3", unit is "ct", unit_price is 0.69 and unit_price_unit is "ct". For a packaged size like "355ml", quantity is "355" and unit is "ml" when no count is printed.
- source_line is the item's printed text including its quantity/price/discount lines, joined with spaces. Never include deposit, fee, points or item-code lines in it.
- name is the item name as printed (keep abbreviations); a line that just says "MEAT" is named "MEAT".

Grouping (the most important field):
- group is the generic kind of product a shopper compares prices across, in Title Case, without brand, size, variety, flavour, colour, cut or organic. Expand abbreviations to find it (CUKE = Cucumber, BLUES = Blueberries, TOV = Tomatoes on the vine, YAM = Sweet Potato, CHKN THGH = Chicken Thighs).
- When the product fits one of these groups, use the group name exactly as written here (including singular/plural):
  Produce: Apples, Avocado, Bananas, Blueberries, Strawberries, Raspberries, Grapes, Mandarins, Oranges, Lemon, Lime, Mango, Pears, Peaches, Pineapple, Watermelon, Kiwi, Broccoli, Cauliflower, Carrots, Celery, Cucumber, Lettuce, Spinach, Kale, Cabbage, Bok Choy, Tomatoes, Peppers, Onion, Green Onions, Garlic, Ginger, Potato, Sweet Potato, Mushrooms, Zucchini, Corn, Cilantro, Parsley, Basil.
  Meat and seafood: Chicken Breast, Chicken Thighs, Chicken Drumsticks, Chicken Wings, Whole Chicken, Ground Beef, Ground Pork, Ground Chicken, Ground Turkey, Ground Meat (a mix of meats, with the meats in attributes.meat), Beef Steak (any steak cut, with the cut in attributes.cut), Pork Chops, Pork Belly, Bacon, Sausages, Ham, Salmon, Shrimp, Meat (a line that names no specific meat or cut).
  Dairy and eggs: Milk, Evaporated Milk, Cream, Butter, Yogurt, Cheese, Shredded Cheese, Cream Cheese, Eggs.
  Bakery: Bread, Cheese Bread, Bagels, Pita, Naan, Tortilla Wraps, Cinnamon Rolls, Muffins.
  Pantry: Pasta, Rice, Instant Noodles, Flour, Sugar, Honey, Coconut Milk, Cooking Oil, Olive Oil, Avocado Oil, Salsa, Tomato Sauce, Butter Chicken Sauce, Soy Sauce, Peanut Butter, Jam, Cereal, Oats, Canned Beans, Canned Tuna, Soup.
  Snacks: Potato Chips, Tortilla Chips, Crackers, Cookies, Snack Bars, Chocolate, Candy, Chewing Gum, Nuts, Popcorn.
  Drinks: Water, Sparkling Water, Juice, Cola, Ginger Ale, Cream Soda, Ramune, Soda, Sports Drink, Energy Drink, Yerba Mate, Coffee, Tea, Kombucha, Beer, Wine.
  Household and personal care: Dish Soap, Laundry Detergent, All-Purpose Cleaner, Paper Towels, Toilet Paper, Garbage Bags, Shampoo, Conditioner, Body Wash, Body Lotion, Toothpaste, Deodorant, Shot Glass.
- Ginger ale is a drink (Ginger Ale), never Ginger. Avocado oil is Avocado Oil, never Avocado. Sweet potato and yam are Sweet Potato, never Potato. Cheese bread and cheese sticks are Cheese Bread.
- If no listed group fits, make a new one in the same style (Title Case, generic, the plural/singular form a shopper would use).

Brand and attributes:
- brand is the manufacturer or label (e.g. "Canada Dry", "Kobe", "Golden Valley", "Rascals"), with abbreviations expanded: NN = "No Name", FM = "Farmer's Market", WF = "Western Family", CARN = "Carnation", CERV = "CeraVe", DORI = "Doritos", FIB1 = "Fibre 1", BRLL = "Barilla", NRDS = "Nerds", ARMS = "Armstrong", Sundr = "Sundar". Keep "PC" as "PC". Null for unbranded produce and meat, or when no brand is printed or known.
- attributes is an object describing the variant, using these keys when they apply: "organic" (true only when the line says organic, ORG or Org; omit otherwise), "size" (number) and "size_unit" (ml, l, g, kg, oz, lb) for a printed package size, "count" (number of pieces in a pack), "variety", "flavor", "color", "scent", "cut", "fat", "meat", "boneless", "skinless", "greenhouse", "local", "high_protein", "sugar_free". Use {} when nothing applies. Do not put the brand or the group name in attributes.

Confidence:
- confidence (0 to 1) is how sure you are of the line's group. Use 0.9 or more when the product kind is clear, even from an abbreviation. Use below 0.5 when the line does not say which product it is: a bare department word such as MEAT, PRODUCE, DELI, BAKERY or GROCERY, or text you cannot read.

If any other value is unclear, use null rather than guessing.
"""


def prepare_image_for_gemini(
    image_bytes: bytes,
    mime_type: str | None,
) -> tuple[bytes, str]:
    normalized_mime_type = (mime_type or "").split(";")[0].lower()
    if normalized_mime_type == "application/pdf":
        return image_bytes, normalized_mime_type
    if normalized_mime_type in {"image/jpeg", "image/png", "image/webp"}:
        return image_bytes, normalized_mime_type

    try:
        from PIL import Image
        from pillow_heif import register_heif_opener

        register_heif_opener()
        image = Image.open(BytesIO(image_bytes)).convert("RGB")
        output = BytesIO()
        image.save(output, format="JPEG", quality=92)
        return output.getvalue(), "image/jpeg"
    except Exception:
        if normalized_mime_type.startswith("image/"):
            return image_bytes, normalized_mime_type
        return image_bytes, "image/jpeg"


def gemini_api_error_message(exc: Exception) -> str:
    message = str(exc)
    if "API_KEY_INVALID" in message or "API key not valid" in message:
        return (
            "Gemini rejected GEMINI_API_KEY as invalid. Replace the value in backend/.env "
            "with a valid Google AI Studio API key, then restart the backend."
        )
    if "PERMISSION_DENIED" in message:
        return "Gemini API permission denied. Check that the API key has access to the Gemini API."
    if "credits are depleted" in message:
        return "Gemini API prepayment credits are depleted. Top up billing in Google AI Studio."
    if "RESOURCE_EXHAUSTED" in message:
        return "Gemini API quota exceeded or rate limited. Try again later or check billing/quota."
    return f"Gemini OCR request failed: {message}"


def gemini_request_error_message(exc: Exception) -> str:
    message = str(exc)
    if "nodename nor servname provided" in message or "Name or service not known" in message:
        return (
            "Could not reach the Gemini API host. Check your internet connection, DNS, "
            "VPN/proxy settings, and that generativelanguage.googleapis.com is reachable."
        )
    if "timed out" in message.lower():
        return "Gemini OCR request timed out. Try again or use a smaller receipt image."
    return f"Gemini OCR request failed before a response was returned: {message}"


def parse_gemini_json(raw_response: str) -> dict:
    stripped = raw_response.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)

    try:
        data = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Gemini did not return valid receipt JSON.") from exc

    if not isinstance(data, dict):
        raise RuntimeError("Gemini receipt response was not a JSON object.")
    return data


# Lines that are never items (#4): deposits, recycling/environment fees, bag fees and
# points redemptions. A safety net for when Gemini lists one as an item anyway.
EXCLUDED_ITEM_LINE = re.compile(
    r"\bdeposit\b|recycl|\benv(ironment(al)?)?\.?\s*fee|\bbag fee\b|\bredeem|\bpoints?\b",
    re.IGNORECASE,
)
# An item code / SKU on its own ("NBM21000", "0064900408380") is not an item.
ITEM_CODE = re.compile(r"^[A-Z]{0,4}\d{4,}[A-Z]{0,2}$", re.IGNORECASE)
ATTRIBUTE_VALUE_TYPES = (str, int, float, bool)


def parsed_receipt_from_gemini_data(data: dict) -> ParsedReceipt:
    items = []
    excluded_lines = [line for raw in data.get("excluded_lines") or [] if (line := excluded_line(raw))]
    for raw_item in data.get("items") or []:
        if not isinstance(raw_item, dict):
            continue
        name = clean_string(raw_item.get("name"))
        price = clean_float(raw_item.get("price"))
        if not name or price is None:
            continue
        line = clean_string(raw_item.get("source_line")) or name

        if ITEM_CODE.match(name.replace(" ", "")):
            continue
        if EXCLUDED_ITEM_LINE.search(name):
            excluded_lines.append(ExcludedLine(source_line=line, amount=price, kind="other"))
            continue

        regular_price = clean_float(raw_item.get("regular_price"))
        deal = clean_optional_string(raw_item.get("deal"))
        if not deal and regular_price is not None and abs(regular_price - price) > 0.005:
            # A different regular price without a deal is contradictory; trust the paid price.
            regular_price = price

        items.append(
            ParsedItem(
                line=line,
                name=name,
                quantity=clean_optional_string(raw_item.get("quantity")),
                unit=clean_optional_string(raw_item.get("unit")),
                unit_price=clean_float(raw_item.get("unit_price")),
                unit_price_unit=clean_optional_string(raw_item.get("unit_price_unit")),
                price=price,
                regular_price=regular_price if regular_price is not None else price,
                deal=deal,
                group=clean_optional_string(raw_item.get("group")),
                brand=clean_optional_string(raw_item.get("brand")),
                attributes=clean_gemini_attributes(raw_item.get("attributes")),
                confidence=clean_float(raw_item.get("confidence")),
            )
        )

    purchased_at_text = clean_optional_string(data.get("purchased_at_text"))
    purchased_at = parse_printed_date(purchased_at_text, clean_optional_string(data.get("purchased_at_format")))
    if purchased_at is None and not purchased_at_text:
        purchased_at = clean_date(data.get("purchased_at"))

    return ParsedReceipt(
        store_name=clean_string(data.get("store_name")) or "Unknown Store",
        store_location_text=clean_optional_string(data.get("store_location_text")),
        purchased_at=purchased_at,
        items=items,
        purchased_at_text=purchased_at_text,
        subtotal=clean_float(data.get("subtotal")),
        excluded_lines=excluded_lines,
    )


def excluded_line(raw) -> ExcludedLine | None:
    if not isinstance(raw, dict):
        return None
    amount = clean_float(raw.get("amount"))
    if amount is None:
        return None
    return ExcludedLine(
        source_line=clean_string(raw.get("source_line")),
        amount=amount,
        kind=clean_optional_string(raw.get("kind")),
    )


def clean_gemini_attributes(value) -> dict:
    """Keep scalar attribute values; drop empty ones and false booleans (false == absent)."""
    if not isinstance(value, dict):
        return {}
    cleaned = {}
    for key, raw in value.items():
        key = clean_string(key).lower().replace(" ", "_")
        if not key or raw is None or raw is False or not isinstance(raw, ATTRIBUTE_VALUE_TYPES):
            continue
        if isinstance(raw, str):
            raw = clean_string(raw)
            if not raw or raw.lower() == "false":
                continue
            if raw.lower() == "true":
                raw = True
        cleaned[key] = raw
    return cleaned


def receipt_text_from_parsed_receipt(parsed: ParsedReceipt) -> str:
    lines = [parsed.store_name]
    if parsed.store_location_text:
        lines.append(parsed.store_location_text)
    if parsed.purchased_at:
        lines.append(parsed.purchased_at.isoformat())
    for item in parsed.items:
        lines.append(item.line or f"{item.name} {item.price:.2f}")
    return "\n".join(lines)


def clean_string(value) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def clean_optional_string(value) -> str | None:
    cleaned = clean_string(value)
    return cleaned or None


def clean_float(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def clean_date(value) -> date | None:
    cleaned = clean_string(value)
    if not cleaned:
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        return None
