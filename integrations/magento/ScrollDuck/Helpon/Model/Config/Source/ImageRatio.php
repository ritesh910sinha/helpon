<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\Model\Config\Source;

use Magento\Framework\Data\OptionSourceInterface;

/**
 * Shape of product images in cards.
 */
class ImageRatio implements OptionSourceInterface
{
    /**
     * @return array<int, array{value: string, label: \Magento\Framework\Phrase}>
     */
    public function toOptionArray(): array
    {
        return [
            ['value' => '', 'label' => __('Default (square)')],
            ['value' => '1 / 1', 'label' => __('Square')],
            ['value' => '3 / 4', 'label' => __('Portrait (3:4)')],
            ['value' => '4 / 3', 'label' => __('Landscape (4:3)')],
        ];
    }
}
