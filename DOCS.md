# Supreme Auto-Checkout Bot -- Service Documentation

## Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [How It Works](#how-it-works)
- [Module Reference](#module-reference)
- [Configuration Reference](#configuration-reference)
- [CLI Commands](#cli-commands)
- [Proxy Setup](#proxy-setup)
- [Captcha Handling](#captcha-handling)
- [Human-Like Behavior](#human-like-behavior)
- [Session Results and Monitoring](#session-results-and-monitoring)
- [Profile Security](#profile-security)
- [Dependencies](#dependencies)

---

## Overview

Supreme Bot is an automated checkout service for [Supreme](https://us.supreme.com) weekly drops. It is designed for people with full-time jobs who cannot manually attend drops during work hours.

The bot:

1. Sleeps until just before the configured drop time.
2. Monitors a Supreme category page for products matching your keywords.
3. Launches concurrent browser sessions (one per requested size/color combination) to check out the item.
4. Fills out the Shopify checkout form with your saved profile, solves captchas if needed, and submits the order.
5. Reports a summary of which sessions succeeded and which failed.

All browser sessions run on mobile emulation (iPhone 14 Pro Max) via Playwright WebKit for faster page loads, and use randomized delays to mimic human interaction.

---

## Architecture

```
supreme-bot/
├── main.py              # CLI entry point
├── config.py            # Settings loaded from .env
├── task_controller.py   # Orchestrator (monitor -> checkout)
├── monitor.py           # Product drop monitor
├── session.py           # Per-size checkout session
├── captcha_solver.py    # hCaptcha detection and solving
├── stealth.py           # Anti-fingerprinting wrapper
├── proxy_manager.py     # Proxy rotation
├── db.py                # Encrypted profile storage (SQLite)
├── models.py            # Data classes and enums
├── .env.example         # Template for environment variables
└── requirements.txt     # Python dependencies
```

### Data Flow

```
                          .env
                           |
                      +---------+
                      | config  |
                      +---------+
                           |
  python main.py run       |
        |                  v
        v           +----------------+
    main.py ------> | TaskController |
                    +----------------+
                      |            |
              Phase 1 |            | Phase 2
                      v            v
              +-----------+   +-------------------+
              |  Product  |   | CheckoutSession   |
              |  Monitor  |   | (one per size)    |
              +-----------+   +-------------------+
                    |               |       |
                    v               v       v
              polls Supreme    CaptchaSolver  ProxyManager
              category page    (2Captcha /    (round-robin
              with jitter      Anti-Captcha)   from file)
                    |               |
                    v               v
              finds matching   fills Shopify
              product URL      checkout form
                                    |
                                    v
                              submits order
                                    |
                                    v
                              SESSION RESULTS
                              summary table
```

---

## How It Works

### Phase 1 -- Product Monitoring

1. The bot reads the configured `DROP_TIME` and sleeps until 1.3 seconds before that time.
2. It opens a WebKit browser with iPhone 14 Pro Max emulation and navigates directly to `https://us.supreme.com/collections/{TARGET_CATEGORY}`.
3. It scrapes all product links on the page and checks each title against `TARGET_KEYWORDS`. All keywords must be present (AND logic, case-insensitive).
4. If no match is found, it waits a random 1.5--3.0 seconds (jitter) and polls again.
5. Once a matching product is found, Phase 2 begins.
6. If no product is found within 30 minutes, the bot exits with a timeout error.

### Phase 2 -- Concurrent Checkout

1. One `CheckoutSession` is spawned for each combination of size and color (the matrix of `TARGET_SIZES` x `TARGET_COLORS`). Each runs in its own browser instance.
2. Each session:
   - Opens the product page URL found in Phase 1.
   - Checks for out-of-stock indicators. If OOS, polls the page every 3--5 seconds for up to 10 minutes waiting for a restock.
   - Clicks the matching color swatch (if `TARGET_COLORS` is set).
   - Selects the target size from the dropdown (or assumes single-size if no dropdown exists).
   - Clicks "Add to Cart."
   - Navigates to the Shopify checkout page.
   - Fills all shipping and payment fields from the saved profile.
   - Detects and solves hCaptcha if present (via 2Captcha or Anti-Captcha), with a human-speed delay before injecting the token.
   - Submits the order.
   - Waits up to 30 seconds for an order confirmation page.
   - On failure, retries the checkout up to 10 times before giving up.
   - If the item goes OOS mid-checkout, waits for restock and restarts the flow.
3. After all sessions complete, the bot prints a summary table and exits.

---

## Module Reference

### `main.py`

CLI entry point. Uses `argparse` to expose five subcommands: `run`, `add-profile`, `list-profiles`, `delete-profile`, and `generate-key`. The `run` subcommand accepts a `--dry-run` flag for testing. Sets up logging with timestamps and dispatches to the appropriate handler function.

### `config.py`

Configuration management using `pydantic-settings`. Loads all settings from a `.env` file in the project root. Provides computed properties for `keywords` (comma-split, lowercased list), `sizes` (comma-split list), `colors` (comma-split list), and `proxy_file` (resolved to an absolute path). Validates `DROP_TIME` as an ISO-8601 datetime.

### `task_controller.py`

The central orchestrator. Loads the checkout profile from the encrypted database, initializes the proxy manager and captcha solver, then runs two phases sequentially:

- **Phase 1**: Creates a `ProductMonitor` and waits for it to find a matching product (30-minute timeout).
- **Phase 2**: Spawns one `CheckoutSession` per (size, color) combination as concurrent async tasks, waits for all to complete, collects results, and prints a summary.

### `monitor.py`

Polls the Supreme category page at randomized intervals. Key behavior:

- **Pre-drop sleep**: Calculates the time delta to `DROP_TIME - 1.3 seconds` and sleeps until then.
- **Scraping**: Navigates directly to `https://us.supreme.com/collections/{category}` and queries all `a[href*="/products/"]` elements, extracting titles and URLs.
- **Keyword matching**: All keywords must appear in the product title (case-insensitive AND match). Supreme's inconsistent capitalization is handled automatically.
- **Jitter**: Random 1.5--3.0 second delay between poll cycles.
- **Dry-run mode**: When `--dry-run` is active, skips the drop-time wait and starts polling immediately.

### `session.py`

Handles the full checkout flow for a single size/color combination. Key components:

- **Color selection**: Clicks the matching color swatch on the product page before selecting size. Supports multiple selector strategies (data attributes, aria labels, swatch classes). Gracefully skips if no color is configured or no swatch is found.
- **Size selection**: Evaluates the size dropdown options and selects the matching one.
- **Cart and checkout**: Clicks "Add to Cart," navigates to checkout, fills all Shopify form fields.
- **Payment iframe handling**: Detects Shopify payment iframes (`card-fields`, `shopifypaymentsapp`) and fills card details inside them, with a fallback to main-page fields.
- **Retry logic**: Up to 10 attempts per checkout. Between retries, waits 2--4 seconds.
- **Out-of-stock detection**: Checks for "sold out," "out of stock," or "unavailable" text on the page.
- **Restock polling**: When an item is detected as OOS (either on initial load or mid-checkout), the session polls the product page every 3--5 seconds for up to 10 minutes. If the item comes back in stock, the checkout flow restarts automatically.
- **Dry-run mode**: When active, the session goes through the entire flow but stops before submitting the order, returning a success result marked `(dry run)`.

### `captcha_solver.py`

Detects hCaptcha challenges and solves them using an external API. Supports two providers:

- **2Captcha** (`2captcha-python` package)
- **Anti-Captcha** (`anticaptchaofficial` package)

If the primary provider fails, it automatically falls back to the other provider. After receiving the token, the solver waits 2--4 seconds (simulating human solve time) before injecting it into both `h-captcha-response` and `g-recaptcha-response` hidden form fields, followed by a 0.5--1.5 second post-injection delay.

### `stealth.py`

A thin wrapper around `playwright-stealth`. Applies anti-fingerprinting patches (WebGL noise, navigator overrides, etc.) to each browser page. Gracefully no-ops if the package is not installed.

### `proxy_manager.py`

Loads proxies from a text file and rotates through them in round-robin order using `itertools.cycle`. Supports three proxy formats (see [Proxy Setup](#proxy-setup)). If no proxy file is found, the bot runs without proxies.

### `db.py`

SQLite-backed profile storage with Fernet (AES-128) encryption. Sensitive fields (email, card number, card expiry, card CVV) are encrypted at rest. Uses WAL journal mode for safe concurrent reads. Stores the database as `profiles.db` in the project root.

### `models.py`

Data classes used throughout the project:

| Class | Fields | Purpose |
|-------|--------|---------|
| `Profile` | name, first/last name, email, phone, address, card info | Checkout profile |
| `Product` | title, url, category | Matched product from monitor |
| `SessionStatus` | PENDING, RUNNING, SUCCESS, OUT_OF_STOCK, FAILED, CANCELLED | Enum for session outcomes |
| `TaskResult` | size, status, color, product, message, order_number | Result returned by each session |

---

## Configuration Reference

All configuration is done through a `.env` file in the project root. Copy `.env.example` to `.env` and fill in your values.

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `CAPTCHA_API_KEY` | No | `""` | API key from your captcha solving service (2Captcha or Anti-Captcha). Required if the site presents captchas. |
| `CAPTCHA_PROVIDER` | No | `2captcha` | Which captcha service to use. Accepted values: `2captcha`, `anticaptcha`, `anti-captcha`. |
| `DB_ENCRYPTION_KEY` | Yes | `""` | Fernet key used to encrypt sensitive profile data. Generate one with `python main.py generate-key`. |
| `PROXY_FILE_PATH` | No | `proxies.txt` | Path to the proxy list file. Relative paths are resolved from the project root. |
| `DROP_TIME` | Yes | -- | The date and time of the Supreme drop in ISO-8601 format with timezone. Example: `2026-03-19T11:00:00-04:00`. |
| `TARGET_CATEGORY` | No | `new` | The Supreme collection/category to monitor. Examples: `new`, `sweatshirts`, `t-shirts`, `jackets`, `hats`, `accessories`. |
| `TARGET_KEYWORDS` | Yes | `""` | Comma-separated keywords that must ALL appear in the product title. Example: `zip up,logo`. |
| `TARGET_SIZES` | Yes | `""` | Comma-separated list of sizes to attempt checkout for. Example: `Small,Medium,Large`. |
| `TARGET_COLORS` | No | `""` | Comma-separated list of color variants to target. The monitor only opens product cards whose title or image alt includes one of these colors (case-insensitive). One session is launched per (size, color) combination. Example: `Black,Navy`. If empty, color filtering is skipped. |
| `PROFILE_NAME` | No | `default` | Name of the checkout profile to use (as stored in the profile database). |
| `MAX_SESSIONS` | No | `2` | Maximum number of concurrent browser sessions. Recommended to keep at 2 when using a single local proxy to avoid rate limiting. |
| `HEADLESS` | No | `true` | Run browsers in headless mode (`true`) or show the browser window (`false`). Set to `false` for debugging. On drop day, non-headless and residential proxies can help avoid Cloudflare "checking if you're human" challenges. |

---

## Cloudflare and drop day

The bot uses playwright-stealth and staggers session start. If you see Cloudflare challenges, try `HEADLESS=false` and residential proxies; avoid hitting the site with many sessions from the same IP at once.

---

## CLI Commands

All commands are run from the project root as `python main.py <command>`.

### `run`

Launches the bot. Executes the full monitor-then-checkout pipeline using settings from `.env`.

```
python main.py run
```

Use `--dry-run` to test the full flow without submitting orders or waiting for drop time:

```
python main.py run --dry-run
```

### `add-profile`

Interactive prompt to create a checkout profile. Card number and CVV are entered via hidden input (not displayed on screen). The profile is encrypted and saved to `profiles.db`.

```
python main.py add-profile
```

### `list-profiles`

Displays a table of all saved profiles (name, first/last name, email, city, state). Card details are not shown.

```
python main.py list-profiles
```

### `delete-profile`

Deletes a saved profile by name.

```
python main.py delete-profile myprofile
```

### `generate-key`

Generates a new Fernet encryption key. Paste the output into your `.env` file as `DB_ENCRYPTION_KEY`.

```
python main.py generate-key
```

---

## Proxy Setup

Proxies are optional but recommended to reduce the risk of IP-based rate limiting. Create a `proxies.txt` file in the project root (or set `PROXY_FILE_PATH` to a different location).

### Supported Formats

One proxy per line. Lines starting with `#` are treated as comments.

| Format | Example |
|--------|---------|
| `host:port` | `192.168.1.1:8080` |
| `host:port:user:pass` | `192.168.1.1:8080:myuser:mypass` |
| Full URL | `http://myuser:mypass@192.168.1.1:8080` |

### How Proxies Are Used

- Proxies are loaded at startup and cycled in round-robin order.
- The monitor gets the first proxy.
- Each checkout session gets the next proxy in the rotation.
- If no proxy file exists or it is empty, all sessions run on your local IP.

---

## Captcha Handling

The bot handles hCaptcha challenges that Supreme/Shopify may present during checkout.

### Detection

The `CaptchaSolver` checks the page for:
- An `iframe` with `src` containing `hcaptcha.com`
- An element with a `data-sitekey` attribute

### Solving

The sitekey and page URL are sent to the configured captcha-solving service, which returns a token. The token is injected into the page's hidden `h-captcha-response` and `g-recaptcha-response` fields.

### Provider Fallback

If the primary provider (set via `CAPTCHA_PROVIDER`) fails, the bot automatically tries the other provider as a fallback. Both providers use the same `CAPTCHA_API_KEY`.

### Supported Providers

| Provider | Config Value | Package |
|----------|-------------|---------|
| [2Captcha](https://2captcha.com/) | `2captcha` | `2captcha-python` |
| [Anti-Captcha](https://anti-captcha.com/) | `anticaptcha` or `anti-captcha` | `anticaptchaofficial` |

---

## Human-Like Behavior

The bot uses several techniques to appear more like a real human browsing on a phone:

| Technique | Details |
|-----------|---------|
| **Randomized action delays** | 0.3--1.2 seconds between every click, type, and form fill action. |
| **Randomized poll intervals** | 1.5--3.0 seconds between each page refresh while monitoring. |
| **Randomized retry backoff** | 2--4 seconds between checkout retry attempts. |
| **Captcha solve delay** | 2.0--4.0 seconds after receiving the token before injecting it, plus 0.5--1.5 seconds after injection. Prevents suspiciously fast solves. |
| **Mobile device emulation** | Every browser context uses the Playwright "iPhone 14 Pro Max" device profile (viewport, user agent, touch events). |
| **Stealth patches** | `playwright-stealth` modifies navigator properties, WebGL fingerprints, and other browser APIs to avoid bot detection. |

---

## Session Results and Monitoring

After all checkout sessions complete, the bot prints a summary table to the terminal:

```
============================================================
SESSION RESULTS
============================================================
  [OK]   Size Small    Color Black      success
  [OOS]  Size Medium   Color Black      out_of_stock
  [FAIL] Size Large    Color Navy       Checkout retries exhausted without confirmation
============================================================
```

If `TARGET_COLORS` is not set, the color column is omitted.

### Status Codes

| Status | Icon | Meaning |
|--------|------|---------|
| `SUCCESS` | `[OK]` | Order was confirmed. Check your email for a confirmation from Supreme. |
| `OUT_OF_STOCK` | `[OOS]` | The item or size was sold out before checkout could complete. |
| `FAILED` | `[FAIL]` | Checkout failed after all retries. The message field contains the reason. |
| `CANCELLED` | `[CANCEL]` | The session was cancelled (e.g., the bot was stopped manually). |

---

## Profile Security

Checkout profiles contain sensitive data (email, card number, expiry, CVV). The bot protects this data as follows:

- **Encryption at rest**: The four sensitive fields are encrypted using Fernet symmetric encryption (AES-128-CBC with HMAC-SHA256) before being written to the SQLite database.
- **Key management**: The encryption key is stored in your `.env` file as `DB_ENCRYPTION_KEY`. Keep this file private and never commit it to version control.
- **Hidden input**: Card number and CVV are entered via `getpass` (hidden terminal input) when creating a profile.
- **Database file**: `profiles.db` is a local SQLite file stored in the project root. It is not transmitted anywhere.

---

## Dependencies

All dependencies are listed in `requirements.txt`.

| Package | Version | Purpose |
|---------|---------|---------|
| `playwright` | >= 1.40 | Browser automation framework. Drives WebKit sessions for monitoring and checkout. |
| `playwright-stealth` | >= 1.0.6 | Anti-fingerprinting patches for Playwright pages. Helps avoid bot detection. |
| `pydantic-settings` | >= 2.0 | Loads and validates configuration from `.env` files with type safety. |
| `cryptography` | >= 41.0 | Provides Fernet symmetric encryption for securing profile data at rest. |
| `2captcha-python` | >= 1.3 | Python client for the 2Captcha captcha-solving API. |
| `anticaptchaofficial` | >= 1.0.54 | Python client for the Anti-Captcha captcha-solving API. |
| `python-dotenv` | >= 1.0 | Loads environment variables from `.env` files (used by pydantic-settings). |

### System Requirement

After installing the Python packages, you must also install the Playwright browser binary:

```
playwright install webkit
```
