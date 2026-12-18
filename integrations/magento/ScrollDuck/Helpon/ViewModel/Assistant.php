<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\ViewModel;

use ScrollDuck\Helpon\Model\Config;
use Magento\Catalog\Helper\Data as CatalogHelper;
use Magento\Catalog\Model\Product;
use Magento\Framework\Serialize\Serializer\Json;
use Magento\Framework\View\Element\Block\ArgumentInterface;

/**
 * Everything the templates need: whether the widget is on, where it lives, and the page context
 * (on a product page: SKU + name, so the assistant answers about THIS product).
 */
class Assistant implements ArgumentInterface
{
    public function __construct(
        private readonly Config $config,
        private readonly CatalogHelper $catalogHelper,
        private readonly Json $json
    ) {
    }

    public function isEnabled(): bool
    {
        return $this->config->isEnabled();
    }

    public function getApiUrl(): string
    {
        return $this->config->getApiUrl();
    }

    public function getSiteKey(): string
    {
        return $this->config->getSiteKey();
    }

    public function getScriptUrl(): string
    {
        return $this->getApiUrl() . '/widget/widget.js';
    }

    public function getPageContextJson(): string
    {
        $product = $this->getProduct();
        $context = $product
            ? ['type' => 'product', 'sku' => (string) $product->getSku(), 'name' => (string) $product->getName()]
            : ['type' => 'other'];
        return (string) $this->json->serialize($context);
    }

    /**
     * Theme from the admin (Appearance, Chat Button, Header, Product Cards, Advanced Styling) as JSON
     * for the widget's data-theme attribute. "{}" when nothing is configured.
     */
    public function getThemeJson(): string
    {
        $theme = $this->config->getTheme();
        return $theme ? (string) $this->json->serialize($theme) : '{}';
    }

    public function showAskButton(): bool
    {
        return $this->isEnabled() && $this->config->showProductButton() && $this->getProduct() !== null;
    }

    public function getButtonLabel(): string
    {
        return $this->config->getButtonLabel() ?: 'Ask about this product';
    }

    public function getAskPrompt(): string
    {
        $product = $this->getProduct();
        return str_replace('{name}', $product ? (string) $product->getName() : '', $this->config->getAskPrompt());
    }

    private function getProduct(): ?Product
    {
        $product = $this->catalogHelper->getProduct();
        return $product instanceof Product && $product->getId() ? $product : null;
    }
}
