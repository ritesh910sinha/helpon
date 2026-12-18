<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\Model\Config\Source;

use Magento\Framework\Data\OptionSourceInterface;

/**
 * How suggested products are shown in the chat.
 */
class CardLayout implements OptionSourceInterface
{
    /**
     * @return array<int, array{value: string, label: \Magento\Framework\Phrase}>
     */
    public function toOptionArray(): array
    {
        return [
            ['value' => '', 'label' => __('Default (list)')],
            ['value' => 'list', 'label' => __('List')],
            ['value' => 'grid', 'label' => __('Grid (2 columns)')],
            ['value' => 'carousel', 'label' => __('Carousel (swipe)')],
        ];
    }
}
