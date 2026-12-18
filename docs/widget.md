# Widget and tenants

## Embed on any website

```html
<script src="https://chat.example.com/widget/widget.js"
        data-api-url="https://chat.example.com"
        data-site-key="pk_yourstore"
        data-page='{"type":"product","sku":"WS07","name":"Juliana Short-Sleeve Tee"}'
        defer></script>

<!-- optional: any element with data-helpon-ask opens the chat and asks its value -->
<button data-helpon-ask="Tell me about this coin">Ask about this coin</button>
```

Or call `Helpon.init({apiUrl, siteKey, page})` yourself and `Helpon.open("question")` from your code.
On Magento the `ScrollDuck_Helpon` module does all of this (see `integrations/magento/ScrollDuck/Helpon/README.md`).

Try it locally: `make run`, then open http://localhost:8000/widget/demo.html.

## Local HTTPS (for https:// stores such as https://demo.local)

Browsers block an `http://` script on an `https://` page, so a local store on HTTPS needs helpon on
HTTPS too. With [mkcert](https://github.com/FiloSottile/mkcert) (already used for the Magento demo):

```bash
mkcert -install          # once per machine (skip if your Magento certificates already work)
make certs               # certs/helpon.pem + certs/helpon-key.pem for localhost (git-ignored)
make run-https           # https://localhost:8443
```

Then use `https://localhost:8443` as the API URL (Magento: Stores > Configuration > ScrollDuck > Helpon), and
open https://localhost:8443/widget/demo.html to test the widget on its own. The store's origin
(e.g. `https://demo.local`) must be in the tenant's `allowed_origins`.

To keep certificate checks on when helpon reads a local Magento with an mkcert certificate, set
`MAGENTO_CA_BUNDLE` in `.env` to the output of `echo "$(mkcert -CAROOT)/rootCA.pem"` and
`MAGENTO_VERIFY_SSL=true`.

## Tenants (`config/tenants.yaml`)

One entry per store: `site_key` (public), `allowed_origins`, `collection`, `language` (`en`/`no` UI
texts), `currency`, `theme_color`, `greeting`, and `starter_prompts` for product pages and other pages
(`{name}` becomes the product name). The API reads this file at start-up, so restart after changes.

## Security model

| Caller | Credential | Protection |
|---|---|---|
| Browser widget | public `site_key` (visible in page source) | origin allow-list, CORS, per-visitor rate limit, input limits |
| Your own servers | secret `API_KEY` header | never put it in a browser |

The site key is like a Google Maps key: it identifies the store, it doesn't prove anything. The origin
check stops other websites from using a store's key in browsers; the rate limit caps abuse from scripts.
Answers are HTML-escaped in the widget before formatting. Product links and images only accept http(s) URLs.

## Conversation memory

The conversation follows the shopper across page loads and new tabs of the same shop: the widget keeps
the server session id, the messages, the product cards and whether the chat was open in
`localStorage` (key `helpon:<site key>`), for 24 hours, the same as the server keeps the history.
It stores at most the last 30 messages and, for cards, only what a card shows. After a reload an open
chat reopens without focusing the input, so a phone keyboard doesn't pop up. The ↻ button in the
header ("New chat") clears it and starts a new server session.

## Theming: full control over the look

The look is built from four layers. Each one only overrides what it sets; empty values never override.

1. The widget's defaults.
2. The store's `theme` in `config/tenants.yaml` (returned by `/widget/config`). The old `theme_color` still works as the primary colour.
3. The `data-theme` attribute on the script tag (JSON). The Magento module fills this from the admin.
4. `Helpon.init({ theme: {...} })` when you initialise it in code.

If `auto.enabled` is on, the primary colour is then read from a CSS variable of the page (Hyvä: `--color-primary`) and the page font is used.

```yaml
theme:
  colors: { primary: "#8a6d1d", on_primary: "#ffffff", text: "#1d1d1f", background: "#ffffff",
            surface: "#f6f7f9", bot_bubble: "#ffffff", user_bubble: "", border: "#e4e6ea" }
  font_family: inherit        # inherit = the shop's font
  font_size: 14px
  radius: 12px
  shadow: true
  panel:    { width: 380px, height: 560px }
  launcher: { show: true, label: "Ask us", position: right, offset_x: 20px, offset_y: 20px, icon_url: "" }
  header:   { title: "", subtitle: "", logo_url: "" }
  cards:    { layout: list, image_ratio: "1 / 1", show_price: true, show_stock: true, button_label: "", max: 3 }
  custom_css: ".card { border-radius: 0 }"
  auto:     { enabled: false, primary_var: --color-primary, use_page_font: true }
```

Card layouts are `list`, `grid` and `carousel`; `max` is clamped to 1–6.

### Styling from the shop's own CSS

The widget renders in a Shadow DOM, so shop CSS can't break it by accident. Style it on purpose with `::part()`:

```css
#helpon-root::part(card)       { border-radius: 0; }
#helpon-root::part(card-price) { font-weight: 700; }
```

Parts: launcher, launcher-icon, launcher-label, panel, header, header-logo, header-title, header-subtitle, close, log, message, message-bot, message-user, chips, chip, form, input, send, cards, card, card-image, card-body, card-title, card-price, card-stock, card-button. They are also available as `Helpon.parts`.

`custom_css` is placed as text in a `<style>` inside the Shadow DOM. It can only style the widget, and characters that could break out of a value (`; { } < >`) are stripped from the individual theme values.

### Tests

`npm install && npm test` runs the jsdom tests in `tests/widget/` (layer order, escaping, layouts, launcher options, `data-theme`).
