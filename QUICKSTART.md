# Supreme Bot -- Quick Start Guide

This guide will walk you through setting up the bot from scratch. You should be up and running in about 10 minutes.

---

## 1. Prerequisites

Before you start, make sure you have:

- **Python 3.10 or newer** installed on your computer.
  - Check by opening a terminal and running: `python --version`
  - If you don't have it, download it from [python.org](https://www.python.org/downloads/). During installation on Windows, check the box that says **"Add Python to PATH"**.
- **A 2Captcha account** (recommended). Sign up at [2captcha.com](https://2captcha.com/) and add some balance. You will need the API key from your dashboard. This costs roughly $2-3 per 1000 solves.
- **Your payment and shipping info** ready to enter.

---

## 2. Install the Bot

Open a terminal (Command Prompt or PowerShell on Windows, Terminal on Mac) and navigate to the bot folder:

```
cd path\to\supreme-bot
```

Install all Python dependencies:

```
pip install -r requirements.txt
```

Then install the browser engine the bot uses:

```
playwright install webkit
```

This downloads a lightweight WebKit browser -- it only needs to be done once.

---

## 3. Generate Your Encryption Key

The bot encrypts your card details before saving them. You need to generate a unique key first:

```
python main.py generate-key
```

This will print something like:

```
Generated Fernet encryption key (paste into .env as DB_ENCRYPTION_KEY):

  b'abc123...'
```

Copy that entire key string. You will paste it in the next step.

---

## 4. Create Your .env File

Copy the example config file to create your own:

**Windows (Command Prompt):**
```
copy .env.example .env
```

**Mac / Linux:**
```
cp .env.example .env
```

Now open `.env` in any text editor and fill in each value. Here is what each setting means:

### Captcha Settings

```
CAPTCHA_API_KEY=paste_your_2captcha_api_key_here
CAPTCHA_PROVIDER=2captcha
```

- `CAPTCHA_API_KEY` -- Your API key from [2captcha.com](https://2captcha.com/). Find it on your 2Captcha dashboard.
- `CAPTCHA_PROVIDER` -- Leave this as `2captcha` unless you are using Anti-Captcha instead.

### Encryption Key

```
DB_ENCRYPTION_KEY=paste_the_key_from_step_3_here
```

Paste the full key you generated in Step 3.

### Drop Schedule

```
DROP_TIME=2026-03-19T11:00:00-04:00
```

This is when the Supreme drop happens. The format is: `YYYY-MM-DDThh:mm:ss-TZ:00`

- Supreme US drops are typically **Thursdays at 11:00 AM Eastern**.
- `-04:00` is Eastern Daylight Time (EDT, used March--November).
- `-05:00` is Eastern Standard Time (EST, used November--March).
- If you are in a different timezone, convert to your local time and adjust the offset.

**Examples:**
| Timezone | DROP_TIME value |
|----------|----------------|
| Eastern (EDT) | `2026-03-19T11:00:00-04:00` |
| Central (CDT) | `2026-03-19T10:00:00-05:00` |
| Pacific (PDT) | `2026-03-19T08:00:00-07:00` |

### Target Product

```
TARGET_CATEGORY=sweatshirts
TARGET_KEYWORDS=zip up,logo
TARGET_SIZES=Small,Medium,Large
TARGET_COLORS=Black
```

- `TARGET_CATEGORY` -- The section of the Supreme site to monitor. The bot navigates directly to `https://us.supreme.com/collections/{category}`. Common values:
  - `new` (all new items)
  - `t-shirts`
  - `sweatshirts`
  - `jackets`
  - `pants`
  - `hats`
  - `accessories`
  - `bags`
  - `skate`
- `TARGET_KEYWORDS` -- Words that must ALL appear in the product name, separated by commas. **Case does not matter** -- the bot matches regardless of Supreme's capitalization. The more specific you are, the better. Example: if you want the "Box Logo Zip Up Hoodie," use `box logo,zip up`.
- `TARGET_SIZES` -- The sizes you want to buy, separated by commas.
- `TARGET_COLORS` -- The color(s) you want, separated by commas. Example: `Black` or `Black,Navy`. When set, the monitor only opens product cards whose title or image alt includes that color, so you don't need to add the color to your keywords. If empty, the bot skips color filtering. When both sizes and colors are set, the bot launches one session per combination (e.g., Small/Black, Small/Navy, Medium/Black, etc.).

### Checkout Profile

```
PROFILE_NAME=default
```

The name of the saved profile to use for checkout. If you only have one profile, leave this as `default`.

### Bot Settings

```
MAX_SESSIONS=2
HEADLESS=true
```

- `MAX_SESSIONS` -- Maximum browser sessions to run at once. Default is `2`, which is safe for a single local proxy. Only increase if you have multiple proxy IPs.
- `HEADLESS` -- Set to `true` to run invisibly (recommended). Set to `false` if you want to watch the browser do its thing (useful for testing).

---

## 5. Save Your Checkout Profile

Run this command and follow the prompts:

```
python main.py add-profile
```

It will ask for:

| Prompt | What to Enter |
|--------|--------------|
| Profile name | A name for this profile, e.g. `default` |
| First name | Your first name as it appears on your card |
| Last name | Your last name as it appears on your card |
| Email | Your email address |
| Phone | Your phone number |
| Address line 1 | Your street address |
| Address line 2 | Apartment/unit number (press Enter to skip) |
| City | Your city |
| State | Your state abbreviation, e.g. `NY`, `CA` |
| ZIP code | Your ZIP code |
| Country | Press Enter for US, or type your country code |
| Card number | Your card number (hidden as you type) |
| Card expiry | Expiration date in `MM/YY` format |
| Card CVV | Your 3-digit security code (hidden as you type) |

Your card number and CVV are **hidden** while you type them, and they are **encrypted** before being stored.

To verify your profile was saved:

```
python main.py list-profiles
```

---

## 6. Test with a Dry Run (Recommended First Time)

Before the real drop, test that everything works:

```
python main.py run --dry-run
```

This does everything the real run does **except**:
- It does not wait for the drop time (starts immediately).
- It does not submit the final order (stops right before payment).

Set `HEADLESS=false` in your `.env` to watch the browser go through the flow. This is the best way to verify your profile, keywords, and selectors are working.

---

## 7. Run the Bot for Real

When you are ready (ideally a few minutes before the drop time):

```
python main.py run
```

**What happens next:**

1. The bot will say it is sleeping until the drop time.
2. About 1.3 seconds before the drop, it starts refreshing the category page.
3. Once it finds your product, it launches checkout sessions for each size/color combination.
4. If an item is out of stock, the bot will keep polling for up to 10 minutes in case of a restock.
5. When everything is done, it prints a results summary.

You can leave it running and go about your day. Check back after the drop time.

---

## 8. Reading the Results

After the bot finishes, you will see a summary like this:

```
============================================================
SESSION RESULTS
============================================================
  [OK]   Size Small    Color Black      success
  [OOS]  Size Medium   Color Black      out_of_stock
  [FAIL] Size Large    Color Navy       Checkout retries exhausted without confirmation
============================================================
```

| Status | What It Means | What to Do |
|--------|--------------|------------|
| `[OK]` | Order was placed successfully. | Check your email for a Supreme order confirmation. |
| `[OOS]` | That size/color sold out and did not restock within 10 minutes. | Nothing you can do -- the item was gone. |
| `[FAIL]` | Checkout hit an error after all retry attempts. | Check the message for details. May be a site change or a payment issue. |
| `[CANCEL]` | The session was manually stopped. | Only happens if you interrupted the bot. |

---

## 9. Optional: Using Proxies

Proxies help avoid rate limiting if you run multiple sessions. They are **not required** for basic use.

To set up proxies:

1. Create a file called `proxies.txt` in the bot folder.
2. Add one proxy per line in any of these formats:

```
# Simple (no auth)
192.168.1.1:8080

# With username and password
192.168.1.1:8080:myuser:mypass

# Full URL (HTTP/HTTPS/SOCKS5)
http://myuser:mypass@192.168.1.1:8080

# Infatica rotating residential (SOCKS5 recommended; use credentials from Infatica dashboard)
socks5://lyzJKqqWhQ7XRZ1i0cMz_c_US:sDlgfKiI@pool.infatica.io:10000
```

3. The bot will automatically rotate through them. For services like **Infatica**, use one line per port (e.g. `10000`, `10001`) if you want a different IP per session, or a single line for rotating on the same port.

---

## 10. Managing Multiple Profiles

If you are setting this up for multiple people (different addresses/cards), create a profile for each person:

```
python main.py add-profile
```

Give each profile a unique name (e.g., `john`, `sarah`). Then change `PROFILE_NAME` in `.env` to match whoever's turn it is:

```
PROFILE_NAME=john
```

To see all saved profiles:

```
python main.py list-profiles
```

To remove a profile:

```
python main.py delete-profile john
```

---

## 11. Troubleshooting

### "Profile not found" error

You need to create a profile first. Run `python main.py add-profile`.

### "DB_ENCRYPTION_KEY is not set" error

Make sure your `.env` file has the encryption key from Step 3. Double-check there are no extra spaces or quotes around the value.

### "TARGET_SIZES is empty" error

Add at least one size to `TARGET_SIZES` in your `.env` file. Example: `TARGET_SIZES=Medium`.

### Bot timed out without finding the product

- Double-check your `TARGET_KEYWORDS`. They must match the product title on the Supreme website exactly. Check spelling and try fewer/broader keywords.
- Make sure `TARGET_CATEGORY` is correct. If unsure, use `new` to search all new items.
- Confirm the `DROP_TIME` is correct. Supreme US drops are typically Thursdays at 11:00 AM Eastern.

### Size not found

The size string must match what appears in the Supreme dropdown. Common values are `Small`, `Medium`, `Large`, `XLarge`. Check the site for exact spelling.

### Captcha solve failures

- Verify your `CAPTCHA_API_KEY` is correct and your 2Captcha account has balance.
- The bot will automatically try the fallback provider if the primary one fails.

### "playwright install webkit" fails

Make sure you have an internet connection. On some systems you may need to run the command as administrator or use `python -m playwright install webkit`.

### I see Cloudflare "checking if you're human"

Try `HEADLESS=false` and use residential proxies. The bot staggers session start and uses stealth; non-headless and a good proxy often help on drop day.

### I want to test without buying anything

Use dry-run mode: `python main.py run --dry-run`. This skips the drop-time wait and stops before submitting the order. Combine with `HEADLESS=false` in your `.env` to watch the browser go through the full flow. You can also stop the bot at any time with `Ctrl+C`.

---

## Quick Reference

```
python main.py generate-key      # Generate encryption key (one time)
python main.py add-profile       # Save your checkout info
python main.py list-profiles     # View saved profiles
python main.py delete-profile X  # Delete profile named X
python main.py run               # Launch the bot
python main.py run --dry-run     # Test without buying anything
```
