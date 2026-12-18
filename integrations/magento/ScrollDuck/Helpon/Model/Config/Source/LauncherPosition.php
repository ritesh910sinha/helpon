<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\Model\Config\Source;

use Magento\Framework\Data\OptionSourceInterface;

/**
 * Corner of the screen for the chat button and window.
 */
class LauncherPosition implements OptionSourceInterface
{
    /**
     * @return array<int, array{value: string, label: \Magento\Framework\Phrase}>
     */
    public function toOptionArray(): array
    {
        return [
            ['value' => '', 'label' => __('Default (bottom right)')],
            ['value' => 'right', 'label' => __('Bottom right')],
            ['value' => 'left', 'label' => __('Bottom left')],
        ];
    }
}
