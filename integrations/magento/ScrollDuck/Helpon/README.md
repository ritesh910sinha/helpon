# ScrollDuck_Helpon (Magento 2 module)

Adds the Helpon AI shopping assistant to a Magento 2.4 storefront. Works with Luma and Hyvä.

What it does:
- loads the Helpon widget script on every storefront page except checkout
- on product pages, passes the product's SKU and name so answers are about **this** product,
  and shows an "Ask about this product" button
- adds the Helpon host to Magento's Content Security Policy (script-src, connect-src)
- uses no inline JavaScript (configuration goes in `data-*` attributes)

The module contains no AI logic. Chat, search and answers all come from the Helpon API.

## Install (development)

```bash
mkdir -p app/code/ScrollDuck
cp -r <helpon-repo>/integrations/magento/ScrollDuck/Helpon app/code/ScrollDuck/Helpon
bin/magento module:enable ScrollDuck_Helpon
bin/magento setup:upgrade
bin/magento cache:flush
```

## Configure

Stores > Configuration > ScrollDuck > Helpon AI Shopping Assistant:

| Field | Value |
|---|---|
| Enable | Yes |
| Helpon API URL | e.g. `https://chat.example.com` (local HTTPS store: `https://localhost:8443`, see `make run-https`) |
| Site Key | the public `site_key` of this store in Helpon's `config/tenants.yaml` |

In Helpon's `config/tenants.yaml`, the store's URL (e.g. `https://demo.local`) must be listed
under `allowed_origins` for that tenant, or the API refuses the requests.

## Appearance: full control over the chat's look

Everything is optional. Empty fields fall back to the look configured for this store in Helpon
(`config/tenants.yaml`), and then to the widget's defaults. All settings work per store view.

| Admin group | What you control |
|---|---|
| Appearance (switch "Use These Settings" on) | colours (native colour pickers), font (store font / default / custom family), font size, corner radius, shadow, window width and height |
| Chat Button | show or hide the floating button, its text, left or right corner, an icon |
| Chat Window Header | title, subtitle, logo |
| Product Cards | layout (list, grid, carousel), image shape, price, stock status, button text, max cards |
| Advanced Styling | take colour and font from the theme (Hyvä/Tailwind CSS variable), custom CSS |

### Styling from your theme's CSS

The widget renders in a Shadow DOM, so the shop's CSS can't break it by accident. To style it on purpose,
target its parts from your theme:

```css
#helpon-root::part(card)        { border-radius: 0; border: 1px solid #c9a227; }
#helpon-root::part(card-price)  { font-weight: 700; }
#helpon-root::part(launcher)    { text-transform: uppercase; }
```

Parts: `launcher`, `launcher-icon`, `launcher-label`, `panel`, `header`, `header-logo`, `header-title`,
`header-subtitle`, `close`, `log`, `message`, `message-bot`, `message-user`, `chips`, `chip`, `form`,
`input`, `send`, `cards`, `card`, `card-image`, `card-body`, `card-title`, `card-price`, `card-stock`,
`card-button`.

Or put CSS in *Advanced Styling > Custom CSS*. It is applied inside the widget, where the same elements
use classes (`.card`, `.chip`, `.launcher`…).

### Notes

- The settings travel to the widget as a `data-theme` attribute: no inline JavaScript, so it works with
  strict CSP and Hyvä.
- Uploaded logo and icon files go to `pub/media/scrollduck/helpon/`.
- After changing settings, flush the full page cache (`bin/magento cache:flush full_page`) to see them
  on cached pages.
