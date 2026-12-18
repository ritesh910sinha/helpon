<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\Model\Config\Source;

use Magento\Framework\Data\OptionSourceInterface;

/**
 * Which font the chat window uses.
 */
class FontMode implements OptionSourceInterface
{
    /**
     * @return array<int, array{value: string, label: \Magento\Framework\Phrase}>
     */
    public function toOptionArray(): array
    {
        return [
            ['value' => 'inherit', 'label' => __('Same as my store')],
            ['value' => 'default', 'label' => __('Helpon default (system font)')],
            ['value' => 'custom', 'label' => __('Custom font family')],
        ];
    }
}
