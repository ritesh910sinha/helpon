# Standalone widget + thin Magento module

## Context
The assistant should be sellable to stores on any platform, but feel native on Magento.

## Decision
All UI lives in one framework-free JS file (Shadow DOM, streaming, cards). Browsers authenticate
with a public site key, an origin allow-list and rate limits per tenant. The Magento module only loads
the script with page context, adds the product button and admin settings, and whitelists the host in
CSP. It uses no inline JS, so it works with Hyvä and strict CSP.

## Consequences
+ same widget for Magento, Shopify, WooCommerce; + secret API key never reaches a browser.
− the origin check can be faked outside browsers (the rate limit is the protection there).
