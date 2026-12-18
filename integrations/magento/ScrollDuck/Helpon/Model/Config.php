<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\Model;

use Magento\Framework\App\Config\ScopeConfigInterface;
use Magento\Framework\UrlInterface;
use Magento\Store\Model\ScopeInterface;

/**
 * Typed access to the module's configuration (Stores > Configuration > ScrollDuck > Helpon).
 */
class Config
{
    private const SECTION = 'scrollduck_helpon/';
    public const LOGO_DIR = 'scrollduck/helpon/logo';
    public const LAUNCHER_ICON_DIR = 'scrollduck/helpon/launcher';

    public function __construct(
        private readonly ScopeConfigInterface $scopeConfig,
        private readonly UrlInterface $urlBuilder
    ) {
    }

    public function isEnabled(): bool
    {
        return $this->flag('general/enabled') && $this->getApiUrl() !== '' && $this->getSiteKey() !== '';
    }

    public function getApiUrl(): string
    {
        return rtrim($this->string('general/api_url'), '/');
    }

    public function getSiteKey(): string
    {
        return $this->string('general/site_key');
    }

    public function showProductButton(): bool
    {
        return $this->flag('general/product_button');
    }

    public function getButtonLabel(): string
    {
        return $this->string('general/button_label');
    }

    public function getAskPrompt(): string
    {
        return $this->string('general/ask_prompt');
    }

    /**
     * Widget theme for the data-theme attribute. Empty values are left out, so the widget falls back
     * to the theme configured in Helpon (tenants.yaml) and then to its built-in defaults.
     *
     * @return array<string, mixed>
     */
    public function getTheme(): array
    {
        $theme = [
            'launcher' => [
                'show' => $this->flag('launcher/show'),
                'label' => $this->string('launcher/label'),
                'position' => $this->string('launcher/position'),
                'icon_url' => $this->mediaUrl('launcher/icon', self::LAUNCHER_ICON_DIR),
            ],
            'header' => [
                'title' => $this->string('header/title'),
                'subtitle' => $this->string('header/subtitle'),
                'logo_url' => $this->mediaUrl('header/logo', self::LOGO_DIR),
            ],
            'cards' => [
                'layout' => $this->string('cards/layout'),
                'image_ratio' => $this->string('cards/image_ratio'),
                'show_price' => $this->flag('cards/show_price'),
                'show_stock' => $this->flag('cards/show_stock'),
                'button_label' => $this->string('cards/button_label'),
                'max' => (int) $this->string('cards/max') ?: null,
            ],
            'custom_css' => $this->string('advanced/custom_css'),
        ];

        if ($this->flag('advanced/auto_theme')) {
            $theme['auto'] = [
                'enabled' => true,
                'primary_var' => $this->string('advanced/primary_var') ?: '--color-primary',
            ];
        }

        if ($this->flag('appearance/enabled')) {
            $theme['colors'] = [
                'primary' => $this->string('appearance/primary_color'),
                'on_primary' => $this->string('appearance/on_primary_color'),
                'text' => $this->string('appearance/text_color'),
                'background' => $this->string('appearance/background_color'),
                'surface' => $this->string('appearance/surface_color'),
                'bot_bubble' => $this->string('appearance/bot_bubble_color'),
                'border' => $this->string('appearance/border_color'),
            ];
            $fontMode = $this->string('appearance/font_mode');
            if ($fontMode === 'inherit') {
                $theme['font_family'] = 'inherit';
            } elseif ($fontMode === 'custom') {
                $theme['font_family'] = $this->string('appearance/font_family');
            }
            $theme['font_size'] = $this->string('appearance/font_size');
            $theme['radius'] = $this->string('appearance/radius');
            $theme['shadow'] = $this->flag('appearance/shadow');
            $theme['panel'] = [
                'width' => $this->string('appearance/panel_width'),
                'height' => $this->string('appearance/panel_height'),
            ];
        }

        return $this->withoutEmpty($theme);
    }

    private function mediaUrl(string $path, string $dir): string
    {
        $file = $this->string($path);
        if ($file === '') {
            return '';
        }
        $base = $this->urlBuilder->getBaseUrl(['_type' => UrlInterface::URL_TYPE_MEDIA]);
        return rtrim($base, '/') . '/' . $dir . '/' . ltrim($file, '/');
    }

    /**
     * Removes '', null and empty arrays (recursively). false is kept on purpose: "No" is a choice.
     *
     * @param array<string, mixed> $data
     * @return array<string, mixed>
     */
    private function withoutEmpty(array $data): array
    {
        foreach ($data as $key => $value) {
            if (is_array($value)) {
                $value = $this->withoutEmpty($value);
            }
            if ($value === '' || $value === null || $value === []) {
                unset($data[$key]);
                continue;
            }
            $data[$key] = $value;
        }
        return $data;
    }

    private function string(string $path): string
    {
        return trim((string) $this->scopeConfig->getValue(self::SECTION . $path, ScopeInterface::SCOPE_STORE));
    }

    private function flag(string $path): bool
    {
        return $this->scopeConfig->isSetFlag(self::SECTION . $path, ScopeInterface::SCOPE_STORE);
    }
}
